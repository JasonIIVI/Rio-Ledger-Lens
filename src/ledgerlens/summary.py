"""One page on a scored ledger: what was tested, what fired, how review stands.

The other commands each print a part of this. ``summary`` gathers it once, as
text for a terminal, JSON for a script, or markdown the weekly workflow posts
as a GitHub Issue. Three things follow from that last use:

- Nothing here scores anything. The numbers are the ones ``LedgerContext`` and
  ``evaluate`` already compute; labels are joined only inside ``evaluate``
  (rule 2), and the two tiers are reported under separate headings (rule 3).
- Each caveat is a field of the payload, beside what it qualifies. The text and
  the markdown print it next to the numbers; the JSON carries the same sentences,
  the detection caveat ahead of the figures, and says which ratios are undefined
  where ``evaluate`` reports a ratio over nothing as 0.0.
- The markdown is posted where anyone can read it and where a workflow answers
  mentions. Every string that came from the ledger is rendered as inert code
  (see :func:`md_code`), and no format carries note text or a reviewer's name.
"""

from __future__ import annotations

import json
import platform
import re
import textwrap
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
import sklearn

from . import __version__, evaluate, jets
from .connectors.qbo import SMALL_LEDGER
from .controls import format_limit
from .ledger_context import CAVEAT, ENTRY_COLUMNS, LedgerContext, records
from .materiality import (
    BAND_NOTE,
    FISCAL_YEAR_NOTE,
    Materiality,
    bands,
    count_by_band,
    figures_line,
    fiscal_year_for,
)
from .narrative_eval import DEFAULT_LEDGER_SHA256
from .review import DECISIONS
from .schema import AnomalyType, HeldOutType

FORMATS = ("text", "markdown", "json")

SEEDED_NOTE = (
    "This is the generator's default ledger. It is seeded, so these numbers move only when the "
    "code or one of its dependencies changes: a regression watch, not new data."
)
CONTROLS_NOTE = (
    "This is the generator's default ledger, tested against an approver list or approval limit "
    "other than the synthetic company's (see Controls): JET-06 and JET-12, and every figure that "
    "counts them, can differ from the published ones."
)
DEFAULT_CONTROLS_NOTE = (
    "No controls file sits beside this ledger, so JET-12 and JET-06 test it against the synthetic "
    "company's approver list and approval limit. If this ledger is another company's, state its own "
    "in a <stem>.controls.json file beside it (see the README)."
)
HELD_OUT_NOTE = (
    "The labels mark held-out archetypes, which no test describes: whatever the rule tier catches "
    "of them it catches by accident, so its recall on them measures nothing. What measures the "
    "model tier is how many of them its budget holds, against chance (ledgerlens score --labels)."
)
TUNING_NOTE = (
    "This is not the generator's default ledger. The tests' settings were measured against that "
    "one, and only JET-11's was chosen there (docs/tuning.md); here they are a starting point, "
    "not a configuration."
)
NO_LABELS_NOTE = "No labels were given, so detection quality was not measured for this ledger."
MODEL_TIER_NOTE = (
    "Scored separately and never blended with the rule tier. The count is the model's budget, "
    "a share of the entries by rank (at least one entry, ties at the cutoff included), not "
    "anything found."
)
AGREEMENT_NOTE = "Counts of how the two tiers relate, not a measure of quality."
SMALL_NOTE = (
    "{entries} entries is a small population; the model tier and Benford analysis need far "
    "more to say anything."
)
NO_REVIEW_DB_NOTE = "The review database named with --db does not exist; review progress is not shown."


def _entry(row: dict) -> dict:
    """A top-exception row without what a summary must never carry: the note and who decided."""
    entry = {column: row.get(column) for column in ENTRY_COLUMNS}
    entry["posting_date"] = str(entry["posting_date"] or "")[:10]  # a date; never re-parsed
    if "decision" in row:  # only when a review database was read
        entry["decision"] = _decision_kind(row["decision"])
    return entry


def _decision_kind(value: object) -> str | None:
    """A decision as one of the kinds this version records, or "unrecognised".

    The store's own constraint lives in the file's DDL, and a review database is
    a file somebody else may have made: whatever text it holds in that column
    has no place on a page written to be posted. None stays None: no decision
    recorded, or (in a file made by hand) one stored as NULL, which the review
    counts as unrecognised; the listed entry cannot tell the two apart.
    """
    if value is None:
        return None
    return value if isinstance(value, str) and value in DECISIONS else "unrecognised"


def _definitional(anomaly_type: str) -> bool | None:
    """Whether the generator injects this archetype by the definition its test checks.

    False for the three it does not inject by exactly that definition, so which test
    catches them depends on the draw (``evaluate.NOT_DEFINITIONAL``). None for a held-out
    type, which no test was written for, and for a type the generator does not know:
    nothing can be claimed.
    """
    if anomaly_type not in AnomalyType.ALL:
        return None
    return anomaly_type not in evaluate.NOT_DEFINITIONAL


def collect(
    context: LedgerContext,
    labels: pd.DataFrame | None = None,
    top: int = 10,
    ledger: str | None = None,
    today: date | None = None,
    materiality: Materiality | None = None,
    fiscal_year: int | None = None,
) -> dict:
    """Everything the renderers show, as plain JSON types.

    ``labels`` must already have passed ``evaluate.check_labels`` for this
    ledger. ``ledger`` is the path as the caller typed it, never resolved: a
    summary may be posted in public and has no business naming a home
    directory. ``today`` is for tests; a run is dated in UTC. With ``materiality``, each listed entry
    gets its band and the page a block of the figures and the flagged entries by band,
    ``fiscal_year`` being the year the figures are set for (``materiality.fiscal_year_for``).
    """
    state = context.state()
    base = context.summary()
    report = state.model_report
    payload = {
        "caveat": CAVEAT,  # the page-wide caveat opens the page; it opens the JSON too
        "run_date": (today or datetime.now(timezone.utc).date()).isoformat(),
        # What a scheduled run can see change that a push to main cannot.
        "versions": {
            "ledgerlens": __version__,
            "python": platform.python_version(),
            "pandas": pd.__version__,
            "numpy": np.__version__,
            "scikit-learn": sklearn.__version__,
        },
        "ledger": None if ledger is None else str(ledger),
        "ledger_id": context.ledger_id,
        "default_ledger": context.ledger_id == "csv:" + DEFAULT_LEDGER_SHA256,
        # The approver list JET-12 read and the limit JET-06 read, and the file they came
        # from (None: there was none, so they are the synthetic company's).
        "controls": base["controls"],
        "entries": base["entries"],
        "lines": base["lines"],
        "fiscal_years": base["fiscal_years"],
        # Rule tier: an entry is flagged when at least one test fired on it.
        "flagged": base["flagged"],
        "flag_rate": base["flag_rate"],
        "flags_raised": base["flags_raised"],
        "flags_by_test": base["flags_by_test"],  # None: the test did not run
        "coverage_note": base["coverage_note"],
        "coverage_gaps": base["coverage_gaps"],
        # Each caveat ahead of what it qualifies, in the JSON as on the page.
        "tier_agreement_caveat": AGREEMENT_NOTE,
        "tier_agreement": base["tier_agreement"],
        "model_tier": {
            "caveat": MODEL_TIER_NOTE,
            **asdict(report),
            "top_pct": context.model_top_pct,
            "flagged": int(state.combined["model_flag"].sum()),
        },
        "top_exceptions": [_entry(r) for r in context.top_exceptions(limit=top)["entries"]],
    }

    if materiality is not None:
        # Beside the score and never in it (rule 3): a label per entry, counts of the flagged
        # entries by band, and the two notes ahead of the figures they qualify.
        if fiscal_year is None:  # the ledger's one year, or the population's refusal of several
            fiscal_year = fiscal_year_for(state.combined)
        banded = bands(state.combined, materiality, fiscal_year)
        by_id = dict(zip(state.combined["entry_id"], banded))
        payload["materiality"] = {
            "note": BAND_NOTE,
            "fiscal_year_note": FISCAL_YEAR_NOTE,
            **materiality.as_dict(),
            "fiscal_year": fiscal_year,
            "flagged_by_band": count_by_band(banded[state.combined["risk_score"] > 0]),
        }
        for entry in payload["top_exceptions"]:
            entry["materiality_band"] = by_id.get(entry["entry_id"])

    if context.review_db is not None:
        status = base["review"]
        by_decision: dict[str, int] = {}
        for name in (*DECISIONS, "unrecognised"):
            count = sum(n for kind, n in status["by_decision"].items() if _decision_kind(kind) == name)
            if name == "unrecognised":
                # A decided entry whose kind the store's count skipped (a NULL in a file made
                # by hand, which the DDL would refuse) is decided and unrecognised, not absent.
                count += max(0, status["decided"] - sum(status["by_decision"].values()))
            if count:
                by_decision[name] = count
        payload["review"] = {
            "review_db": status["review_db"],
            "exists": status["exists"],
            "flagged": status["flagged"],
            # Every entry with a decision under this ledger, flagged now or not: a
            # QuickBooks ledger keeps its identity across pulls, so some may belong to
            # another period, and a change to a test can unflag a decided entry.
            "decided": status["decided"],
            "decided_flagged": status["flagged"] - status["outstanding"],
            "outstanding": status["outstanding"],
            "by_decision": by_decision,
            "narratives": status["narratives"],
            # A count: which other companies a file holds is not this ledger's to print.
            "other_ledgers": len(status["other_ledgers"]),
        }

    if labels is not None:
        by_archetype = records(evaluate.recall_by_archetype(state.flags, labels))
        for row in by_archetype:
            row["definitional"] = _definitional(row["anomaly_type"])
            row["held_out"] = row["anomaly_type"] in HeldOutType.ALL
        # Held out first, in the generator's order as in evaluate's attribution and budget tables,
        # then the archetypes that are not definitional, then by name, whatever order recall's
        # table gives.
        by_archetype.sort(key=lambda r: (
            not r["held_out"],
            HeldOutType.ALL.index(r["anomaly_type"]) if r["held_out"] else 0,
            r["definitional"] is not False,
            r["anomaly_type"]))
        metrics = evaluate.evaluate(state.flags, labels, state.lines["entry_id"].unique())
        flagged, truth = metrics["flagged"] > 0, metrics["true_anomalies"] > 0
        payload["detection_caveat"] = evaluate.DETECTION_CAVEAT  # first: read before the figures
        payload["detection"] = {
            "tier": "rule",
            "metrics": metrics,
            # evaluate gives a ratio over nothing as 0.0; this says which of the three are that
            "defined": {"precision": flagged, "recall": truth, "f1": flagged and truth},
            "by_archetype": by_archetype,
        }

    if payload["default_ledger"]:
        notes = [SEEDED_NOTE if payload["controls"]["default"] else CONTROLS_NOTE]
    else:
        notes = [TUNING_NOTE]
        if payload["controls"]["source"] is None:
            notes.append(DEFAULT_CONTROLS_NOTE)
    if labels is None:
        notes.append(NO_LABELS_NOTE)
    elif any(row["held_out"] for row in payload["detection"]["by_archetype"]):  # anomalies only
        notes.append(HELD_OUT_NOTE)
    if payload["entries"] < SMALL_LEDGER:
        notes.append(SMALL_NOTE.format(entries=payload["entries"]))
    if "review" in payload and not payload["review"]["exists"]:
        notes.append(NO_REVIEW_DB_NOTE)
    payload["notes"] = notes
    return payload


# --- rendering ---------------------------------------------------------------
# The renderers are pure over the payload: the same dict always gives the same
# text, and nothing below reads the ledger, the labels or the clock.

#: Characters a reader cannot see: they draw nothing, reorder what is drawn, or carry text
#: no eye reads (the tag block maps one-to-one to ASCII). Ranges, not literals, so the list
#: can be read; a test checks it against the Unicode tables of the Python running it.
_UNSEEN_RANGES = (
    (0x0000, 0x001F), (0x007F, 0x009F),      # C0 and C1 controls
    (0x00AD, 0x00AD),                        # soft hyphen
    (0x034F, 0x034F),                        # combining grapheme joiner
    (0x061C, 0x061C),                        # Arabic letter mark (a bidi control)
    (0x115F, 0x1160), (0x3164, 0x3164), (0xFFA0, 0xFFA0),  # Hangul fillers: letters drawn blank
    (0x2800, 0x2800),                        # Braille blank: a letter drawn blank, as the fillers are
    (0x17B4, 0x17B5),                        # Khmer inherent vowels, drawn as nothing
    (0x180B, 0x180F),                        # Mongolian variation selectors and vowel separator
    (0x200B, 0x200F),                        # zero-width space and joiners, direction marks
    (0x202A, 0x202E),                        # bidi embeddings and overrides
    (0x2060, 0x206F),                        # word joiner, invisible operators, bidi isolates
    (0xD800, 0xDFFF),                        # surrogates on their own
    (0xE000, 0xF8FF),                        # private use
    (0xFE00, 0xFE0F),                        # variation selectors
    (0xFEFF, 0xFEFF),                        # byte-order mark
    (0xFFF0, 0xFFFB),                        # specials reserved to draw nothing, interlinear annotation
    (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D17A),  # shorthand and musical format controls
    (0xE0000, 0xE0FFF),                      # tags, and the variation selectors supplement
    (0xF0000, 0x10FFFF),                     # private use planes
)
_UNSEEN = re.compile(
    "[" + "".join(f"{re.escape(chr(a))}-{re.escape(chr(b))}" for a, b in _UNSEEN_RANGES) + "]")


def one_line(value: object) -> str:
    """``value`` as one line of visible text; None and NaN as nothing.

    What is removed is what ``_UNSEEN_RANGES`` lists, and the whitespace that a
    removal leaves behind. Text a reader *can* see is kept, whatever it says: ledger
    text is data, and hiding it is not the job. A few sequences that lean on a
    removed character are drawn differently without it (an emoji built with a
    joiner or a tag sequence, a variation form, a private-use glyph a font happens
    to draw); keeping any of them would keep the hidden channel open.
    """
    if value is None or (isinstance(value, float) and value != value):
        return ""
    return " ".join(_UNSEEN.sub("", " ".join(str(value).split())).split())


def _fence(text: str) -> str:
    """A run of backticks longer than any inside ``text``: the one fence that closes."""
    return "`" * (max((len(run) for run in re.findall("`+", text)), default=0) + 1)


def _span(part: str, fence: str) -> str:
    if not part:
        return ""
    # A span's text may not begin or end with a backtick; one space each side is dropped.
    pad = " " if part[0] == "`" or part[-1] == "`" else ""
    return fence + pad + part + pad + fence


def code_span(value: object) -> str:
    """``value`` as one line of inert markdown code, for a page where only the span matters.

    The dashboard draws a flag's reason with it: inside a code span a URL is not a link
    and nothing is redrawn. The two measures :func:`md_code` adds for a GitHub body (a
    zero-width space after every ``@``, a pipe written as an entity between two spans)
    have no place there: the first would plant an invisible character in text a reviewer
    copies, the second would split the span.
    """
    text = one_line(value)
    return _span(text, _fence(text))


def md_code(value: object) -> str:
    """``value`` as a markdown code span that renders nothing but its own text.

    Ledger text is data. Inside a code span GitHub treats nothing as markup, a
    link, a reference, HTML, an emoji or maths, and a mention notifies nobody.
    Two things a code span does not cover are handled here. A pipe ends a table
    cell even inside one, so the text is split around each pipe and the pipe
    written as an entity between the spans. And a workflow can match on the raw
    body rather than on what is drawn, so a zero-width space after every ``@``
    keeps any ``@name`` in the ledger from appearing in the body at all.
    """
    text = one_line(value).replace("@", "@\u200b")
    fence = _fence(text)
    return "&#124;".join(_span(part, fence) for part in text.split("|"))


def _ratio(value: float, defined: bool, why: str) -> str:
    return f"{value:.3f}" if defined else f"undefined ({why})"


def _metric_rows(detection: dict) -> list[tuple[str, str]]:
    """The rule tier's measured quality, with a ratio over nothing said to be undefined."""
    metrics, defined = detection["metrics"], detection["defined"]
    flagged, truth = metrics["flagged"], metrics["true_anomalies"]
    return [
        ("Population", "{:,} entries".format(metrics["population"])),
        ("Injected anomalies", f"{truth:,}"),
        ("Flagged", "{:,} ({:.2%} of the population)".format(flagged, metrics["flag_rate"])),
        ("True positives", "{:,}".format(metrics["true_positives"])),
        ("False positives", "{:,}".format(metrics["false_positives"])),
        ("False negatives", "{:,}".format(metrics["false_negatives"])),
        ("Precision", _ratio(metrics["precision"], defined["precision"], "nothing was flagged")),
        ("Recall", _ratio(metrics["recall"], defined["recall"], "the labels mark no anomaly")),
        ("F1", _ratio(metrics["f1"], defined["f1"], "needs both of the above")),
    ]


def _read_as(row: dict) -> str:
    if row.get("held_out"):
        return "held out"
    if row["definitional"] is None:
        return "not a generator archetype"
    return "definitional" if row["definitional"] else "not definitional"


def _controls_sentence(controls: dict, code: Callable[[object], str]) -> str:
    """The controls as one line, every string from a file through ``code``."""
    if controls["source"] is None:
        origin = "the synthetic company's (no controls file beside the ledger)"
    else:
        origin = "from " + code(controls["source"])
        if controls["default"]:
            origin += ", the same as the synthetic company's"
    return "approvers {} (JET-12); approval limit {} (JET-06); {}".format(
        ", ".join(code(name) for name in controls["manual_entry_approvers"]),
        format_limit(controls["approval_limit"]), origin)


def _years(payload: dict) -> str:
    return ", ".join(str(year) for year in payload["fiscal_years"]) or "none"


def _flag_count(count: int | None) -> str:
    return jets.NOT_RUN if count is None else f"{count:,}"


def _gap_sentences(payload: dict) -> list[str]:
    """The gaps in the words every surface uses; none of them is the ledger's."""
    return [jets.Coverage(gap["test_id"], gap["entries_in_scope"], gap["entries_left_out"],
                          tuple(gap["reasons"])).sentence() for gap in payload["coverage_gaps"]]


def _model_sentence(model: dict) -> str:
    return ("The Isolation Forest flags the top {:.1%} of entries by rank, at least one: "
            "{:,} of {:,}.".format(model["top_pct"], model["flagged"], model["n_entries"]))


def _features_sentence(model: dict) -> str:
    text = "{} features supplied, {} used".format(model["n_features_in"], model["n_features_used"])
    if model["dropped_constant"]:
        text += "; dropped as constant: " + ", ".join(model["dropped_constant"])
    if model["unrecorded"]:
        text += "; held at the middle where the ledger does not record the value: " + ", ".join(
            model["unrecorded"])
    return text + "."


def _review_sentences(review: dict) -> list[str]:
    lines = [
        "Entries with a note: {:,}. Decided: {:,} of {:,} flagged entries. Outstanding: {:,}."
        .format(review["narratives"], review["decided_flagged"], review["flagged"],
                review["outstanding"])
    ]
    if review["by_decision"]:
        kinds = ", ".join(f"{name} {count:,}" for name, count in review["by_decision"].items())
        line = f"Latest decision on each decided entry: {kinds}."
        elsewhere = review["decided"] - review["decided_flagged"]
        if elsewhere > 0:
            line += " {:,} of those entries {} not flagged in this run.".format(
                elsewhere, "is" if elsewhere == 1 else "are")
        lines.append(line)
    if review["other_ledgers"]:
        lines.append("The file also holds rows for {:,} other ledger(s), not counted here."
                     .format(review["other_ledgers"]))
    return lines


def _materiality_line(m: dict) -> str:
    """The figures as one line, from the payload (the selection memo prints the same), and
    the fiscal year they are set for."""
    line = figures_line(m)
    if m["fiscal_year"] is not None:
        line += f"; fiscal year {m['fiscal_year']}"
    return line


def _band_counts_line(counts: dict) -> str:
    return ", ".join(f"{band} {count:,}" for band, count in counts.items())


def _materiality_lines(payload: dict, wrap: textwrap.TextWrapper) -> list[str]:
    if "materiality" not in payload:
        return []
    m = payload["materiality"]
    return [*wrap.wrap(m["note"]), *wrap.wrap(m["fiscal_year_note"]),  # ahead of the figures
            "Materiality " + _materiality_line(m),
            "  Flagged entries by band: " + _band_counts_line(m["flagged_by_band"])]


def _materiality_section(payload: dict) -> list[str]:
    if "materiality" not in payload:
        return []
    m = payload["materiality"]
    return ["", "### Materiality", "", m["note"], "", m["fiscal_year_note"], "",
            *_table(("", ""), [("Figures", _materiality_line(m)),
                                ("Flagged entries by band", _band_counts_line(m["flagged_by_band"]))])]


def render_text(payload: dict) -> str:
    wrap = textwrap.TextWrapper(width=96, initial_indent="  ", subsequent_indent="  ")
    model, out = payload["model_tier"], []
    out += [
        "LedgerLens summary, {}".format(payload["run_date"]),
        "",
        *textwrap.wrap(payload["caveat"], 96),
        "",
        "Ledger      {}".format(one_line(payload["ledger"]) or "(a frame, not a file)"),
        "Identity    {}".format(one_line(payload["ledger_id"])),
        # one line, as the ledger's is: a name or a path (spaces and hyphens included) is
        # never split
        "Controls    " + _controls_sentence(payload["controls"], one_line),
        "Population  {:,} entries / {:,} lines; fiscal years {}".format(
            payload["entries"], payload["lines"], _years(payload)),
        *_materiality_lines(payload, wrap),
        "",
        "Rule tier",
        "  {:,} of {:,} entries flagged ({:.2%}); {:,} flags raised (an entry can raise several)"
        .format(payload["flagged"], payload["entries"], payload["flag_rate"],
                payload["flags_raised"]),
    ]
    for test_id, count in payload["flags_by_test"].items():
        name = jets.REGISTRY[test_id][0] if test_id in jets.REGISTRY else ""
        out.append(f"  {one_line(test_id)}  {name:<38}{_flag_count(count):>7}")
    if payload["coverage_gaps"]:
        out += ["", *wrap.wrap(payload["coverage_note"])]
        for sentence in _gap_sentences(payload):
            out += wrap.wrap(sentence)
    out += ["", "Model tier"]
    out += wrap.wrap(model["caveat"])
    out += wrap.wrap(_model_sentence(model)) + wrap.wrap(_features_sentence(model))
    out += ["", "Tier agreement"]
    out += wrap.wrap(payload["tier_agreement_caveat"])
    out += [f"  {one_line(name):<12}{count:>8,}" for name, count in payload["tier_agreement"].items()]

    if "detection" in payload:
        out += ["", "Detection against the labels (rule tier only)"]
        out += wrap.wrap(payload["detection_caveat"])
        out += [f"  {label:<20}{value}" for label, value in _metric_rows(payload["detection"])]
        out.append("  Recall by archetype" + (
            "" if payload["detection"]["by_archetype"] else ": the labels mark no anomaly"))
        for row in payload["detection"]["by_archetype"]:
            caught = "{:,} of {:,}".format(row["caught"], row["n"])
            out.append("    {:<28}{:>12}  {:.3f}  {}".format(
                one_line(row["anomaly_type"]), caught, row["recall"],
                _read_as(row)))

    top = payload["top_exceptions"]
    out += ["", f"Top {len(top)} by rule score (the model score only breaks ties)"]
    width = max((len(one_line(e["entry_id"])) for e in top), default=0)
    for e in top:
        out.append("  {:<{}}  {}  rule {:>4.1f}  model {:.3f}  {:<10}  {}  ${:,.2f}".format(
            one_line(e["entry_id"]), width, one_line(e["posting_date"]), e["risk_score"],
            e["model_score"], one_line(e["agreement"]), one_line(e["tests_fired"]),
            e["entry_amount"]) + (f"  {e['materiality_band']}" if "materiality_band" in e else ""))
    if not top:
        out.append("  no entry was flagged")

    if "review" in payload and payload["review"]["exists"]:
        out += ["", "Review ({})".format(one_line(payload["review"]["review_db"]))]
        for sentence in _review_sentences(payload["review"]):
            out += wrap.wrap(sentence)
    out += ["", "Notes"]
    for note in payload["notes"]:
        out += textwrap.wrap(note, 96, initial_indent="  - ", subsequent_indent="    ")
    return "\n".join(out)


def _table(
    header: tuple[str, ...], rows: Sequence[tuple[str, ...]], right: tuple[int, ...] = (),
) -> list[str]:
    rule = ["---:" if i in right else "---" for i in range(len(header))]
    return ["| " + " | ".join(cells) + " |" for cells in (header, tuple(rule), *rows)]


def render_markdown(payload: dict) -> str:
    """Markdown for a GitHub Issue. Every ledger-derived string goes through ``md_code``."""
    model = payload["model_tier"]
    versions = ", ".join(f"{name} {md_code(version)}" for name, version in payload["versions"].items())
    out = [
        "## LedgerLens summary, {}".format(payload["run_date"]),
        "",
        "> " + payload["caveat"],
        "",
        *_table(("", ""), [
            ("Ledger", "{} ({})".format(md_code(payload["ledger"]) or "a frame, not a file",
                                        md_code(payload["ledger_id"]))),
            ("Controls", _controls_sentence(payload["controls"], md_code)),
            ("Population", "{:,} entries, {:,} lines; fiscal years {}".format(
                payload["entries"], payload["lines"], _years(payload))),
            ("Flagged by the rule tier", "{:,} entries ({:.2%})".format(
                payload["flagged"], payload["flag_rate"])),
            ("Flags raised", "{:,} (an entry can raise several)".format(payload["flags_raised"])),
            ("Versions", versions),
        ]),
        *_materiality_section(payload),
        "",
        "### Rule tier: flags by test",
        "",
        *_table(("Test", "Name", "Flags"), [
            (md_code(test_id), jets.REGISTRY[test_id][0] if test_id in jets.REGISTRY else "",
             _flag_count(count))
            for test_id, count in payload["flags_by_test"].items()
        ], right=(2,)),
        *(["", payload["coverage_note"], "",
           *(f"- {sentence}" for sentence in _gap_sentences(payload))]
          if payload["coverage_gaps"] else []),
        "",
        "### Model tier",
        "",
        model["caveat"],
        _model_sentence(model),
        _features_sentence(model),
        "",
        "### Tier agreement",
        "",
        payload["tier_agreement_caveat"],
        "",
        *_table(("Tiers", "Entries"), [
            (md_code(name), f"{count:,}") for name, count in payload["tier_agreement"].items()
        ], right=(1,)),
    ]

    if "detection" in payload:
        out += [
            "",
            "### Detection against the labels (rule tier only)",
            "",
            "> " + payload["detection_caveat"],
            "",
            *_table(("Metric", "Value"), _metric_rows(payload["detection"])),
            "",
        ]
        if payload["detection"]["by_archetype"]:
            out += _table(("Archetype", "Caught", "Recall", "Read as"), [
                (md_code(row["anomaly_type"]), "{:,} of {:,}".format(row["caught"], row["n"]),
                 "{:.3f}".format(row["recall"]), _read_as(row))
                for row in payload["detection"]["by_archetype"]
            ], right=(1, 2))
        else:
            out.append("The labels mark no anomaly, so there is no recall by archetype.")

    top = payload["top_exceptions"]
    out += ["", f"### Top {len(top)} by rule score", "",
            "Ordered by the rule score; the model score only breaks ties.", ""]
    if top:
        banded = "materiality_band" in top[0]  # the band is this tool's own word, never ledger text
        out += _table(
            ("Entry", "Posted", "Amount", *(("Band",) if banded else ()),
             "Rule score", "Model score", "Tiers", "Tests", "Description"),
            [(md_code(e["entry_id"]), md_code(e["posting_date"]), "{:,.2f}".format(e["entry_amount"]),
              *((e["materiality_band"],) if banded else ()),
              "{:.1f}".format(e["risk_score"]), "{:.3f}".format(e["model_score"]),
              md_code(e["agreement"]), md_code(e["tests_fired"]), md_code(e["description"]))
             for e in top],
            right=(2, 4, 5) if banded else (2, 3, 4),
        )
    else:
        out.append("No entry was flagged.")

    if "review" in payload and payload["review"]["exists"]:
        out += ["", "### Review", "", *_review_sentences(payload["review"])]
    out += ["", "### Notes", ""] + [f"- {note}" for note in payload["notes"]]
    return "\n".join(out)


def render(payload: dict, fmt: str = "text") -> str:
    if fmt == "json":
        return json.dumps(payload, indent=2)
    if fmt == "markdown":
        return render_markdown(payload)
    if fmt == "text":
        return render_text(payload)
    raise ValueError(f"unknown format {fmt!r}; expected one of {', '.join(FORMATS)}")
