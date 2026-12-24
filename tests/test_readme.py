"""The README quotes numbers. Each one here is computed from the default ledger and then looked
for in the README's text, so a figure that moves fails a test instead of going stale on the page
(the QuickBooks paragraph's figures are pinned beside the fixture replay, in tests/test_cli.py).

It checks that the figures are the measured ones. It cannot check that they mean what a
reader takes them to mean: that is what the caveat beside each of them is for.
"""

import inspect
import io
import re
import shlex
from pathlib import Path

import pandas as pd
import pytest

from ledgerlens import evaluate, importer, ingest, jets
from ledgerlens.cli import main
from ledgerlens.features import FEATURE_COLUMNS
from ledgerlens.model import combine, score_ledger
from ledgerlens.schema import ACCOUNT_TYPES, REQUIRED_COLUMNS, SOURCES, AnomalyType

README_PATH = Path(__file__).resolve().parents[1] / "README.md"
README = " ".join(README_PATH.read_text(encoding="utf-8").split())
#: What a visitor sees before the first section: the whole README is joined on whitespace, so
#: the first heading is the first " ## ".
FIRST_SCREEN = README.split(" ## ", 1)[0]

#: The README writes small counts as words; a pinned figure has to be looked for as one.
WORDS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
         "eleven", "twelve", "thirteen", "fourteen")


@pytest.fixture(scope="module")
def measured(ledger, labels):
    flags = jets.run_all(ledger)
    scores, _ = score_ledger(ledger)
    combined = combine(jets.score_entries(ledger, flags), scores)
    return {
        "metrics": evaluate.evaluate(flags, labels, ledger["entry_id"].unique()),
        "recall": evaluate.recall_by_archetype(flags, labels).set_index("anomaly_type"),
        "attribution": evaluate.attribution(flags, labels).set_index("anomaly_type"),
        "flags": flags,
        "labels": labels,
        "by_test": evaluate.precision_by_test(flags, labels).set_index("test_id"),
        "tiers": evaluate.compare_tiers(combined, labels).set_index("segment"),
        "lift": evaluate.model_lift(scores, labels).set_index("top_n"),
    }


def test_the_first_screen_quotes_the_headline_with_its_caveat(measured):
    m = measured["metrics"]
    circular = len(AnomalyType.ALL) - len(evaluate.NOT_DEFINITIONAL)
    assert (f"({m['population']:,} entries), the rule tier's precision is {m['precision']:.3f} "
            f"and its recall {m['recall']:.3f}") in FIRST_SCREEN
    assert (f"{WORDS[circular]} of the {WORDS[len(AnomalyType.ALL)]} archetypes are injected "
            "by the definition the test looks for") in FIRST_SCREEN
    assert "Those figures are partly circular" in FIRST_SCREEN
    assert "and the other three are not measurements of detection either" in FIRST_SCREEN
    assert "](docs/demo.gif)" in FIRST_SCREEN


def test_every_link_to_a_section_reaches_a_heading():
    raw = re.sub(r"```.*?```", "", README_PATH.read_text(encoding="utf-8"), flags=re.S)
    slugs = {re.sub(r"[^\w\- ]", "", h.strip().lower().replace("`", "")).replace(" ", "-")
             for h in re.findall(r"^#{1,6} (.+)$", raw, flags=re.M)}
    anchors = re.findall(r"\]\(#([^)]+)\)", raw)
    assert anchors, "the first screen's contents list links its sections"
    assert [a for a in anchors if a not in slugs] == []


def test_the_results_table_is_what_the_default_ledger_measures(measured):
    m = measured["metrics"]
    assert f"({m['population']:,} entries, {m['true_anomalies']} injected anomalies" in README
    assert f"| Precision | **{m['precision']:.3f}** | {m['true_positives']} of the {m['flagged']} flagged" in README
    assert f"| Recall | **{m['recall']:.3f}** | {m['true_positives']} of {m['true_anomalies']} found" in README
    assert f"| F1 | **{m['f1']:.3f}** |" in README
    assert f"| Flag rate | {m['flag_rate']:.2%} of population | {m['flagged']} of {m['population']:,} entries" in README
    jet12 = measured["by_test"].loc["JET-12"]
    false_flags = int(jet12["entries_flagged"] - jet12["true_positives"])
    assert f"{false_flags} of the {m['false_positives']} that were not come from JET-12" in README
    # the caveat is in the table's own rows, not only in the paragraph after it
    circular = len(AnomalyType.ALL) - len(evaluate.NOT_DEFINITIONAL)
    assert (f"and partly circular: {WORDS[circular]} of the {WORDS[len(AnomalyType.ALL)]} archetypes "
            "are injected by the definition their test looks for. The other "
            f"{WORDS[len(evaluate.NOT_DEFINITIONAL)]} are caught mostly by tests written for "
            "something else") in README


def test_the_attribution_table_is_what_the_default_ledger_measures(measured):
    """Which test caught each archetype: the row for every archetype, as evaluate counts it."""
    assert "| Archetype | Test written for it | Caught | By that test | By other tests |" in README
    for archetype, row in measured["attribution"].iterrows():
        mine = row.intended_test or "none"
        by_mine = int(row.by_intended_test) if row.intended_test else "\u2014"
        cells = (f"| `{archetype}` | {mine} | {int(row.caught)} of {int(row.n)} | {by_mine} "
                 f"| {int(row.by_other_tests)} |")
        assert cells in README, archetype


def test_the_tier_and_lift_tables_are_what_the_default_ledger_measures(measured):
    names = {"both": r"\*\*both tiers agree\*\*", "rules only": "rules only",
             "model only": "model only", "neither": "neither"}
    for segment, row in measured["tiers"].iterrows():
        cells = (rf"\| {names[segment]} \| {int(row.entries):,} \| {int(row.true_anomalies)} "
                 rf"\| \**{row.precision:.3f}\** \|")
        assert re.search(cells, README), segment
    m = measured["metrics"]
    assert f"The base rate ({m['true_anomalies']} of {m['population']:,} is {m['true_anomalies'] / m['population']:.3f})" in README
    for top_n in (25, 50, 100):
        row = measured["lift"].loc[top_n]
        cells = (rf"\| {top_n} \| {int(row.true_anomalies)} \| {row.precision:.2f} "
                 rf"\| \**{row.lift_vs_random:.0f}x\** \|")
        assert re.search(cells, README), top_n
    assert "Read the lift as re-ranking, not as detection" in README
    # "almost every anomaly the model ranks highly" holds of anomalies, not of entries:
    # most of the entries the model flags, the rules did not
    both, alone = measured["tiers"].loc["both"], measured["tiers"].loc["model only"]
    assert both.true_anomalies / (both.true_anomalies + alone.true_anomalies) > 0.9
    assert both.entries < alone.entries
    assert "Almost every anomaly the model ranks highly, the rules had already caught." in README


def test_the_archetype_table_and_the_benford_example_are_what_the_default_ledger_measures(
        ledger, labels, measured):
    from ledgerlens.benford import benford_test

    scores, _ = score_ledger(ledger)
    by_archetype = evaluate.score_by_archetype(scores, labels).set_index("anomaly_type")
    for archetype in ("round_amount", "unbalanced_entry", "benford_drift", "weekend_entry",
                      "duplicate_entry"):
        row = by_archetype.loc[archetype]
        assert f"| {archetype} | {row.mean_model_score:.3f} | {row.vs_normal:+.2f} |" in README, archetype

    digits = benford_test(ledger["abs_amount"], "population")
    assert f"MAD {digits['mad']:.5f} ({digits['conformity'].lower()})" in README.lower().replace("mad", "MAD")
    assert f"chi-square {digits['chi_square']:.2f} (critical 15.507 at 5%, 8 df) -> exceeds" in README
    assert digits["exceeds_critical"]
    assert (f"(observed {digits['observed_prop'][1]:.2%} of leading 1s against an expected "
            f"{digits['expected_prop'][1]:.2%})") in README

    m, jet12 = measured["metrics"], measured["by_test"].loc["JET-12"]
    false_flags = int(jet12["entries_flagged"] - jet12["true_positives"])
    assert f"JET-12 produces {false_flags} of the {m['false_positives']} false positives" in README
    assert m["false_positives"] - false_flags == 1  # "exactly **one** false positive" without it
    assert f"exactly **one** false positive across {m['population']:,} entries" in README


def test_the_prose_repeats_the_tables_figures_and_computes_its_counts(measured, ledger):
    """The bullets and paragraphs restate the tables' figures in words; each is looked for as
    the measured value spells it, and "eight of the eleven" comes from the archetype lists."""
    m = measured["metrics"]
    drift, pair = measured["recall"].loc["benford_drift"], measured["recall"].loc["rare_account_pair"]
    dormant = measured["recall"].loc["dormant_account"]
    share = measured["attribution"]
    flags, labels = measured["flags"], measured["labels"]

    def tests_on(ids):
        return set(flags.loc[flags["entry_id"].isin(ids), "test_id"])

    def ids_of(archetype):
        return set(labels.loc[labels["anomaly_type"] == archetype, "entry_id"])

    jet12 = measured["by_test"].loc["JET-12"]
    false_flags = int(jet12["entries_flagged"] - jet12["true_positives"])
    rate = m["true_anomalies"] / m["population"]
    assert f"({m['population']:,} entries, {m['true_anomalies']} injected anomalies at {rate:.1%}):" in README
    # Benford drift: every one caught, caught by JET-12 alone; the one missed keyed by an approver
    assert f"**Benford drift: {drift.recall:.2f} recall, all of it JET-12's.**" in README
    assert tests_on(ids_of("benford_drift")) == {"JET-12"}
    assert int(drift.missed) == 1 and "The one it missed was keyed by an approver." in README
    missed = ids_of("benford_drift") - set(flags["entry_id"])
    from ledgerlens.controls import DEFAULT_CONTROLS
    keyed_by = set(ledger.loc[ledger["entry_id"].isin(missed), "created_by"])
    assert keyed_by <= set(DEFAULT_CONTROLS.manual_entry_approvers)
    # rare account pairs: half by JET-08, the rest only by JET-09 and JET-12
    pairs = share.loc["rare_account_pair"]
    assert int(pairs.by_intended_test) * 2 == int(pairs.caught)
    assert f"**Rare account pairs: {pair.recall:.2f} recall, half of it JET-08's.**" in README
    assert (f"it caught {WORDS[int(pairs.by_intended_test)]} of the {WORDS[int(pairs.n)]}, and JET-09 "
            f"and JET-12 caught {WORDS[int(pairs.only_by_other_tests)]} more.") in README
    by_jet08 = set(flags.loc[flags["test_id"] == "JET-08", "entry_id"])
    assert tests_on(ids_of("rare_account_pair") - by_jet08) == {"JET-09", "JET-12"}
    # dormant accounts: every one caught, none by JET-09, which waits for its default quiet spell
    assert int(share.loc["dormant_account", "by_intended_test"]) == 0
    assert f"**Dormant accounts: {dormant.recall:.2f} recall, none of it JET-09's.**" in README
    quiet = inspect.signature(jets.jet_dormant_account).parameters["dormant_days"].default
    assert f"not to one that was active and then quiet for {quiet} days" in README
    assert tests_on(ids_of("dormant_account")) == {"JET-08", "JET-12"}
    assert "JET-08 and JET-12 catch them instead." in README
    assert f"**JET-12 produces {false_flags} of the {m['false_positives']} false positives.**" in README
    assert m["false_positives"] - false_flags == 1
    assert f"exactly **one** false positive across {m['population']:,} entries" in README
    circular = len(AnomalyType.ALL) - len(evaluate.NOT_DEFINITIONAL)
    assert f"For {WORDS[circular]} of the {WORDS[len(AnomalyType.ALL)]} anomaly archetypes" in README
    assert f"{WORDS[circular]} of the {WORDS[len(AnomalyType.ALL)]} archetypes are injected by the definition" in README
    assert f"over {len(FEATURE_COLUMNS)} engineered per-entry features" in README
    _, report = score_ledger(ledger)
    names = ", ".join(f"`{column}`" for column in report.dropped_constant)
    assert f"{WORDS[len(report.dropped_constant)].capitalize()} features ({names}) are constant" in README
    budget = inspect.signature(combine).parameters["model_top_pct"].default
    assert f"a budget (the top {budget:.0%} by rank, ties included)" in README


def _own_ledger_section():
    text = README_PATH.read_text(encoding="utf-8")
    return text.split("## Use your own ledger", 1)[1].split("\n## ", 1)[0]


def test_the_columns_table_is_the_column_contract():
    rows = re.findall(r"^\| `(\w+)` \| (.+?) \|", _own_ledger_section(), flags=re.M)
    assert [column for column, _ in rows] == list(REQUIRED_COLUMNS)
    assert WORDS[len(REQUIRED_COLUMNS)] + " columns" in _own_ledger_section()
    holds = dict(rows)
    assert re.findall(r"`(\w+)`", holds["account_type"]) == list(ACCOUNT_TYPES)
    assert re.findall(r"`(\w+)`", holds["source"]) == list(SOURCES)


def test_the_own_ledger_example_is_a_balanced_entry_the_loader_accepts():
    example = re.search(r"```csv\n(.*?)\n```", _own_ledger_section(), re.S).group(1)
    assert example.splitlines()[0].split(",") == list(REQUIRED_COLUMNS)
    lines = ingest.load_csv(io.StringIO(example))
    entry = ingest.entry_level(lines)
    assert len(lines) == 2 and entry["imbalance"].tolist() == [0.0]
    assert set(lines["account_type"]) <= set(ACCOUNT_TYPES) and set(lines["source"]) <= set(SOURCES)


def test_the_columns_that_may_be_blank_are_the_ones_the_table_says():
    """The table marks what a blank is allowed in; the loader refuses one anywhere else."""
    section = _own_ledger_section()
    example = re.search(r"```csv\n(.*?)\n```", section, re.S).group(1)
    raw = pd.read_csv(io.StringIO(example), dtype=str)
    said = {c for c, holds in re.findall(r"^\| `(\w+)` \| (.+?) \|", section, flags=re.M) if "blank" in holds}
    allowed = set()
    for column in REQUIRED_COLUMNS:
        try:
            ingest.prepare(raw.assign(**{column: pd.NA}))
        except ingest.SchemaError as exc:
            assert f"{column} is blank" in str(exc)
        else:
            allowed.add(column)
    assert said == allowed


def test_a_source_or_account_type_spelled_another_way_leaves_out_the_tests_the_readme_says(ledger, measured):
    """The README says these two columns are matched exactly, and that every output says so."""
    fired = set(measured["flags"]["test_id"])
    assert {"JET-05", "JET-12"} <= fired
    manual = ingest.prepare(ledger[list(REQUIRED_COLUMNS)].assign(source=ledger["source"].str.lower()))
    assert set(jets.run_all(manual)["test_id"]) == fired - {"JET-05", "JET-12"}
    assert [gap.test_id for gap in jets.gaps(manual)] == ["JET-05", "JET-12"]
    income = ingest.prepare(ledger[list(REQUIRED_COLUMNS)].assign(
        account_type=ledger["account_type"].replace("Revenue", "Income")))
    assert set(jets.run_all(income)["test_id"]) == fired - {"JET-05"}
    assert [gap.test_id for gap in jets.gaps(income)] == ["JET-05"]


def test_the_marks_the_readme_describes_leave_out_the_tests_it_says(ledger):
    section = " ".join(_own_ledger_section().split())
    raw = ledger[list(REQUIRED_COLUMNS)]

    def left_out(**marks):
        return [gap.test_id for gap in jets.gaps(ingest.prepare(raw.assign(**marks)))]

    assert "`entered_at_basis` is `time` (as recorded), `date`" in section and left_out(entered_at_basis="time") == []
    assert "not: JET-03 leaves the entry out)" in section and left_out(entered_at_basis="date") == ["JET-03"]
    assert "(neither is: JET-02, JET-03 and JET-04 do)" in section
    assert left_out(entered_at_basis="none") == ["JET-02", "JET-03", "JET-04"]
    assert "`created_by_known` is `true` or `false` (JET-12 leaves a manual entry out)" in section
    assert left_out(created_by_known="true") == [] and left_out(created_by_known="false") == ["JET-12"]


def test_the_readmes_controls_example_is_a_file_the_loader_accepts():
    from ledgerlens.controls import Controls, parse_controls

    text = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    section = text.split("## Set a company's controls", 1)[1].split("\n## ", 1)[0]
    example = re.search(r"```json\n(.*?)\n```", section, re.S).group(1)
    assert parse_controls(example) == Controls(("qbo-user-1",), 10_000)


def test_the_sampling_section_quotes_what_sample_selects_on_the_default_ledger(ledger):
    from ledgerlens.sampling import Materiality, mus_select, population, stratified_select

    m = Materiality("50000")
    mus = mus_select(ledger, m, seed=7, fiscal_year=2025).parameters
    assert "ledgerlens sample data/ledger.csv --fiscal-year 2025 --method mus --materiality 50000 --seed 7" in README
    assert (f"{mus['reliability_factor']:.4f} at the default 95%" in README
            and f"that is {mus['size']} units at an interval of ${mus['interval']:,.2f}, landing on "
                f"{mus['entries_selected']} entries, {mus['certain']} of them at or above the interval" in README)
    entries, _ = population(ledger, 2025)
    small = entries[entries["cents"] < m.trivial_cents]
    assert (f"the default ledger's {len(small):,} entries of fiscal year 2025 under "
            f"${float(m.clearly_trivial):,.0f} come to ${small['cents'].sum() / 1e8:.2f} million" in README)
    strat = stratified_select(ledger, m, size=40, seed=7, fiscal_year=2025).parameters
    bands = ", ".join(f"{b['entries']:,}" for b in strat["bands"][:-1])
    assert (f"its {strat['examined_in_full']} entries of ${float(m.performance):,.0f} or more are "
            f"examined in full and 40 are drawn, from bands of {bands} and "
            f"{strat['bands'][-1]['entries']:,} entries" in README)


def test_the_sampling_section_quotes_the_flagged_entries_by_band_on_the_default_ledger(ledger):
    from ledgerlens import jets
    from ledgerlens.materiality import Materiality, bands, count_by_band

    flags = jets.run_all(ledger)
    scored = jets.score_entries(ledger, flags)
    flagged = scored[scored["risk_score"] > 0]
    counts = count_by_band(bands(flagged, Materiality("50000"), 2025))
    in_year = len(flagged) - counts["other year"]
    assert counts["above performance"] == 0 and counts["no amount"] == 0 and counts["negative"] == 0
    assert (f"Of the {len(flagged)} entries the rule tier flags on the default ledger, {in_year} are of "
            f"fiscal year 2025; against $50,000, {counts['material']} of those are material, none sits "
            f"between performance materiality and overall, {counts['below performance']} are below "
            f"performance materiality and {counts['clearly trivial']} are clearly trivial.") in README


def test_the_import_example_prints_what_the_section_says(tmp_path, monkeypatch, capsys):
    """The export, the mapping file and the command, run as the README prints them."""
    text = README_PATH.read_text(encoding="utf-8")
    section = text.split("## Import an accounting system's export", 1)[1].split("\n## ", 1)[0]
    blocks = dict(zip(("csv", "json", "bash", ""), re.findall(r"```\w*\n(.*?)\n```", section, re.S)))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "journal.csv").write_text(blocks["csv"] + "\n", encoding="utf-8")
    (tmp_path / "journal.map.json").write_text(blocks["json"], encoding="utf-8")
    assert main(shlex.split(blocks["bash"])[1:]) == 0
    assert capsys.readouterr().out.startswith(blocks[""] + "\n")
    lines = ingest.load_csv(tmp_path / "data" / "company.csv")
    assert lines["source"].tolist() == ["AP", "AP", "Manual", "Manual"]
    assert [gap.test_id for gap in jets.gaps(lines)] == ["JET-02", "JET-03", "JET-04", "JET-12"]


def test_the_mapping_files_keys_are_the_ones_the_table_lists():
    section = README_PATH.read_text(encoding="utf-8").split("| Key | What it states |", 1)[1].split("\n\n", 1)[0]
    keys = [key for first in re.findall(r"^\| (`.+?`) \|", section, flags=re.M) for key in re.findall(r"`(\w+)`", first)]
    assert sorted(keys) == sorted(importer.KEYS)
    row = next(line for line in section.splitlines() if line.startswith("| `filled_down`"))
    assert re.findall(r"`(\w+)`", row)[1:] == list(importer.FILLABLE)
