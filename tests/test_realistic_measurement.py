"""docs/realistic.md quotes the one realistic measurement as `generate`, `test` and `score`
printed it, and the README repeats its figures. This regenerates the two measured ledgers
(REALISTIC_SEED: the realistic ledger and the ordinary one of the same seed), checks both against
their pinned ledger_digest, and runs the registered commands again, in process, from a folder laid
out as the tag's worktree was, on whatever machine runs the tests: a platform or a dependency that
reads them differently fails here, and its figures would be re-measured ones, not the ones
measured at the freeze (CLAUDE.md, rule 11)."""

import contextlib
import hashlib
import io
import os
import re
from pathlib import Path

import pandas as pd
import pytest

from ledgerlens.cli import main
from ledgerlens.ingest import ledger_digest, load_csv, prepare
from ledgerlens.realistic import REALISTIC_SEED, RealisticActivity

ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "docs" / "realistic.md").read_text(encoding="utf-8")

#: The realistic ledger as measured from the commit tagged realistic-freeze (REALISTIC_SEED).
REALISTIC_LEDGER_SHA256 = "f44c414d728a1188dc10ee266e1e9a63ea1418aae29d1b164493c242c7b09da4"
#: The ordinary ledger of the same seed, measured beside it.
ORDINARY_LEDGER_SHA256 = "9bc643434bdae97e5d8ea2b078fa98e342f38a08ef6301a3e6921b79666cf1a8"
#: The files of text and booleans `generate` wrote at the measurement, by their sha256 as
#: recorded then: their bytes do not depend on how a pandas version writes a number (a ledger's
#: do, hence its ledger_digest).
WRITTEN_SHA256 = {
    "out/realistic-measurement/M/realistic-activity.csv":
        "1f6f008b243f29a5484ea31c34df2ff4f9459e9165cd0fb369d0eb8a40a77cdd",
    "out/realistic-measurement/M/realistic-labels.csv":
        "0cdf1fa81e29c578509758f3094947bb7f30d330a7628e61e3b34dc1cafefb88",
    "out/realistic-measurement/O/labels.csv":
        "a79dee098396a4eb1c3a7c866429a5a752e290e880b8f10d3f564f8288fd558d",
}

M_DIR, O_DIR = "out/realistic-measurement/M", "out/realistic-measurement/O"
#: The registered commands, as they were typed at the root of the tag's worktree.
GENERATE = (f"generate --realistic --out-dir {M_DIR}",
            f"generate --seed {REALISTIC_SEED} --out-dir {O_DIR}")
COMMANDS = (
    f"test {M_DIR}/realistic-ledger.csv --labels {M_DIR}/realistic-labels.csv"
    f" --activity {M_DIR}/realistic-activity.csv",
    f"score {M_DIR}/realistic-ledger.csv --labels {M_DIR}/realistic-labels.csv"
    f" --activity {M_DIR}/realistic-activity.csv",
    f"test {O_DIR}/ledger.csv --labels {O_DIR}/labels.csv",
    f"score {O_DIR}/ledger.csv --labels {O_DIR}/labels.csv",
)


def _printed(command):
    """The text block the document pastes after the line naming ``ledgerlens command``."""
    pattern = re.escape(f"`ledgerlens {command}`")
    match = re.search(pattern + r"[^`]*?\n\n```text\n(.*?)\n```", DOC, re.S)
    assert match, f"docs/realistic.md pastes no output for `ledgerlens {command}`"
    return match.group(1)


def _run(command):
    """What ``ledgerlens command`` prints, run in process from the current folder: the measurement
    printed nothing on stderr and exited 0 each time, so the rerun must too."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(command.split())
    assert code == 0, command
    assert err.getvalue() == "", (command, err.getvalue())
    return out.getvalue().rstrip("\n")


def _check_written(root):
    """The written files of text and booleans are, byte for byte, the ones recorded."""
    for path, digest in WRITTEN_SHA256.items():
        assert hashlib.sha256((root / path).read_bytes()).hexdigest() == digest, path


def _write(realistic_raw, realistic_ordinary_raw, root):
    """The two ledgers' files as `generate` writes them, at the registered paths under root."""
    lines, labels, activity = realistic_raw
    (root / M_DIR).mkdir(parents=True)
    (root / O_DIR).mkdir(parents=True)
    lines.to_csv(root / M_DIR / "realistic-ledger.csv", index=False)
    labels.to_csv(root / M_DIR / "realistic-labels.csv", index=False)
    activity.to_csv(root / M_DIR / "realistic-activity.csv", index=False)
    lines, labels = realistic_ordinary_raw
    lines.to_csv(root / O_DIR / "ledger.csv", index=False)
    labels.to_csv(root / O_DIR / "labels.csv", index=False)


@contextlib.contextmanager
def _at(folder):
    here = os.getcwd()
    os.chdir(folder)
    try:
        yield
    finally:
        os.chdir(here)


def test_the_fixtures_are_the_measured_ledgers(realistic_raw, realistic_ordinary_raw, tmp_path):
    lines, labels, activity = realistic_raw
    ordinary_lines, ordinary_labels = realistic_ordinary_raw
    assert ledger_digest(prepare(lines.copy())) == REALISTIC_LEDGER_SHA256
    assert ledger_digest(prepare(ordinary_lines.copy())) == ORDINARY_LEDGER_SHA256
    _write(realistic_raw, realistic_ordinary_raw, tmp_path)
    _check_written(tmp_path)
    # the strip-and-compare the measurement made on the two files: the realistic ledger without
    # its added entries is the ordinary one, line for line and label for label
    keep = activity.loc[activity["activity"] == RealisticActivity.ORDINARY, "entry_id"]
    pd.testing.assert_frame_equal(
        lines[lines["entry_id"].isin(keep)].reset_index(drop=True), ordinary_lines)
    pd.testing.assert_frame_equal(
        labels[labels["entry_id"].isin(keep)].reset_index(drop=True), ordinary_labels)


@pytest.fixture(scope="module")
def rerun(realistic_raw, realistic_ordinary_raw, tmp_path_factory):
    """The four registered `test` and `score` commands, run again on the measured ledgers."""
    root = tmp_path_factory.mktemp("worktree")
    _write(realistic_raw, realistic_ordinary_raw, root)
    with _at(root):
        return {command: _run(command) for command in COMMANDS}


def test_test_and_score_print_again_what_they_printed(rerun):
    for command in COMMANDS:
        assert rerun[command] == _printed(command), command


def test_generate_prints_again_what_it_printed(tmp_path):
    """The two generations, as registered: what each printed, and the ledgers each wrote."""
    with _at(tmp_path):
        for command in GENERATE:
            assert _run(command) == _printed(command), command
    assert ledger_digest(load_csv(tmp_path / M_DIR / "realistic-ledger.csv")) == REALISTIC_LEDGER_SHA256
    assert ledger_digest(load_csv(tmp_path / O_DIR / "ledger.csv")) == ORDINARY_LEDGER_SHA256
    _check_written(tmp_path)


# --- the README's section on the realistic ledger, and the document's reading -----------------

README_TEXT = (ROOT / "README.md").read_text(encoding="utf-8")


def _flat(text):
    """Text as a reader reads it: block-quote markers dropped and joined on whitespace."""
    return " ".join(" ".join(line.lstrip("> ") for line in text.splitlines()).split())


def _part(text, heading, end):
    """From ``heading`` to ``end``, read flat; empty when the heading is not there."""
    parts = text.split(heading, 1)
    return _flat(parts[1].split(end, 1)[0]) if len(parts) == 2 else ""


#: The README's section as a visitor reads it: from its heading to the next section's.
SECTION = _part(README_TEXT, "\n### The realistic ledger\n", "\n## ")
#: The measurement's part of docs/realistic.md.
MEASURED = _part(DOC, "\n## The measurement", "\n## Disclosures")

#: The caveat registered for every realistic figure, in its one wording (docs/realistic.md).
REALISTIC_CAVEAT = (
    "The realistic activity is multi-line business a company's books hold (payroll, allocations, "
    "invoices, bills, payments, accruals, corrections, suspense and intercompany amounts), drawn "
    "by one generator. These figures are one seed of patterns written for this project: not real "
    "books, and no evidence about any company's."
)


@pytest.fixture(scope="module")
def measured(realistic_raw, realistic_ordinary_raw):
    """Both ledgers' figures as `test` and `score` compute them, with the CLI's defaults."""
    from ledgerlens import evaluate, jets
    from ledgerlens.model import combine, score_ledger

    def figures(lines, labels, activity=None):
        df = prepare(lines.copy())
        flags = jets.run_all(df)
        scores, report = score_ledger(df)
        combined = combine(jets.score_entries(df, flags), scores)
        per_entry = lines.groupby("entry_id").size()
        out = {
            "lines": len(lines),
            "entries": int(lines["entry_id"].nunique()),
            "mean": float(per_entry.mean()),
            "metrics": evaluate.evaluate(flags, labels, df["entry_id"].unique()),
            "recall": evaluate.recall_by_archetype(flags, labels).set_index("anomaly_type"),
            "by_test": evaluate.precision_by_test(flags, labels).set_index("test_id"),
            "tiers": evaluate.compare_tiers(combined, labels).set_index("segment"),
            "lift": evaluate.model_lift(scores, labels).set_index("top_n"),
            "report": report,
        }
        if activity is not None:
            out["by_kind"] = evaluate.flags_by_activity(flags, activity).set_index("activity")
            added = activity.loc[activity["activity"] != RealisticActivity.ORDINARY, "entry_id"]
            out["added"] = len(added)
            out["added_mean"] = float(per_entry[per_entry.index.isin(set(added))].mean())
        return out

    return {"M": figures(*realistic_raw), "O": figures(*realistic_ordinary_raw)}


def _tests(cell):
    """``"JET-11 24, JET-12 5"`` as {test: entries}."""
    return {t: int(n) for t, n in (part.rsplit(" ", 1) for part in cell.split(", ") if part)}


def test_the_caveat_travels_with_every_realistic_figure():
    registered = DOC.split("\n### The caveat that travels with every realistic figure\n", 1)[1]
    assert _flat(registered.strip().split("\n\n", 1)[0]) == REALISTIC_CAVEAT
    assert REALISTIC_CAVEAT in MEASURED and REALISTIC_CAVEAT in SECTION
    # the existing caveats, in their one wording, beside the figures they qualify
    from ledgerlens.evaluate import DETECTION_CAVEAT, MODEL_TIER_CAVEAT

    assert DETECTION_CAVEAT in SECTION and MODEL_TIER_CAVEAT in SECTION
    assert SECTION.index(DETECTION_CAVEAT[:40]) < SECTION.index("| Precision |")
    assert SECTION.index(MODEL_TIER_CAVEAT[:40]) > SECTION.index("| Top N by model score |")


def test_the_readme_quotes_the_two_ledgers_sizes(measured):
    m, o = measured["M"], measured["O"]
    assert f"| realistic | {m['entries']:,} | {m['lines']:,} | {m['mean']:.2f} |" in SECTION
    assert f"| ordinary, same seed | {o['entries']:,} | {o['lines']:,} | {o['mean']:.2f} |" in SECTION
    assert (f"{m['added']:,} of the realistic ledger's entries are the added activity, at "
            f"{m['added_mean']:.2f} lines each on average") in SECTION
    for text in (SECTION, MEASURED):
        assert "Measured on 2026-12-02" in text or "Made once, on 2026-12-02" in text
    assert (f"M has {m['entries']:,} entries and {m['lines']:,} lines, {m['mean']:.2f} lines per "
            f"entry") in MEASURED
    assert (f"{m['added']:,} of its entries are the added realistic activity, at "
            f"{m['added_mean']:.2f} lines per added entry") in MEASURED
    assert f"O has {o['entries']:,} entries and {o['lines']:,} lines, {o['mean']:.2f}" in MEASURED


def test_the_rule_tier_figures_are_the_measured_ones(measured):
    m, o = measured["M"]["metrics"], measured["O"]["metrics"]
    assert f"| Precision | {m['precision']:.3f} | {o['precision']:.3f} |" in SECTION
    assert f"| Recall | {m['recall']:.3f} | {o['recall']:.3f} |" in SECTION
    assert f"| Entries flagged | {m['flagged']} | {o['flagged']} |" in SECTION
    assert f"| Of them, not anomalies | {m['false_positives']} | {o['false_positives']} |" in SECTION
    assert f"Precision: {m['precision']:.3f} on M, {o['precision']:.3f} on O." in MEASURED
    assert (f"M flags {m['flagged']} entries, {m['true_positives']} of them anomalies and "
            f"{m['false_positives']} not; O flags {o['flagged']}, {o['true_positives']} of them "
            f"anomalies and {o['false_positives']} not.") in MEASURED
    assert f"Recall: {m['recall']:.3f} on both." in MEASURED and m["recall"] == o["recall"]
    # every archetype caught on both, from the same entries
    for side in ("M", "O"):
        assert (measured[side]["recall"]["recall"] == 1.0).all(), side
    pd.testing.assert_series_equal(measured["M"]["recall"]["n"], measured["O"]["recall"]["n"])
    assert "| Recall by archetype | 1.0 for each of the eleven | 1.0 for each of the eleven |" in SECTION
    assert "Recall by archetype: 1.0 for each of the eleven on both ledgers" in MEASURED


def test_the_ordinary_entries_are_read_from_the_two_registered_pairs(measured):
    ordinary = measured["M"]["by_kind"].loc[RealisticActivity.ORDINARY]
    on_m = _tests(ordinary["tests"])
    on_o = measured["O"]["by_test"]["entries_flagged"].astype(int).to_dict()
    moved = sorted(t for t in on_o if on_m.get(t, 0) != on_o[t])
    assert moved == ["JET-09", "JET-11"]
    o_flagged = measured["O"]["metrics"]["flagged"]
    assert (f"M's `ordinary` row flags {int(ordinary['flagged'])} entries, against O's {o_flagged} "
            "flagged entries") in MEASURED
    assert (f"JET-09 flags {on_m['JET-09']} of the ordinary entries on M against {on_o['JET-09']} "
            f"on O, and JET-11 {on_m['JET-11']} against {on_o['JET-11']}") in MEASURED
    same = ", ".join(f"{t} {on_o[t]}" for t in sorted(on_o) if t not in moved)
    assert f"each of the other ten tests flags as many on M as on O ({same})" in MEASURED
    assert (f"the realistic ledger's tests flag {int(ordinary['flagged'])} where the ordinary "
            f"ledger's flag {o_flagged}: JET-09 flags {on_m['JET-09']} of them where it flags "
            f"{on_o['JET-09']}, and JET-11 {on_m['JET-11']} where it flags {on_o['JET-11']}; the "
            "other ten tests flag as many as on the ordinary ledger") in SECTION


def test_the_flags_on_the_activity_are_the_measured_ones(measured):
    by_kind = measured["M"]["by_kind"]
    assert list(by_kind.index) == list(RealisticActivity.ALL)
    for kind in RealisticActivity.ALL[1:]:
        row = by_kind.loc[kind]
        cells = (f"| {kind} | {int(row.entries):,} | {int(row.flagged)} | {row.flag_rate:.1%} "
                 f"| {row.tests or 'none'} |")
        assert cells in SECTION, kind
    added = by_kind.drop(RealisticActivity.ORDINARY)
    flagged_by = {}
    for kind, row in added.iterrows():
        for test, n in _tests(row["tests"]).items():
            flagged_by.setdefault(test, {})[kind] = n
    # the two registered groups, and no test outside them
    assert sorted(flagged_by) == ["JET-11", "JET-12"]
    jet11, jet12 = flagged_by["JET-11"], flagged_by["JET-12"]
    entries = added["entries"].astype(int)
    assert jet11 == {"allocation": 24, "remittance": 23}  # as the sentences below spell them
    assert jet12 == {"allocation": 5, "accrual": 1, "correction": 3, "suspense": 1,
                     "intercompany": 3}
    assert (f"JET-11 flags {jet11['allocation']} of the {entries['allocation']} allocations and "
            f"{jet11['remittance']} of the {entries['remittance']} remittances. JET-08 flags none "
            "of the added entries.") in MEASURED
    assert (f"JET-12 flags {jet12['allocation']} of the {entries['allocation']} allocations, "
            f"{jet12['accrual']} of the {entries['accrual']} accruals, {jet12['correction']} of "
            f"the {entries['correction']} corrections, {jet12['suspense']} of the "
            f"{entries['suspense']} suspense entries and {jet12['intercompany']} of the "
            f"{entries['intercompany']} intercompany entries. JET-07, JET-02, JET-03 and JET-04 "
            "flag none of the added entries.") in MEASURED
    unflagged = [k for k, row in added.iterrows() if int(row.flagged) == 0]
    assert unflagged == ["payroll", "sales_invoice", "vendor_bill", "partial_payment",
                         "accrual_reversal"]
    assert (f"The payroll runs ({entries['payroll']}), sales invoices "
            f"({entries['sales_invoice']}), vendor bills ({entries['vendor_bill']}), partial "
            f"payments ({entries['partial_payment']}) and accrual reversals "
            f"({entries['accrual_reversal']}) are flagged by no test.") in MEASURED
    assert (f"JET-11's flags on {jet11['allocation']} allocations and {jet11['remittance']} "
            "remittances, and none from JET-08") in SECTION
    assert (f"JET-12's flags on {jet12['allocation']} allocations, {jet12['accrual']} accrual, "
            f"{jet12['correction']} corrections, {jet12['suspense']} suspense entry and "
            f"{jet12['intercompany']} intercompany entries, and none from the other four") in SECTION
    for text in (SECTION, MEASURED):
        assert "not why" in text and "no cause is claimed" in text.lower()


def test_the_model_tier_figures_are_the_measured_ones(measured):
    m, o = measured["M"], measured["O"]
    assert m["report"].dropped_constant == [] and m["report"].n_features_used == 16
    assert o["report"].dropped_constant == ["n_lines", "posting_lag_days"]
    assert o["report"].n_features_used == 14
    assert "On M the model uses all 16 features supplied" in MEASURED
    assert "On O it uses 14, and drops both as constant." in MEASURED
    assert ("On the realistic ledger `n_lines` and `posting_lag_days` vary, and the model uses all "
            "16 features; on the ordinary ledger both are constant, and dropped") in SECTION
    names = {"both": "both tiers agree", "rules only": "rules only", "model only": "model only",
             "neither": "neither"}
    budgets = {}
    for side in ("M", "O"):
        tiers = measured[side]["tiers"]
        budgets[side] = int(tiers.loc["model only", "entries"] + tiers.loc["both", "entries"])
    for segment, name in names.items():
        mt, ot = m["tiers"].loc[segment], o["tiers"].loc[segment]
        cells = (f"| {name} | {int(mt.entries):,} | {int(mt.true_anomalies)} "
                 f"| {int(ot.entries):,} | {int(ot.true_anomalies)} |")
        assert cells in SECTION, segment
    assert (f"The model's budget is {budgets['M']} entries on the realistic ledger and "
            f"{budgets['O']} on the ordinary one") in SECTION
    mt, ot = m["tiers"], o["tiers"]
    assert (f"M's budget is {budgets['M']} entries, and its segments are both tiers "
            f"{int(mt.loc['both', 'entries'])} entries ({int(mt.loc['both', 'true_anomalies'])} "
            f"anomalies), rules only {int(mt.loc['rules only', 'entries'])} "
            f"({int(mt.loc['rules only', 'true_anomalies'])}), model only "
            f"{int(mt.loc['model only', 'entries'])} ({int(mt.loc['model only', 'true_anomalies'])}) "
            f"and neither {int(mt.loc['neither', 'entries']):,} "
            f"({int(mt.loc['neither', 'true_anomalies'])}).") in MEASURED
    assert (f"O's budget is {budgets['O']} entries, and its segments are both tiers "
            f"{int(ot.loc['both', 'entries'])} ({int(ot.loc['both', 'true_anomalies'])}), rules only "
            f"{int(ot.loc['rules only', 'entries'])} ({int(ot.loc['rules only', 'true_anomalies'])}), "
            f"model only {int(ot.loc['model only', 'entries'])} "
            f"({int(ot.loc['model only', 'true_anomalies'])}) and neither "
            f"{int(ot.loc['neither', 'entries']):,} ({int(ot.loc['neither', 'true_anomalies'])}).") in MEASURED
    cuts = (25, 50, 100, 200)
    for top_n in cuts:
        cells = (f"| {top_n} | {int(m['lift'].loc[top_n, 'true_anomalies'])} "
                 f"| {int(o['lift'].loc[top_n, 'true_anomalies'])} |")
        assert cells in SECTION, top_n
    counts = {side: [int(measured[side]["lift"].loc[n, "true_anomalies"]) for n in cuts]
              for side in ("M", "O")}
    assert all(a < b for a, b in zip(counts["M"], counts["O"]))  # "fewer at each cut"
    assert "At each cut the realistic ledger's top N holds fewer anomalies than the ordinary ledger's" in SECTION
    assert (f"M's top N holds {', '.join(map(str, counts['M'][:3]))} and {counts['M'][3]}, and O's "
            f"{', '.join(map(str, counts['O'][:3]))} and {counts['O'][3]}") in MEASURED
    for text in (SECTION, MEASURED):
        assert "no new anomaly type" in text


#: The parts of the README outside the section that quote the realistic model figures.
SECOND_TIER = _part(README_TEXT, "\n## The second tier, and what it is actually worth\n",
                    "\n### The held-out ledger\n")
LIMITATIONS = _part(README_TEXT, "\n## Limitations\n", "\n## ")


def test_the_model_headline_and_the_limitation_point_at_the_realistic_counts(measured):
    """The re-ranker headline and the multi-line limitation each give the realistic ledger's
    anomalies at all four printed cuts beside the ordinary ledger's, as counts (no lift ratio,
    no cut alone), with the realistic caveat in its one wording."""
    cuts = (25, 50, 100, 200)
    counts = {side: [int(measured[side]["lift"].loc[n, "true_anomalies"]) for n in cuts]
              for side in ("M", "O")}
    pointer = (f"top 25, 50, 100 and 200 hold {', '.join(map(str, counts['M'][:3]))} and "
               f"{counts['M'][3]} anomalies, against {', '.join(map(str, counts['O'][:3]))} and "
               f"{counts['O'][3]} on the ordinary ledger of the same seed")
    for name, text in (("the second tier", SECOND_TIER), ("the limitations", LIMITATIONS)):
        assert pointer in text, name
        assert REALISTIC_CAVEAT in text, name
        assert "lift" not in text[text.index(pointer):text.index(pointer) + len(pointer) + 80], name
    assert SECOND_TIER.index("The model is a strong re-ranker") < SECOND_TIER.index(pointer)
    # the limitation says what was fixed for longer entries, and names every simplification
    for needed in ("JET-08 and the model's three pair features read an entry of more than two "
                   "lines by its account pairs", "`amount_z_in_account` sizes it by its largest line",
                   "are its lowest-numbered line's", "stay open", "never funded",
                   "keyed after `--end`"):
        assert needed in LIMITATIONS, needed
