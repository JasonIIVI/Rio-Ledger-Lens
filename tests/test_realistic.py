"""The realistic ledger: the ordinary ledger for a seed, plus multi-line activity from its own streams.

The recipes are developed and tested on DEV_SEEDS. REALISTIC_SEED is generated with once, after
the code is frozen; until then a guard in conftest.py fails any test that generates with it.
The calendar is worked out here from first principles, not through the generator's helpers, so
an expectation cannot share a mistake with them.
"""

import calendar
import re
import warnings
from datetime import date, timedelta

import pandas as pd
import pytest
from test_generate import DEV_SEEDS

from ledgerlens import ingest, realistic
from ledgerlens.coa import RARELY_USED
from ledgerlens.generate import (
    DEFAULT_SEED,
    HELD_OUT_SEED,
    MANUAL_JE_APPROVERS,
    USERS,
    generate_ledger,
)
from ledgerlens.realistic import (
    REALISTIC_MIX,
    ActivitySkipped,
    RealisticActivity,
    generate_realistic_ledger,
)
from ledgerlens.schema import AnomalyType, is_us_holiday

ORDINARY, PAYROLL, ALLOCATION = (RealisticActivity.ORDINARY, RealisticActivity.PAYROLL,
                                 RealisticActivity.ALLOCATION)


@pytest.fixture(scope="module")
def realistic_by_seed():
    """For each development seed: the default-range realistic ledger (generating is the slow part)."""
    return {seed: generate_realistic_ledger(seed=seed) for seed in DEV_SEEDS}


def _added(activity):
    """The ids of the entries the realistic activity added."""
    return set(activity.loc[activity["activity"] != ORDINARY, "entry_id"])


def _of_kind(lines, activity, kind):
    return lines[lines["entry_id"].isin(activity.loc[activity["activity"] == kind, "entry_id"])]


def _business(d):
    return d.weekday() < 5 and not is_us_holiday(d)


def _on_or_before(d):
    """The business day on or before ``d``."""
    while not _business(d):
        d -= timedelta(days=1)
    return d


def _months(start, end):
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def test_the_measurement_seed_is_none_of_the_others():
    assert realistic.REALISTIC_SEED not in (*DEV_SEEDS, DEFAULT_SEED, HELD_OUT_SEED)


def test_the_activity_types_and_the_mix():
    assert RealisticActivity.ALL == (
        "ordinary", "payroll", "allocation", "sales_invoice", "vendor_bill", "partial_payment",
        "accrual", "accrual_reversal", "correction", "suspense", "intercompany")
    assert {PAYROLL, ALLOCATION} <= set(REALISTIC_MIX) and ORDINARY not in REALISTIC_MIX
    assert list(REALISTIC_MIX) == [k for k in RealisticActivity.ALL if k in REALISTIC_MIX]
    assert REALISTIC_MIX[PAYROLL] == 48 and REALISTIC_MIX[ALLOCATION] == 72


def test_stripping_the_realistic_entries_gives_back_the_ordinary_ledger(realistic_by_seed):
    for seed, (lines, labels, activity) in realistic_by_seed.items():
        ordinary_lines, ordinary_labels = generate_ledger(seed=seed)
        keep = activity.loc[activity["activity"] == ORDINARY, "entry_id"]
        got = lines[lines["entry_id"].isin(keep)].reset_index(drop=True)
        assert len(got) < len(lines)  # something was stripped
        pd.testing.assert_frame_equal(got, ordinary_lines)
        assert (ingest.ledger_digest(ingest.prepare(got.copy()))
                == ingest.ledger_digest(ingest.prepare(ordinary_lines.copy()))), seed
        pd.testing.assert_frame_equal(
            labels[labels["entry_id"].isin(keep)].reset_index(drop=True), ordinary_labels)


def test_the_activity_file_names_every_entry_once(realistic_by_seed):
    for seed, (lines, labels, activity) in realistic_by_seed.items():
        assert list(activity.columns) == ["entry_id", "activity"]
        assert activity["entry_id"].is_unique
        assert set(activity["entry_id"]) == set(lines["entry_id"])
        assert list(activity["entry_id"]) == list(labels["entry_id"]), seed  # in the labels' order
        assert set(activity["activity"]) <= set(RealisticActivity.ALL)
        assert {ORDINARY, PAYROLL, ALLOCATION} <= set(activity["activity"])


def test_realistic_entries_are_numbered_after_every_ordinary_entry(realistic_by_seed):
    for seed, (lines, _, activity) in realistic_by_seed.items():
        added = activity["entry_id"].isin(_added(activity))
        number = activity["entry_id"].str[-6:].astype(int)
        assert number[added].min() > number[~added].max(), seed
        # each its own number, in a run straight on from the ordinary entries'
        assert sorted(number[added]) == list(range(number[~added].max() + 1, len(activity) + 1))
        year = lines.drop_duplicates("entry_id").set_index("entry_id")["posting_date"].dt.year
        for entry_id in activity.loc[added, "entry_id"]:
            assert entry_id.startswith(f"JE-{year[entry_id]}-"), entry_id


def test_realistic_entries_are_labelled_normal_and_balance(realistic_by_seed):
    for seed, (lines, labels, activity) in realistic_by_seed.items():
        ids = _added(activity)
        added = labels[labels["entry_id"].isin(ids)]
        assert len(added) == len(ids)
        assert not added["is_anomaly"].any() and (added["anomaly_type"] == "").all()
        rows = lines[lines["entry_id"].isin(ids)]
        dr, cr = (rows["debit"] * 100).round(), (rows["credit"] * 100).round()
        assert ((rows["debit"] * 100 - dr).abs() < 1e-6).all()  # whole cents
        assert ((rows["credit"] * 100 - cr).abs() < 1e-6).all()
        assert ((dr > 0) != (cr > 0)).all()  # each line one side only
        totals = pd.DataFrame({"dr": dr, "cr": cr, "entry_id": rows["entry_id"]}).groupby("entry_id").sum()
        assert (totals["dr"] == totals["cr"]).all(), seed


def test_payroll_and_allocations_have_their_line_counts(realistic_by_seed):
    for seed, (lines, _, activity) in realistic_by_seed.items():
        for _, run in _of_kind(lines, activity, PAYROLL).groupby("entry_id"):
            run = run.sort_values("line_no")
            assert 8 <= len(run) <= 20
            assert list(run["line_no"]) == list(range(1, len(run) + 1))
            debits, credits = run[run["debit"] > 0], run[run["credit"] > 0]
            assert debits["line_no"].max() < credits["line_no"].min()  # debits first
            assert set(debits["account_code"]) == {"6000", "6010"}  # wages, employer taxes
            assert set(credits["account_code"]) == {"2200", "2210", "2220", "1010"}
            assert run["account_code"].iloc[-1] == "1010"  # net pay from the payroll account, last

        moved = 0  # allocations whose last line took rounding cents
        for _, entry in _of_kind(lines, activity, ALLOCATION).groupby("entry_id"):
            entry = entry.sort_values("line_no")
            assert 3 <= len(entry) <= 8
            pool, shares = entry.iloc[0], entry.iloc[1:]
            assert pool["credit"] > 0 and (shares["debit"] > 0).all()  # one credit, the rest debits
            codes = list(entry["account_code"])
            assert len(set(codes)) == len(codes)  # across as many accounts as lines
            total = round(pool["credit"] * 100)
            tenths = []  # each department's share as its line states it, in tenths of a percent
            for text in shares["description"]:
                whole, tenth = re.search(r" (\d+)\.(\d)%$", text).groups()
                tenths.append(int(whole) * 10 + int(tenth))
            assert sum(tenths) == 1000
            cents = [round(v * 100) for v in shares["debit"]]
            for c, t in zip(cents[:-1], tenths[:-1]):
                assert abs(c * 1000 - total * t) <= 500  # each share to the nearest cent
            assert cents[-1] == total - sum(cents[:-1])  # and the last line what is left
            moved += abs(cents[-1] * 1000 - total * tenths[-1]) > 500
        assert moved, seed


def test_payroll_runs_twice_a_month_and_allocations_close_each_month(realistic_by_seed):
    paydays, closes = [], []
    for y, m in _months(date(2024, 1, 1), date(2025, 12, 31)):
        last = calendar.monthrange(y, m)[1]
        paydays += [_on_or_before(date(y, m, 15)), _on_or_before(date(y, m, last))]
        closes += [_on_or_before(date(y, m, last))] * 3  # rent, software, insurance
    for seed, (lines, _, activity) in realistic_by_seed.items():
        posted = lines.drop_duplicates("entry_id").set_index("entry_id")["posting_date"].dt.date
        kind = activity.set_index("entry_id")["activity"]
        assert sorted(posted[kind[kind == PAYROLL].index]) == paydays, seed
        assert sorted(posted[kind[kind == ALLOCATION].index]) == closes, seed
        assert len(paydays) == REALISTIC_MIX[PAYROLL] and len(closes) == REALISTIC_MIX[ALLOCATION]


def test_realistic_entries_are_keyed_as_the_ordinary_ledger_keys(realistic_by_seed):
    for seed, (lines, _, activity) in realistic_by_seed.items():
        rows = lines[lines["entry_id"].isin(_added(activity))]
        per_entry = rows.groupby("entry_id")[["posting_date", "entered_at", "source", "created_by"]]
        assert (per_entry.nunique() == 1).all().all(), seed  # one date, time, source, keyer an entry
        entries = rows.drop_duplicates("entry_id").set_index("entry_id")
        kind = activity.set_index("entry_id")["activity"].reindex(entries.index)
        assert (entries.loc[kind == PAYROLL, "source"] == "Payroll").all()
        assert (entries.loc[kind == ALLOCATION, "source"] == "Manual").all()
        assert entries["created_by"].isin(USERS).all()
        # manual entries come from an approver almost always, as the ordinary ones do
        assert entries.loc[kind == ALLOCATION, "created_by"].isin(MANUAL_JE_APPROVERS).mean() > 0.8
        stamp = entries["entered_at"]
        assert stamp.dt.hour.between(8, 17).all(), seed
        assert (stamp.dt.normalize() >= entries["posting_date"]).all()
        assert all(_business(d) for d in stamp.dt.date)
        assert all(_business(d) for d in entries["posting_date"].dt.date)


def test_realistic_activity_avoids_the_archetypes_fingerprints(realistic_by_seed):
    for seed, (lines, labels, activity) in realistic_by_seed.items():
        kinds = lines["entry_id"].map(labels.set_index("entry_id")["anomaly_type"])
        injected = lines[kinds.isin(AnomalyType.ALL)]
        said = injected.groupby(kinds[kinds.isin(AnomalyType.ALL)])["description"].unique()
        fixed = {texts[0] for texts in said if len(texts) == 1}
        # every archetype but the duplicate, whose re-post copies an ordinary description
        assert len(fixed) == len(AnomalyType.ALL) - 1 and "Adjustment per management" in fixed
        rows = lines[lines["entry_id"].isin(_added(activity))]
        assert not rows["description"].isin(fixed).any(), seed
        assert not rows["account_code"].isin(RARELY_USED).any(), seed


def test_the_realistic_rows_draw_from_their_own_streams():
    """A different anomaly rate moves every ordinary draw; the realistic entries stay as they were."""
    def realistic_rows(rate):
        lines, _, activity = generate_realistic_ledger(end=date(2024, 6, 30), anomaly_rate=rate,
                                                       seed=DEV_SEEDS[1])
        rows = lines[lines["entry_id"].isin(_added(activity))]
        return rows.drop(columns="entry_id").sort_values(
            ["posting_date", "entered_at", "line_no"], kind="stable").reset_index(drop=True)

    first = realistic_rows(0.015)
    assert len(first)
    pd.testing.assert_frame_equal(first, realistic_rows(0.04))


@pytest.mark.parametrize("end, lacking", [
    (date(2024, 1, 10), {PAYROLL, ALLOCATION}),  # paid on the 12th, closed on the 31st
    (date(2024, 1, 20), {ALLOCATION}),
])
def test_a_range_with_no_room_for_an_activity_leaves_it_out_and_says_so(end, lacking):
    start = date(2024, 1, 1)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        lines, _, activity = generate_realistic_ledger(start=start, end=end, seed=DEV_SEEDS[1])
    notes = [str(w.message) for w in caught if issubclass(w.category, ActivitySkipped)]
    assert len(notes) == len(lacking)
    for kind in lacking:
        (note,) = [n for n in notes if f"no {kind} entry" in n]
        assert note.startswith(f"{start}..{end} has ") and "\n" not in note
    assert not set(activity["activity"]) & lacking
    assert set(activity["entry_id"]) == set(lines["entry_id"])


def test_the_measurement_seed_is_guarded():
    with pytest.raises(pytest.fail.Exception, match="REALISTIC_SEED"):
        realistic._RealisticStreams(realistic.REALISTIC_SEED)
    # the ordinary half of the measured ledger comes from the same seed
    with pytest.raises(pytest.fail.Exception, match="REALISTIC_SEED"):
        generate_ledger(start=date(2024, 1, 1), end=date(2024, 1, 31), seed=realistic.REALISTIC_SEED)
