"""A test that could not judge an entry says so.

Without an entry time the after-hours test raised nothing and looked clean, and without a user
the approver test flagged every manual entry. Each surface now says which tests did not run, or
ran on some entries only, and a ledger with everything recorded reads as it did.
"""

from __future__ import annotations

import json
import re

import openpyxl
import pandas as pd
import pytest

from ledgerlens import cli, features, jets, summary
from ledgerlens.cli import main
from ledgerlens.ingest import SchemaError, entry_level, ledger_digest, load_csv, prepare
from ledgerlens.ledger_context import LedgerContext
from ledgerlens.model import score_ledger
from ledgerlens.narrate import Narrator, build_prompt, entry_context
from ledgerlens.schema import REQUIRED_COLUMNS

KEYING = ["JET-02", "JET-03", "JET-04"]


def _by_id(df, only=None):
    return {c.test_id: c for c in jets.coverage(df, only)}


def _fired(df):
    return jets.run_all(df).groupby("test_id")["entry_id"].nunique().to_dict()


@pytest.fixture(scope="module")
def raw(ledger):
    return ledger[list(REQUIRED_COLUMNS)].copy()


# --- a ledger with everything recorded ---------------------------------------

def test_a_fully_recorded_ledger_has_no_gap(ledger):
    found = jets.coverage(ledger)
    assert [c.test_id for c in found] == list(jets.REGISTRY)
    assert {c.state for c in found} == {jets.RAN} and not any(c.left_out for c in found)
    assert jets.gaps(ledger) == []


def test_marks_that_say_everything_is_known_change_nothing(ledger, raw):
    marked = prepare(raw.assign(entered_at_basis="time", created_by_known=True))
    pd.testing.assert_frame_equal(jets.run_all(marked), jets.run_all(ledger))
    pd.testing.assert_frame_equal(features.build_features(marked), features.build_features(ledger))
    assert ledger_digest(marked) == ledger_digest(ledger)


# --- each value, missing everywhere --------------------------------------------

@pytest.mark.parametrize("marks, not_run", [
    ({"entered_at_basis": "date"}, ["JET-03"]),
    ({"entered_at_basis": "none"}, KEYING),
    ({"entered_at_estimated": True}, KEYING),  # a pull from before the basis was written
    ({"entered_at_estimated": True, "entered_at_basis": "date"}, ["JET-03"]),  # the basis says more
    ({"created_by_known": False}, ["JET-12"]),
    ({"created_by": "qbo-unknown"}, ["JET-12"]),  # the same pull's word for no user
    ({"source": "Unknown"}, ["JET-05", "JET-12"]),
    ({"account_type": "Unknown"}, ["JET-05"]),
])
def test_a_value_nobody_recorded_leaves_its_tests_not_run(raw, ledger, marks, not_run):
    df = prepare(raw.assign(**marks))
    found = _by_id(df)
    assert [t for t, c in found.items() if c.state == jets.NOT_RUN] == not_run
    assert [t for t, c in found.items() if c.state == jets.RAN] == [
        t for t in jets.REGISTRY if t not in not_run]
    fired, before = _fired(df), _fired(ledger)
    assert not set(fired) & set(not_run)
    assert fired == {t: n for t, n in before.items() if t not in not_run}


@pytest.mark.parametrize("column, value, spelled, not_run", [
    ("source", "Manual", "manual", ["JET-05", "JET-12"]),
    ("account_type", "Revenue", "Income", ["JET-05"]),
])
def test_a_spelling_no_test_reads_is_a_gap_not_a_clean_result(raw, column, value, spelled, not_run):
    df = prepare(raw.assign(**{column: raw[column].replace(value, spelled)}))
    found = _by_id(df)
    assert [t for t, c in found.items() if c.state == jets.NOT_RUN] == not_run
    reasons = " ".join(found[not_run[0]].reasons)
    assert "not one of" in reasons and spelled not in reasons  # said without the ledger's own text


# --- missing on some entries -----------------------------------------------------

def test_a_gap_on_some_entries_is_counted_and_only_they_are_left_out(raw, ledger):
    flags = jets.run_all(ledger)
    late = flags.loc[flags["test_id"] == "JET-03", "entry_id"]
    gone = set(late.iloc[:2])
    basis = raw["entry_id"].isin(gone).map({True: "none", False: "time"})
    df = prepare(raw.assign(entered_at_basis=basis))
    found, total = _by_id(df)["JET-03"], raw["entry_id"].nunique()
    assert (found.state, found.scope, found.left_out) == (jets.RAN_ON_SOME, total, 2)
    assert found.sentence() == (f"JET-03 After-hours posting: ran on {total - 2:,} of the {total:,} "
                                "entries it looks at; 2 entries have no time of day")
    after = jets.run_all(df)
    assert set(after.loc[after["test_id"] == "JET-03", "entry_id"]) == set(late) - gone
    unjudged = jets.unjudged(df)
    assert set(unjudged) == set(KEYING) and all(set(ids) == gone for ids in unjudged.values())


def test_the_approver_test_is_judged_on_manual_entries_alone(raw):
    """An AP entry with no user is no gap: it is not manual, whoever keyed it."""
    manual = raw["source"] == "Manual"
    n = raw.loc[manual, "entry_id"].nunique()
    found = _by_id(prepare(raw.assign(created_by_known=manual)))["JET-12"]
    assert (found.state, found.scope, found.left_out) == (jets.RAN, n, 0)
    found = _by_id(prepare(raw.assign(created_by_known=~manual)))["JET-12"]
    assert (found.state, found.scope, found.left_out) == (jets.NOT_RUN, n, n)
    assert found.sentence() == ("JET-12 Manual entry outside approver list: not run; "
                                f"{n:,} entries have no user")


def test_a_revenue_line_that_is_known_decides_the_entry(raw):
    """One unknown account beside a known revenue credit does not hide the entry's flag."""
    flags = jets.run_all(prepare(raw))
    entry = flags.loc[flags["test_id"] == "JET-05", "entry_id"].iloc[0]
    lines = raw[raw["entry_id"] == entry]
    extra = lines[lines["credit"] > 0].assign(line_no=99, account_type="Unknown")
    df = prepare(pd.concat([raw, extra], ignore_index=True))
    assert entry not in set(jets.unjudged(df).get("JET-05", []))
    after = jets.run_all(df)
    assert entry in set(after.loc[after["test_id"] == "JET-05", "entry_id"])


def test_one_entry_reads_as_one_entry(raw):
    one = raw[raw["entry_id"] == raw["entry_id"].iloc[0]]
    found = _by_id(prepare(one.assign(entered_at_basis="none")))["JET-02"]
    assert found.sentence() == "JET-02 Weekend posting: not run; 1 entry has no entry date"


def test_coverage_takes_the_tests_asked_for(raw):
    df = prepare(raw.assign(entered_at_basis="none"))
    assert list(_by_id(df, ["JET-03", "JET-01"])) == ["JET-03", "JET-01"]
    assert [c.test_id for c in jets.gaps(df, ["JET-01", "JET-03"])] == ["JET-03"]


# --- the marks are read strictly ---------------------------------------------------

@pytest.mark.parametrize("column, value", [
    ("entered_at_basis", "guess"), ("entered_at_basis", ""), ("entered_at_basis", "Time"),
    ("created_by_known", "maybe"), ("created_by_known", ""), ("entered_at_estimated", "perhaps"),
])
def test_a_mark_that_cannot_be_read_is_refused(raw, column, value):
    marks = pd.Series([value] + ["time" if column == "entered_at_basis" else "true"] * (len(raw) - 1))
    with pytest.raises(SchemaError, match=column):
        prepare(raw.assign(**{column: marks.to_numpy()}))


def test_the_marks_survive_a_csv(raw, tmp_path):
    path = tmp_path / "ledger.csv"
    known = raw["source"] != "Manual"
    raw.assign(entered_at_basis="date", created_by_known=known).to_csv(path, index=False)
    back = load_csv(path)
    assert back["created_by_known"].dtype == bool and back["created_by_known"].tolist() == known.tolist()
    assert {t for t, c in _by_id(back).items() if c.left_out} == {"JET-03", "JET-12"}


# --- the model tier ------------------------------------------------------------------

def test_the_model_ranks_no_entry_on_a_value_nobody_recorded(raw, ledger):
    whole = features.build_features(ledger)
    some = entry_level(ledger)["entry_id"].iloc[::3]
    out = raw["entry_id"].isin(some)
    df = prepare(raw.assign(entered_at_basis=out.map({True: "none", False: "time"}),
                            created_by_known=~out))
    held = features.build_features(df)
    touched = ["hour_sin", "hour_cos", "dow_sin", "dow_cos", "posting_lag_days", "user_freq"]
    for column in touched:
        known = held.loc[~held.index.isin(some), column]
        assert held.loc[held.index.isin(some), column].eq(known.median()).all(), column
    rest = [c for c in features.FEATURE_COLUMNS if c not in touched]
    pd.testing.assert_frame_equal(held[rest], whole[rest])
    pd.testing.assert_frame_equal(held.loc[~held.index.isin(some)], whole.loc[~whole.index.isin(some)])
    _, report = score_ledger(df)
    assert report.unrecorded == dict.fromkeys(touched, len(some))
    assert f"not recorded       hour_sin ({len(some):,} entries)" in report.describe()


def test_a_ledger_with_no_time_and_no_user_is_still_ranked(raw):
    df = prepare(raw.assign(entered_at_basis="none", created_by_known=False, source="Unknown"))
    scores, report = score_ledger(df)
    assert scores.nunique() > 10
    assert {"hour_sin", "dow_cos", "user_freq", "source_freq"} <= set(report.dropped_constant)


def test_a_fully_recorded_ledger_reports_no_unrecorded_feature(ledger):
    _, report = score_ledger(ledger)
    assert report.unrecorded == {} and "not recorded" not in report.describe()


def test_a_source_of_the_companys_own_still_counts_for_the_model(raw, ledger):
    """Only the word for "not known" is held: a source the tests do not read is still recorded."""
    df = prepare(raw.assign(source=raw["source"].replace("AP", "Purchases")))
    pd.testing.assert_series_equal(features.build_features(df)["source_freq"],
                                   features.build_features(ledger)["source_freq"])


def _revenue_entry(*credits):
    """One entry crediting an account per (posting date, account type, source) given."""
    base = {"entry_id": "JE-1", "entered_at": "2025-03-11 10:00:00", "fiscal_year": 2025, "period": 3,
            "account_code": "4000", "account_name": "Sales", "description": "x", "created_by": "mchen"}
    rows = [{**base, "line_no": n, "posting_date": day, "account_type": kind, "source": source,
             "debit": 0.0, "credit": 10.0} for n, (day, kind, source) in enumerate(credits, 1)]
    return prepare(pd.DataFrame([*rows, {**rows[0], "line_no": 9, "account_type": "Asset",
                                         "debit": 10.0 * len(rows), "credit": 0.0}]))


def test_a_posting_date_that_settles_jet_05_leaves_nothing_out():
    """The 10th is not near a close, so no source and no account type could raise the flag."""
    early, late = _revenue_entry(("2025-03-10", "Revenue", "GJ")), _revenue_entry(("2025-03-31", "Revenue", "GJ"))
    assert jets.coverage(early, only=["JET-05"])[0].state == jets.RAN
    assert jets.coverage(late, only=["JET-05"])[0].state == jets.NOT_RUN


def test_a_revenue_line_far_from_the_close_does_not_answer_for_one_near_it():
    """JET-05 reads each line's own posting date, so each line is judged by its own."""
    split = _revenue_entry(("2025-03-10", "Revenue", "Manual"), ("2025-03-31", "Income", "Manual"))
    assert jets.run_all(split, only=["JET-05"]).empty
    assert jets.coverage(split, only=["JET-05"])[0].state == jets.NOT_RUN
    known = _revenue_entry(("2025-03-10", "Revenue", "Manual"), ("2025-03-31", "Revenue", "Manual"))
    assert len(jets.run_all(known, only=["JET-05"])) == 1 and jets.gaps(known, ["JET-05"]) == []


# --- what each surface says ------------------------------------------------------------

@pytest.fixture(scope="module")
def partial(small_ledger):
    """No entry time or user on any entry, and no source on one that credits revenue near a close,
    beside the one manual entry there that JET-05 can judge."""
    raw = small_ledger[0][list(REQUIRED_COLUMNS)]
    close = raw["posting_date"].ge("2024-03-29") & raw["account_type"].eq("Revenue") & raw["credit"].gt(0)
    entry = raw.loc[close & raw["source"].ne("Manual"), "entry_id"].iloc[0]
    df = prepare(raw.assign(entered_at_basis="none", created_by_known=False,
                            source=raw["source"].mask(raw["entry_id"].eq(entry), "Unknown")))
    found = jets.coverage(df, ["JET-05"])[0]
    assert (found.state, found.scope, found.left_out) == (jets.RAN_ON_SOME, 2, 1)
    return df


@pytest.fixture(scope="module")
def partial_csv(partial, tmp_path_factory):
    path = tmp_path_factory.mktemp("partial") / "ledger.csv"
    partial[[*REQUIRED_COLUMNS, "entered_at_basis", "created_by_known"]].to_csv(path, index=False)
    return path


def _sentences(df):
    found = [c.sentence() for c in jets.gaps(df)]
    assert len(found) == 5  # JET-02 to JET-05 and JET-12
    return found


def _flat(text):
    return " ".join(text.split())


def test_the_context_tells_not_run_from_did_not_fire(partial):
    context = LedgerContext(partial).load()
    answer = context.summary()
    assert json.loads(json.dumps(answer)) == answer
    assert [answer["flags_by_test"][t] for t in (*KEYING, "JET-12")] == [None] * 4
    assert isinstance(answer["flags_by_test"]["JET-05"], int)  # ran on some entries
    assert answer["coverage_gaps"] == [c.as_dict() for c in jets.gaps(partial)]
    assert answer["coverage_note"] == jets.GAPS_NOTE
    manual = partial.loc[partial["source"] == "Manual", "entry_id"].iloc[0]
    assert set(context.explain_entry(manual)["tests_not_judged"]) >= {*KEYING, "JET-12"}


def test_the_context_has_no_gap_to_tell_of_on_a_recorded_ledger(small_ledger):
    context = LedgerContext(small_ledger[0]).load()
    answer = context.summary()
    assert answer["coverage_gaps"] == [] and answer["coverage_note"] is None
    assert None not in answer["flags_by_test"].values()
    entry = small_ledger[0]["entry_id"].iloc[0]
    assert context.explain_entry(entry)["tests_not_judged"] == []


@pytest.mark.parametrize("fmt", ["text", "markdown"])
def test_the_summary_page_says_what_did_not_run(partial, small_ledger, fmt):
    page = summary.render(summary.collect(LedgerContext(partial).load()), fmt)
    for sentence in (jets.GAPS_NOTE, *_sentences(partial)):
        assert sentence in _flat(page), sentence
    for test_id in (*KEYING, "JET-12"):
        assert re.search(rf"{test_id}\W.*not run\b", page), test_id
    whole = summary.render(summary.collect(LedgerContext(small_ledger[0]).load()), fmt)
    assert "not run" not in whole and jets.GAPS_NOTE not in _flat(whole)


def test_the_commands_say_what_did_not_run(partial, partial_csv, tmp_path, capsys):
    n = partial["entry_id"].nunique()
    assert main(["test", str(partial_csv)]) == 0
    out = capsys.readouterr().out
    assert f"Ran 8 test(s) over {n:,} entries; 4 did not run" in out
    for sentence in (jets.GAPS_NOTE, *_sentences(partial)):
        assert sentence in _flat(out)
    assert main(["test", str(partial_csv), "--only", "JET-01"]) == 0
    out = capsys.readouterr().out
    assert f"Ran 1 test(s) over {n:,} entries\n" in out and jets.GAPS_NOTE not in _flat(out)
    assert main(["score", str(partial_csv)]) == 0
    assert _sentences(partial)[0] in _flat(capsys.readouterr().out)
    assert main(["summary", str(partial_csv), "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["flags_by_test"]["JET-03"] is None


def test_the_commands_say_nothing_new_on_a_recorded_ledger(small_ledger, tmp_path, capsys):
    path = tmp_path / "ledger.csv"
    small_ledger[0][list(REQUIRED_COLUMNS)].to_csv(path, index=False)
    n = small_ledger[0]["entry_id"].nunique()
    assert main(["test", str(path)]) == 0
    out = capsys.readouterr().out
    assert f"Ran 12 test(s) over {n:,} entries\n" in out and "not run" not in out
    assert main(["score", str(path)]) == 0
    assert "not run" not in capsys.readouterr().out


def _summary_sheet(path):
    sheet = openpyxl.load_workbook(path)["Summary"]
    return {row[0].value: row[1].value for row in sheet.iter_rows(min_row=3, max_col=2)}


def test_the_workpaper_says_what_did_not_run(partial, partial_csv, tmp_path, small_ledger):
    out = tmp_path / "wp.xlsx"
    assert main(["report", str(partial_csv), "--out", str(out)]) == 0
    cells = _summary_sheet(out)
    for gap in jets.gaps(partial):
        assert cells[f"{gap.test_id} {jets.REGISTRY[gap.test_id][0]}"] == gap.outcome()
    assert cells["Tests with a gap"] == jets.GAPS_NOTE
    whole = tmp_path / "whole.csv"
    small_ledger[0][list(REQUIRED_COLUMNS)].to_csv(whole, index=False)
    assert main(["report", str(whole), "--out", str(out)]) == 0
    assert "Tests with a gap" not in _summary_sheet(out)


def _prompt(df, entry_id):
    flags = jets.run_all(df)
    return build_prompt(*entry_context(jets.score_entries(df, flags), flags, df, entry_id))


def test_a_note_is_not_asked_for_with_a_stand_in_given_as_fact(small_ledger):
    raw = small_ledger[0][list(REQUIRED_COLUMNS)]
    manual = raw.loc[raw["source"] == "Manual", "entry_id"].iloc[0]
    day = raw.loc[raw["entry_id"] == manual, "entered_at"].iloc[0]
    none = _prompt(prepare(raw.assign(entered_at_basis="none", created_by_known=False)), manual)
    assert "Keyed:  (date and time not recorded) by (user not recorded) (source: Manual)\n" in none
    assert "could not judge this entry, because the ledger does not record what they turn on: " \
           "JET-02, JET-03, JET-04, JET-12\n" in none
    dated = _prompt(prepare(raw.assign(entered_at_basis="date")), manual)
    assert f"Keyed:  {day:%Y-%m-%d} (time of day not recorded) by " in dated and f"{day:%H:%M}" not in dated
    whole = _prompt(prepare(raw), manual)
    assert f"Keyed:  {day:%Y-%m-%d %H:%M} by " in whole and "not record" not in whole


def test_narrate_says_what_did_not_run_before_it_asks_for_a_note(
        partial, partial_csv, tmp_path, capsys, monkeypatch, llm):
    client = llm.client()
    monkeypatch.setattr(cli, "Narrator", lambda **kw: Narrator(client=client, **kw))
    assert main(["narrate", str(partial_csv), "--db", str(tmp_path / "r.sqlite"), "--no-model", "--top", "1"]) == 0
    out = _flat(capsys.readouterr().out)
    assert all(sentence in out for sentence in (jets.GAPS_NOTE, *_sentences(partial)))


def test_the_exceptions_sheet_shows_no_stand_in_time(partial, partial_csv, tmp_path, capsys):
    out = tmp_path / "wp.xlsx"
    assert main(["report", str(partial_csv), "--out", str(out)]) == 0
    assert _sentences(partial)[0] in _flat(capsys.readouterr().out)
    sheet = pd.read_excel(out, sheet_name="Exceptions")
    assert len(sheet) and set(sheet["entered_at"]) == {"(date and time not recorded)"}
