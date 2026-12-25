"""Excel workpaper export.

The output is meant to look like something handed to a senior for review, not
like a data dump: a summary that states what was run and what was found, an
exception tab ordered the way the work should be done, and a methodology tab so
the numbers can be challenged.

Deliberately plain formatting. A workpaper is evidence, not a dashboard.
"""

from __future__ import annotations

import re
import textwrap
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .benford import SMALL_SAMPLE_NOTE
from .controls import DEFAULT_CONTROLS, Controls, format_approvers, format_limit
from .evaluate import DETECTION_CAVEAT
from .ingest import unrecorded_times
from .jets import GAPS_NOTE, REGISTRY, gaps
from .materiality import (
    BAND_NOTE,
    FISCAL_YEAR_NOTE,
    Materiality,
    bands,
    count_by_band,
    dollars,
    fiscal_year_for,
    percent,
)
from .review import ReviewStore

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=10)
TITLE_FONT = Font(bold=True, size=13, color="1F3864")
LABEL_FONT = Font(bold=True, size=10)
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

SEVERITY_FILL = {
    "High": PatternFill("solid", fgColor="F8D7DA"),
    "Medium": PatternFill("solid", fgColor="FFF3CD"),
    "Low": PatternFill("solid", fgColor="E2E3E5"),
}

#: What a cell cannot hold: the characters XML 1.0 leaves out. openpyxl refuses the controls
#: among them with IllegalCharacterError, and writes the others into a file that then fails to
#: open. Ranges, not literals, so the list can be read.
_UNWRITABLE_RANGES = (
    (0x0000, 0x0008), (0x000B, 0x000C), (0x000E, 0x001F),  # C0 controls but tab, LF and CR
    (0xD800, 0xDFFF),                                       # half of a surrogate pair, alone
    (0xFFFE, 0xFFFF),                                       # the two noncharacters XML leaves out
)
_UNWRITABLE = re.compile(
    "[" + "".join(f"{re.escape(chr(a))}-{re.escape(chr(b))}" for a, b in _UNWRITABLE_RANGES) + "]")

#: What one cell holds (Excel's limit), counted in UTF-16 code units, so a character past U+FFFF
#: (as many emoji are) takes two: the stricter count, as Excel's LEN counts a surrogate pair
#: outside its Compatibility Version 2. openpyxl counts code points, and cut a longer text at
#: 32,767 of them without a word.
CELL_LIMIT = 32_767

UNWRITABLE_NOTE = (
    "A cell cannot hold a control character other than tab, line feed and carriage return (code "
    "points 0-8, 11, 12 and 14-31), U+FFFE, U+FFFF or half of a surrogate pair. Each one is shown "
    "where it stood as its code point in brackets ([U+000B] for a vertical tab) and counted on the "
    "Summary sheet; the rest of the text is as written. Only the workpaper shows the text this way: "
    "the ledger and the review store are not changed."
)
CUT_NOTE = (
    f"A cell holds at most {CELL_LIMIT:,} characters, and this workpaper counts a character past "
    "U+FFFF (as many emoji are) as two. A text longer than that as shown here, code points in "
    "brackets included, is cut there and ends with a note in brackets giving its full length as "
    "shown; the Summary sheet counts the texts cut. Only the workpaper shows the text this way: the "
    "ledger and the review store are not changed."
)


def _marker(character: str) -> str:
    return f"[U+{ord(character):04X}]"


def _units(text: str) -> int:
    """``text``'s length in UTF-16 code units: two for a character past U+FFFF."""
    return len(text) + sum(1 for c in text if ord(c) > 0xFFFF)


def _needs_fitting(value: object) -> bool:
    # Under half the limit, a text fits however many of its characters take two units.
    return isinstance(value, str) and (
        len(value) > CELL_LIMIT // 2 or _UNWRITABLE.search(value) is not None)


class _CellText:
    """Text as a cell can hold it, with a count of every change.

    A ledger's text, a note and a decision are evidence (rules 6 and 8), so nothing changes
    silently: a character a cell cannot hold is shown where it stood as its code point, a text too
    long for a cell is cut with a note of the length it has as shown, the Summary sheet counts
    both and the Methodology sheet says what they mean.
    """

    def __init__(self) -> None:
        self.replaced = 0  # characters shown as their code point
        self.cells = 0  # cells holding one or more of them
        self.cut = 0  # texts cut at the limit

    def text(self, value: Any) -> Any:
        """``value`` as a cell can hold it; anything but text as it came."""
        if not _needs_fitting(value):
            return value
        shown, found = _UNWRITABLE.subn(lambda m: _marker(m.group()), value)
        if _units(shown) > CELL_LIMIT:
            shown, found = self._cut(value, _units(shown))
            self.cut += 1
        if found:
            self.replaced += found
            self.cells += 1
        return shown

    @staticmethod
    def _cut(value: str, full: int) -> tuple[str, int]:
        """As much of ``value`` as fits before a note of its length, and the code points it shows.

        ``full`` is the length shown in full, code points in brackets included: a short text of
        many control characters is cut for what its brackets take, and the note says so. The cut
        is measured on the text as written, so a code point shown in brackets is never cut in half.
        """
        tail = f" [cut: shown in full, the text would run to {full:,} characters; a cell holds {CELL_LIMIT:,}]"
        room, kept = CELL_LIMIT - len(tail), 0  # the note is ASCII: one unit a character
        for character in value:
            if _UNWRITABLE.match(character):
                width = len(_marker(character))
            else:
                width = 2 if ord(character) > 0xFFFF else 1
            if width > room:
                break
            room -= width
            kept += 1
        head, found = _UNWRITABLE.subn(lambda m: _marker(m.group()), value[:kept])
        return head + tail, found

    def frame(self, df: pd.DataFrame) -> pd.DataFrame:
        """``df`` with every text cell and column name as a cell can hold it, on a copy.

        A column with a cell to change is set back by position from an object array, so a
        categorical or an Arrow column can take text it did not have (pandas 3 may store it as
        text again); every other cell, blanks included, and the caller's frame are as they were.
        """
        out = df
        for j in range(df.shape[1]):
            column = df.iloc[:, j]
            if column.dtype.kind in "biufcmM":  # numbers, booleans and times hold no text
                continue
            rows = [i for i, value in enumerate(column) if _needs_fitting(value)]
            if rows:
                if out is df:
                    out = df.copy()
                values = column.to_numpy(dtype=object, copy=True)
                for i in rows:
                    values[i] = self.text(values[i])
                out.isetitem(j, values)  # by position: repeated labels or names are no matter
        if any(_needs_fitting(name) for name in df.columns):  # the header row is text too
            if out is df:
                out = df.copy()
            out.columns = [self.text(name) for name in df.columns]
        return out

    def rows(self) -> list[tuple[str, str]]:
        """The Summary sheet's count of what changed: nothing when nothing did."""
        rows = []
        if self.replaced:
            rows.append(("Characters a cell cannot hold",
                         f"{self.replaced:,} in {self.cells:,} cell(s), each shown as its code point "
                         "(see Methodology)"))
        if self.cut:
            rows.append(("Texts cut to fit a cell", f"{self.cut:,} (see Methodology)"))
        return rows

    def notes(self) -> list[str]:
        """The Methodology sheet's block on the same, wrapped as its other notes are."""
        notes = [note for note, count in ((UNWRITABLE_NOTE, self.replaced), (CUT_NOTE, self.cut)) if count]
        if not notes:
            return []
        return ["", "Text changed to fit a cell"] + [
            "  " + line for note in notes for line in textwrap.wrap(note, 100, break_on_hyphens=False)]


def _autofit(ws: Any, max_width: int = 60, skip_wrapped: bool = False) -> None:
    """Size each column to its longest value; a wrapped cell can be left out of the measure."""
    for column in ws.columns:
        letter = get_column_letter(column[0].column)
        longest = max((len(str(c.value)) for c in column
                       if c.value is not None and not (skip_wrapped and c.alignment.wrap_text)),
                      default=0)
        ws.column_dimensions[letter].width = min(max(11, longest + 2), max_width)


def _text_not_formulas(book: Any) -> None:
    """Every string cell as text, in every sheet.

    openpyxl stores a string that begins with "=" as a formula, and one that reads
    like an error code as an error. These cells hold ledger text (an id, a user, a
    source, a reason that quotes them) and the review store's notes, and a workpaper
    is handed over: it must not carry a formula somebody wrote into the books.
    """
    for ws in book.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if cell.data_type in ("f", "e") and isinstance(cell.value, str):
                    cell.data_type = "s"


def _write_table(ws: Any, df: pd.DataFrame, start_row: int = 1) -> None:
    for j, name in enumerate(df.columns, start=1):
        cell = ws.cell(row=start_row, column=j, value=str(name))
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.border = BORDER
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    for i, (_, row) in enumerate(df.iterrows(), start=start_row + 1):
        for j, name in enumerate(df.columns, start=1):
            value = row[name]
            if isinstance(value, pd.Timestamp):
                value = value.to_pydatetime()
            cell = ws.cell(row=i, column=j, value=value)
            cell.border = BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=(name in ("reasons", "reason")))

    ws.freeze_panes = ws.cell(row=start_row + 1, column=1)


REVIEW_COLUMNS = (
    "narrative_id", "narrative", "narrative_confidence", "narrative_model",
    "narrative_generated_at", "narrative_superseded", "narrative_seen_by_reviewer",
    "decision", "reviewer", "note", "decided_at",
)

#: Printed where a workpaper shows a note: its reader has seen neither the README nor the dashboard.
NOTES_NOTE = (
    "The narrative column holds a note written by an AI model, not by the reviewer: it explains the "
    "flags and suggests evidence to request, and it decides nothing. narrative_model and "
    "narrative_generated_at give the model recorded for the note shown and the time it was stored "
    "(UTC). The decision, reviewer and note columns are what a named person recorded."
)


def _attach_review(exceptions: pd.DataFrame, store: ReviewStore) -> pd.DataFrame:
    """Add what the human loop knows beside each exception.

    A left merge on :meth:`ReviewStore.review_state`, so an entry nobody has
    looked at simply has blank cells - the workpaper then doubles as the list
    of what is still outstanding. That method says what the narrative columns
    mean; the MCP server reads the same one, so the two never disagree.
    """
    state = store.review_state().rename(columns={"narrative_summary": "narrative"})
    out = exceptions.merge(state, on="entry_id", how="left")
    out["narrative_superseded"] = out["narrative_superseded"].eq(True)
    out["narrative_seen_by_reviewer"] = out["narrative_seen_by_reviewer"].fillna("")
    # A note stored with no model says so, as the dashboard does: a blank reads as no note.
    model = out["narrative_model"].astype(object)
    unnamed = out["narrative_id"].notna() & (model.isna() | model.eq(""))
    out["narrative_model"] = model.mask(unnamed, "unknown model")
    return out[[c for c in out.columns if c not in REVIEW_COLUMNS] + list(REVIEW_COLUMNS)]


def _methodology(materiality: Materiality | None, model_report: str | None,
                 notes_shown: bool) -> tuple[list[str], list[str]]:
    """The Methodology sheet's lines: what every workpaper says, and the blocks this run adds.

    Two parts, so a note on text changed to fit a cell can follow the limitations.
    """
    text = [
        "Tiers",
        "  1. Deterministic journal-entry tests. Explainable rules, each producing a written reason.",
        "  2. Unsupervised scoring (Isolation Forest) over engineered per-entry features.",
        "  The two scores are reported separately. They answer different questions and are not blended.",
        "",
        "Scoring",
        "  Rule score = severity-weighted sum over the flags raised (High 3, Medium 2, Low 1);",
        "  a test that flags two lines of one entry (JET-09, JET-11) counts twice.",
        "  Model score = Isolation Forest, rescaled to 0-1. Flagged by rank, not by absolute cutoff.",
        "",
        "Controls",
        "  JET-12's approver list and JET-06's approval limit are the company's, read from a",
        "  <stem>.controls.json file beside the ledger, or the synthetic company's when there is none.",
        "  They are facts about the company, not thresholds tuned against data.",
        "",
        "Benford's Law",
        "  MAD is reported with Nigrini's conformity bands alongside chi-square. Chi-square rejects",
        "  conformity on almost any large population, so MAD is the operative statistic.",
        # Not at a hyphen: "first-digit" and "chi-square" stay whole on one line.
        *["  " + line for line in textwrap.wrap(SMALL_SAMPLE_NOTE, 100, break_on_hyphens=False)],
        "  Non-conformity is a pointer, not a finding.",
        "",
        *(["Notes"] + ["  " + line for line in textwrap.wrap(NOTES_NOTE, 100)] + [""] if notes_shown else []),
        "Limitations",
        "  Settings were measured against synthetic data (only JET-11's chosen there) and are a "
        "starting point on a real ledger.",
        "  Synthetic anomalies do not adapt to the controls looking for them.",
        "  This is a demonstration of technique. It is not an audit procedure or professional advice.",
    ]
    later = []
    if materiality is not None:
        later += ["", "Materiality"] + [
            "  " + line for note in (BAND_NOTE, FISCAL_YEAR_NOTE) for line in textwrap.wrap(note, 100)]
    if model_report:
        later += ["", "Model fit"] + ["  " + ln for ln in model_report.splitlines()]
    return text, later


def build_workpaper(
    scored: pd.DataFrame,
    flags: pd.DataFrame,
    out_path: str | Path,
    benford: pd.DataFrame | None = None,
    metrics: dict | None = None,
    model_report: str | None = None,
    top_n: int = 250,
    store: ReviewStore | None = None,
    controls: Controls | None = None,
    materiality: Materiality | None = None,
    fiscal_year: int | None = None,
    ledger: pd.DataFrame | None = None,
) -> Path:
    """Write the exception workpaper and return the path written.

    ``controls`` are the ones the flags were raised against (None: the synthetic
    company's); the Summary sheet says which, and where they came from. With
    ``materiality``, each exception carries its band beside its amount, and the
    Summary sheet the figures, ``fiscal_year`` being the year they are set for.
    ``ledger`` is the prepared ledger the flags were raised on, read for what it does not
    record: the Summary sheet says which tests did not run, or ran on some entries only,
    and the Exceptions sheet does not show a stand-in as the time an entry was keyed.
    """
    controls = DEFAULT_CONTROLS if controls is None else controls
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if materiality is not None:  # beside the score, never in it (rule 3)
        if fiscal_year is None:  # the ledger's one year, or the population's refusal of several
            fiscal_year = fiscal_year_for(scored)
        scored = scored.assign(materiality_band=bands(scored, materiality, fiscal_year))

    exceptions = scored[scored["risk_score"] > 0].copy()
    if "model_score" in exceptions.columns:
        # Tied on both (entries with identical features score alike), the id decides.
        exceptions = exceptions.sort_values(
            ["risk_score", "model_score", "entry_id"], ascending=[False, False, True]
        )
    exceptions = exceptions.head(top_n)

    keep = [c for c in (
        "entry_id", "posting_date", "entered_at", "source", "created_by",
        "entry_amount", "materiality_band", "risk_score", "model_score", "agreement", "n_flags",
        "tests_fired", "reasons",
    ) if c in exceptions.columns]
    exceptions = exceptions[keep]
    if store is not None:
        exceptions = _attach_review(exceptions, store)
    for col in ("posting_date", "entered_at"):
        if col in exceptions.columns:
            exceptions[col] = pd.to_datetime(exceptions[col]).dt.tz_localize(None)
    found = [] if ledger is None else gaps(ledger)
    if ledger is not None and "entered_at" in exceptions.columns:
        said = exceptions["entry_id"].map(unrecorded_times(ledger))
        if said.notna().any():
            exceptions["entered_at"] = exceptions["entered_at"].astype(object).mask(said.notna(), said)

    # All the text the workbook carries but its own fixed headings goes through one count, and the
    # Summary sheet reports it: the frames and the Methodology's lines are fitted before it is.
    fit = _CellText()
    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        # placeholder so the sheet exists; real content written below
        pd.DataFrame().to_excel(writer, sheet_name="Summary")
        fit.frame(exceptions).to_excel(writer, sheet_name="Exceptions", index=False)
        fit.frame(flags).to_excel(writer, sheet_name="All flags", index=False)
        if benford is not None and not benford.empty:
            fit.frame(benford).to_excel(writer, sheet_name="Benford", index=False)
        pd.DataFrame().to_excel(writer, sheet_name="Methodology")

        book = writer.book
        notes_shown = "narrative_id" in exceptions.columns and bool(exceptions["narrative_id"].notna().any())
        methodology, later = _methodology(materiality, model_report, notes_shown)
        methodology, later = [fit.text(line) for line in methodology], [fit.text(line) for line in later]

        # ---- Summary ----
        ws = book["Summary"]
        ws["A1"] = "LedgerLens - Journal Entry Testing Workpaper"
        ws["A1"].font = TITLE_FONT
        rows = [
            ("Prepared", datetime.now().strftime("%Y-%m-%d %H:%M")),
            ("Population (entries)", int(len(scored))),
            ("Entries flagged", int((scored["risk_score"] > 0).sum())),
            ("Flag rate", "{:.2%}".format(
                (scored["risk_score"] > 0).sum() / max(len(scored), 1))),
            ("Total flags raised", int(len(flags))),
            ("Distinct tests fired", int(flags["test_id"].nunique()) if not flags.empty else 0),
            ("Shown in this workpaper", int(len(exceptions))),
            ("", ""),
            ("JET-12 approvers", format_approvers(controls.manual_entry_approvers)),
            ("JET-06 approval limit", format_limit(controls.approval_limit)),
            # With no file, words short enough to keep column B narrow (27), however long the
            # sentences below it are; a path is measured like any other value.
            ("Controls file", controls.source or "none (synthetic defaults)"),
        ]
        if found:
            rows += [("", ""), ("Tests with a gap", GAPS_NOTE)]
            rows += [(f"{gap.test_id} {REGISTRY[gap.test_id][0]}", gap.outcome()) for gap in found]
        if materiality is not None:
            counts = count_by_band(scored.loc[scored["risk_score"] > 0, "materiality_band"])
            rows += [
                ("", ""),
                ("Overall materiality", dollars(materiality.overall_cents)),
                ("Performance materiality", f"{dollars(materiality.performance_cents)} "
                                            f"({percent(materiality.performance_share)} of overall)"),
                ("Clearly trivial", f"{dollars(materiality.trivial_cents)} "
                                    f"({percent(materiality.trivial_share)} of overall)"),
                ("Fiscal year", fiscal_year if fiscal_year is not None else "none (the ledger holds no entry)"),
                ("Flagged entries by band", ", ".join(f"{band} {n:,}" for band, n in counts.items())),
                ("Read the band as", BAND_NOTE),
                ("The fiscal year", FISCAL_YEAR_NOTE),
            ]
        if metrics:
            # A ratio over nothing is not a figure: said so, as `summary` says it.
            flagged, truth = metrics.get("flagged", 0) > 0, metrics.get("true_anomalies", 0) > 0
            rows += [
                ("", ""),
                ("Evaluated against labels", "yes"),
                ("Precision", metrics.get("precision") if flagged else "undefined (nothing was flagged)"),
                ("Recall", metrics.get("recall") if truth else "undefined (the labels mark no anomaly)"),
                ("False positives", metrics.get("false_positives")),
                ("False negatives", metrics.get("false_negatives")),
                # a workpaper is read by someone who saw neither the README nor the dashboard
                ("Read these as", DETECTION_CAVEAT),
            ]
        if store is not None:
            summary = store.summary()
            rows += [("", ""), ("Review rows for ledger", store.ledger_id),
                     ("Decisions recorded", int(summary["entries"].sum()))]
            rows += [(f"  {r.decision}", int(r.entries)) for r in summary.itertuples()]
            rows += [("Narratives cached", int(len(store.narrative_ids())))]
            others = store.other_ledgers()
            if not others.empty:
                # Counted so a reader knows the file is shared; never merged into the numbers above.
                rows += [("Other ledgers in this database (not shown)",
                          f"{len(others)} ledger(s): {int(others['narratives'].sum())} narrated, "
                          f"{int(others['decisions'].sum())} decided entries")]
        rows = [(fit.text(label), fit.text(value)) for label, value in rows]
        # Every text is fitted by now, so the count is whole: beside the counts of what is shown.
        shown = next(i for i, (label, _) in enumerate(rows) if label == "Shown in this workpaper")
        rows[shown + 1:shown + 1] = fit.rows()
        for i, (label, value) in enumerate(rows, start=3):
            ws.cell(row=i, column=1, value=label).font = LABEL_FONT
            cell = ws.cell(row=i, column=2, value=value)
            if isinstance(value, str) and len(value) > 60 and " " in value:
                # a sentence: wrapped inside the column rather than run off the sheet, and
                # left out of the column's measure so the counts stay beside their labels.
                # An identifier (the ledger's identity) has no space, stays on one line and
                # widens the column up to the cap: a reader compares it character by character.
                cell.alignment = Alignment(wrap_text=True, vertical="top")

        note_row = 3 + len(rows) + 1
        ws.cell(row=note_row, column=1,
                value="A flag is a question, not a finding.").font = LABEL_FONT
        ws.cell(row=note_row + 1, column=1, value=(
            "Each exception below identifies an entry whose characteristics warrant enquiry. "
            "None of them asserts an error or an irregularity."))
        _autofit(ws, skip_wrapped=True)

        # ---- Exceptions: severity shading by highest severity fired ----
        ws = book["Exceptions"]
        if not flags.empty and "entry_id" in exceptions.columns:
            worst = (
                flags.assign(rank=flags["severity"].map({"High": 3, "Medium": 2, "Low": 1}))
                .sort_values("rank", ascending=False)
                .drop_duplicates("entry_id")
                .set_index("entry_id")["severity"]
            )
            for i, entry_id in enumerate(exceptions["entry_id"], start=2):
                fill = SEVERITY_FILL.get(worst.get(entry_id))
                if fill is not None:
                    ws.cell(row=i, column=1).fill = fill
        for cell in ws[1]:
            cell.fill = HEADER_FILL
            cell.font = HEADER_FONT
        ws.freeze_panes = "A2"
        _autofit(ws)

        for name in ("All flags", "Benford"):
            if name in book.sheetnames:
                sheet = book[name]
                for cell in sheet[1]:
                    cell.fill = HEADER_FILL
                    cell.font = HEADER_FONT
                sheet.freeze_panes = "A2"
                _autofit(sheet)

        # ---- Methodology ----
        ws = book["Methodology"]
        ws["A1"] = "Methodology and limitations"
        ws["A1"].font = TITLE_FONT
        for i, line in enumerate(methodology + fit.notes() + later, start=3):
            cell = ws.cell(row=i, column=1, value=line)
            if line and not line.startswith("  "):
                cell.font = LABEL_FONT
        ws.column_dimensions["A"].width = 105

        _text_not_formulas(book)

    return out_path
