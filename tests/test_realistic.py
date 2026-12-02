"""The realistic ledger: the ordinary ledger for a seed, plus multi-line activity from its own streams.

The recipes are developed and tested on DEV_SEEDS. REALISTIC_SEED is generated with once, after
the code is frozen; until then a guard in conftest.py fails any test that generates with it.
The calendar is worked out here from first principles, not through the generator's helpers, so
an expectation cannot share a mistake with them. Entries that belong together (an invoice and
its payments, an accrual and its reversal, a correction's three entries) are matched by what
their descriptions say, as a reviewer reading the ledger would match them.
"""

import calendar
import contextlib
import hashlib
import io
import re
import warnings
from datetime import date, timedelta

import pandas as pd
import pytest
from conftest import DEV_SEEDS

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

A = RealisticActivity
ORDINARY, PAYROLL, ALLOCATION = A.ORDINARY, A.PAYROLL, A.ALLOCATION

#: The source each kind is posted from: the one the ordinary ledger gives the same business.
SOURCES = {
    A.PAYROLL: "Payroll", A.ALLOCATION: "Manual", A.SALES_INVOICE: "AR", A.VENDOR_BILL: "AP",
    A.PARTIAL_PAYMENT: "Bank", A.ACCRUAL: "Manual", A.ACCRUAL_REVERSAL: "Manual",
    A.CORRECTION: "Manual", A.SUSPENSE: "Manual", A.INTERCOMPANY: "Manual",
}

#: How each remittance's description begins, and the kind whose liability it pays: it is posted
#: from that kind's source.
REMITTANCES = {"Payroll remittance ": A.PAYROLL, "Sales tax remittance ": A.SALES_INVOICE}

#: For the kinds REALISTIC_MIX counts in groups, what in an entry's description names its group.
GROUP = {
    A.PARTIAL_PAYMENT: r"invoice (\d+), part \d of \d$",
    A.CORRECTION: r"\b(CS-\d{4})\b",
    A.SUSPENSE: r"\b(SR-\d{4})\b",
    A.INTERCOMPANY: r"\b(IC-\d{4})\b",
}


@pytest.fixture(scope="module")
def realistic_by_seed():
    """For each development seed: the default-range realistic ledger (generating is the slow part)."""
    return {seed: generate_realistic_ledger(seed=seed) for seed in DEV_SEEDS}


def _added(activity):
    """The ids of the entries the realistic activity added."""
    return set(activity.loc[activity["activity"] != ORDINARY, "entry_id"])


def _of_kind(lines, activity, kind):
    return lines[lines["entry_id"].isin(activity.loc[activity["activity"] == kind, "entry_id"])]


def _entries(rows):
    """One row per entry, its line 1: the line that carries what the entry as a whole says."""
    return rows[rows["line_no"] == 1].set_index("entry_id")


def _cents(values):
    return [round(v * 100) for v in values]


def _business(d):
    return d.weekday() < 5 and not is_us_holiday(d)


def _on_or_before(d):
    """The business day on or before ``d``."""
    while not _business(d):
        d -= timedelta(days=1)
    return d


def _on_or_after(d):
    """The business day on or after ``d``."""
    while not _business(d):
        d += timedelta(days=1)
    return d


def _business_days_between(first, last):
    """How many business days come after ``first``, up to and including ``last``."""
    return sum(_business(first + timedelta(days=k)) for k in range(1, (last - first).days + 1))


def _months(start, end):
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def _next_month(month):
    """The first day of the month after ``month`` (a "YYYY-MM" label)."""
    y, m = map(int, month.split("-"))
    return date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)


def _month(d):
    return f"{d.year:04d}-{d.month:02d}"


def _runs(lines, activity):
    """Payroll's runs: every payroll entry (the monthly remittances are a kind of their own)."""
    return _of_kind(lines, activity, PAYROLL)


def _remittances(lines, activity, begins):
    """The remittance entries whose description begins ``begins``."""
    rows = _of_kind(lines, activity, A.REMITTANCE)
    ids = rows.loc[(rows["line_no"] == 1) & rows["description"].str.startswith(begins), "entry_id"]
    return rows[rows["entry_id"].isin(ids)]


def test_the_measurement_seed_is_none_of_the_others():
    assert realistic.REALISTIC_SEED not in (*DEV_SEEDS, DEFAULT_SEED, HELD_OUT_SEED)


def test_the_activity_types_and_the_mix():
    assert RealisticActivity.ALL == (
        "ordinary", "payroll", "allocation", "sales_invoice", "vendor_bill", "remittance",
        "partial_payment", "accrual", "accrual_reversal", "correction", "suspense", "intercompany")
    assert list(REALISTIC_MIX) == list(RealisticActivity.ALL[1:])  # every realistic kind, in order
    assert REALISTIC_MIX == {
        "payroll": 48, "allocation": 72, "sales_invoice": 900, "vendor_bill": 648,
        "remittance": 46, "partial_payment": 100, "accrual": 23, "accrual_reversal": 23,
        "correction": 20, "suspense": 48, "intercompany": 48}


def test_remittances_are_their_own_kind(realistic_by_seed):
    """A month's payroll withholdings and taxes, and its sales tax, are paid the next month: a
    remittance, typed as one, not as the payroll run or the invoice whose liability it pays. Every
    payroll entry is a run and every sales invoice an invoice; on the default range 23 of each
    remittance (every month's but the last)."""
    for seed, (lines, _, activity) in realistic_by_seed.items():
        first = _entries(lines)
        kind = activity.set_index("entry_id")["activity"]
        said = first.loc[kind.index[kind == A.REMITTANCE], "description"]
        begins = said.str.extract(r"^(Payroll remittance |Sales tax remittance )")[0]
        assert begins.notna().all(), seed
        assert begins.value_counts().to_dict() == {"Payroll remittance ": 23, "Sales tax remittance ": 23}
        assert first.loc[kind.index[kind == PAYROLL], "description"].str.startswith("Payroll ").all()
        assert not first.loc[kind.index[kind == PAYROLL], "description"].str.startswith(
            "Payroll remittance ").any(), seed
        assert first.loc[kind.index[kind == A.SALES_INVOICE], "description"].str.startswith(
            "Invoice ").all(), seed


def test_every_realistic_type_appears_on_the_default_range(realistic_by_seed):
    for _, (_, _, activity) in realistic_by_seed.items():
        assert set(activity["activity"]) == set(RealisticActivity.ALL)


def test_entries_average_more_than_two_lines(realistic_by_seed):
    for _, (lines, _, _) in realistic_by_seed.items():
        assert lines.groupby("entry_id").size().mean() > 2


def test_the_default_range_gets_the_mix(realistic_by_seed):
    """REALISTIC_MIX is what the default range gets: entries, or groups for the kinds built of several."""
    for seed, (lines, _, activity) in realistic_by_seed.items():
        first = _entries(lines)
        kind = activity.set_index("entry_id")["activity"]
        for k, n in REALISTIC_MIX.items():
            ids = kind.index[kind == k]
            if k in GROUP:
                said = first.loc[ids, "description"].str.extract(GROUP[k])[0]
                assert said.notna().all(), (seed, k)
                assert said.nunique() == n, (seed, k)
            else:
                assert len(ids) == n, (seed, k)
        size = lines.groupby("entry_id").size()
        multi = int((size[size.index.isin(_added(activity))] > 2).sum())
        assert 1_500 <= multi <= 2_500, (seed, multi)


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
        assert set(activity["activity"]) == set(RealisticActivity.ALL)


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
        for _, entry in rows.groupby("entry_id"):  # lines numbered 1, 2, ... with no gap
            assert sorted(entry["line_no"]) == list(range(1, len(entry) + 1))


def test_payroll_and_allocations_have_their_line_counts(realistic_by_seed):
    for seed, (lines, _, activity) in realistic_by_seed.items():
        for _, run in _runs(lines, activity).groupby("entry_id"):
            run = run.sort_values("line_no")
            assert 15 <= len(run) <= 20  # seven departments' wages, taxes and six credits at least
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
        assert sorted(posted[_runs(lines, activity)["entry_id"].unique()]) == paydays, seed
        assert sorted(posted[kind[kind == ALLOCATION].index]) == closes, seed
        assert len(closes) == REALISTIC_MIX[ALLOCATION]


def test_payroll_withholdings_and_taxes_are_remitted_the_next_month(realistic_by_seed):
    for seed, (lines, _, activity) in realistic_by_seed.items():
        runs = _runs(lines, activity)
        owed = (runs[runs["account_code"].isin(["2200", "2210", "2220"])]
                .assign(month=lambda f: f["posting_date"].map(_month))
                .groupby(["month", "account_code"])["credit"].sum())
        remitted = _remittances(lines, activity, "Payroll remittance ")
        months = []
        for _, entry in remitted.groupby("entry_id"):
            entry = entry.sort_values("line_no")
            month = re.match(r"Payroll remittance (\d{4}-\d{2}) - ", entry["description"].iloc[0]).group(1)
            months.append(month)
            assert entry["posting_date"].iloc[0].date() == _on_or_before(_next_month(month).replace(day=15))
            pays, paid = entry.iloc[:-1], entry.iloc[-1]
            assert paid["account_code"] == "1000" and round(paid["credit"] * 100) == round(pays["debit"].sum() * 100)
            by_account = pays.groupby("account_code")["debit"].sum()
            assert set(by_account.index) == {"2200", "2210", "2220"}
            for acct, amount in by_account.items():
                assert round(amount * 100) == round(owed[(month, acct)] * 100), (seed, month, acct)
        # every month's payroll but the range's last is remitted, each once
        assert sorted(months) == sorted(set(owed.index.get_level_values(0)) - {"2025-12"}), seed


def test_sales_invoices_carry_their_tax_and_it_is_remitted_monthly(realistic_by_seed):
    for seed, (lines, _, activity) in realistic_by_seed.items():
        rows = _of_kind(lines, activity, A.SALES_INVOICE)
        tax_by_month, numbers = {}, []
        for _, invoice in rows.groupby("entry_id"):
            invoice = invoice.sort_values("line_no")
            assert 3 <= len(invoice) <= 6, seed
            codes = list(invoice["account_code"])
            assert codes[0] == "1200" and codes[-1] == "2300" and set(codes[1:-1]) == {"4000"}
            sold = sum(_cents(invoice["credit"].iloc[1:-1]))
            tax = round(invoice["credit"].iloc[-1] * 100)
            assert tax == (sold * 7 + 50) // 100  # 7%, to the nearest cent, half up
            assert round(invoice["debit"].iloc[0] * 100) == sold + tax
            numbers.append(int(re.match(r"Invoice (\d+) - customer ", invoice["description"].iloc[0]).group(1)))
            month = _month(invoice["posting_date"].iloc[0])
            tax_by_month[month] = tax_by_month.get(month, 0) + tax
        assert numbers and len(set(numbers)) == len(numbers), seed  # each invoice its own number
        months = []
        for _, entry in _remittances(lines, activity, "Sales tax remittance ").groupby("entry_id"):
            entry = entry.sort_values("line_no")
            month = re.fullmatch(r"Sales tax remittance (\d{4}-\d{2})", entry["description"].iloc[0]).group(1)
            months.append(month)
            assert list(entry["account_code"]) == ["2300", "1000"]
            assert _cents(entry["debit"])[0] == tax_by_month[month] == _cents(entry["credit"])[1]
            assert entry["posting_date"].iloc[0].date() == _on_or_before(_next_month(month).replace(day=20))
        assert months and sorted(months) == sorted(set(tax_by_month) - {"2025-12"}), seed


def test_vendor_bills_have_three_to_six_expense_lines_and_fund_the_pools(realistic_by_seed):
    for seed, (lines, _, activity) in realistic_by_seed.items():
        for _, bill in _of_kind(lines, activity, A.VENDOR_BILL).groupby("entry_id"):
            bill = bill.sort_values("line_no")
            expenses, payable = bill.iloc[:-1], bill.iloc[-1]
            assert 3 <= len(expenses) <= 6, seed
            assert (expenses["account_type"] == "Expense").all() and (expenses["debit"] > 0).all()
            assert payable["account_code"] == "2000"
            assert round(payable["credit"] * 100) == sum(_cents(expenses["debit"]))
        # the insurance and software allocated each month are billed in the same month, so
        # neither pool runs negative and each comes back to zero by the month's end
        for pool in ("6300", "6450"):
            rows = lines[lines["account_code"] == pool]
            assert len(rows) and set(rows["entry_id"]) <= _added(activity)
            net = (rows["debit"] - rows["credit"]).groupby(rows["posting_date"].map(_month)).sum()
            assert (net.abs() < 0.005).all(), (seed, pool)
            billed = rows[rows["debit"] > 0]
            assert set(activity.set_index("entry_id").loc[billed["entry_id"], "activity"]) == {A.VENDOR_BILL}


def test_an_accrual_is_reversed_on_the_next_months_first_business_day(realistic_by_seed):
    for seed, (lines, _, activity) in realistic_by_seed.items():
        accruals = _of_kind(lines, activity, A.ACCRUAL)
        reversals = _of_kind(lines, activity, A.ACCRUAL_REVERSAL)
        accrued = _entries(accruals)
        reversed_ = _entries(reversals)
        assert len(accrued) == len(reversed_) > 0, seed
        for entry_id, first in accrued.iterrows():
            month = re.match(r"Accrual (\d{4}-\d{2}) - ", first["description"]).group(1)
            assert month != "2025-12", seed  # none in the range's last month
            assert first["posting_date"].date() == _on_or_before(_next_month(month) - timedelta(days=1))
            assert set(accruals.loc[accruals["entry_id"] == entry_id, "account_code"]) >= {"2100"}
            (match,) = reversed_.index[reversed_["description"].str.startswith(f"Reversal of accrual {month} - ")]
            accrual = accruals[accruals["entry_id"] == entry_id].sort_values("line_no")
            reversal = reversals[reversals["entry_id"] == match].sort_values("line_no")
            assert reversal["posting_date"].iloc[0].date() == _on_or_after(_next_month(month))
            # each line again, on the same account, with its debit and credit swapped
            assert list(reversal["account_code"]) == list(accrual["account_code"])
            assert _cents(reversal["debit"]) == _cents(accrual["credit"])
            assert _cents(reversal["credit"]) == _cents(accrual["debit"])
            assert reversed_.loc[match, "entered_at"] >= first["entered_at"]  # keyed with or after it


def test_a_correction_is_posted_reversed_and_reposted_at_another_amount(realistic_by_seed):
    for seed, (lines, _, activity) in realistic_by_seed.items():
        rows = _of_kind(lines, activity, A.CORRECTION)
        first = _entries(rows)
        refs = first["description"].str.extract(GROUP[A.CORRECTION])[0]
        assert len(refs) and refs.notna().all()
        for _, ids in refs.groupby(refs):
            assert len(ids) == 3, seed
            trio = first.loc[ids.index]
            said = trio["description"]
            (posted,) = said.index[said.str.startswith("Company card statement ") & ~said.str.contains("corrected")]
            (undone,) = said.index[said.str.startswith("Reversal of ")]
            (again,) = said.index[said.str.contains(", as corrected")]
            original, reversal, repost = (rows[rows["entry_id"] == e].sort_values("line_no")
                                          for e in (posted, undone, again))
            assert 3 <= len(original) <= 5 and original["account_code"].iloc[-1] == "1000"
            # the reversal undoes the original line for line; the re-post has its accounts
            assert list(reversal["account_code"]) == list(original["account_code"])
            assert _cents(reversal["debit"]) == _cents(original["credit"])
            assert _cents(reversal["credit"]) == _cents(original["debit"])
            assert list(repost["account_code"]) == list(original["account_code"])
            # at another amount: one purchase line differs, and the total with it
            wrong, right = _cents(original["debit"].iloc[:-1]), _cents(repost["debit"].iloc[:-1])
            assert sum(a != b for a, b in zip(wrong, right)) == 1
            assert _cents(original["credit"])[-1] != _cents(repost["credit"])[-1]
            # reversed and posted again together, after the original
            day = trio.loc[posted, "posting_date"]
            assert trio.loc[undone, "posting_date"] == trio.loc[again, "posting_date"] > day
            assert min(trio.loc[undone, "entered_at"], trio.loc[again, "entered_at"]) >= trio.loc[posted, "entered_at"]


def test_partial_payments_sum_to_their_invoice(realistic_by_seed):
    for seed, (lines, _, activity) in realistic_by_seed.items():
        invoices = _entries(_of_kind(lines, activity, A.SALES_INVOICE))
        invoices = invoices[invoices["description"].str.startswith("Invoice ")]
        number = invoices["description"].str.extract(r"^Invoice (\d+) - ")[0].astype(int)
        by_number = invoices.assign(number=number.values).set_index("number")
        payments = _of_kind(lines, activity, A.PARTIAL_PAYMENT)
        paid = _entries(payments)
        said = paid["description"].str.extract(r"invoice (\d+), part (\d) of (\d)$").astype(int)
        assert len(said), seed
        for n, parts in said.groupby(0):
            invoice = by_number.loc[n]
            ids = parts.sort_values(1).index
            k = parts[2].iloc[0]
            assert k in (2, 3) and list(parts.sort_values(1)[1]) == list(range(1, k + 1)), seed
            amounts = [round(v * 100) for v in paid.loc[ids, "debit"]]
            assert len(set(amounts)) == k  # unequal pieces
            assert sum(amounts) == round(invoice["debit"] * 100), (seed, n)
            days = list(paid.loc[ids, "posting_date"])
            assert invoice["posting_date"] < days[0] and days == sorted(set(days))  # days apart
            assert (paid.loc[ids, "entered_at"] >= invoice["entered_at"]).all()
            customer = re.match(r"Invoice \d+ - customer (.+)$", invoice["description"]).group(1)
            assert paid.loc[ids, "description"].str.contains(f"customer {customer} - ", regex=False).all()
            for entry_id in ids:
                entry = payments[payments["entry_id"] == entry_id].sort_values("line_no")
                assert list(entry["account_code"]) == ["1000", "1200"]


def test_pieces_are_drawn_again_until_they_differ():
    """Equal pieces are rare enough that no development seed draws them, so the redraw is pinned here."""
    class Draws:
        def __init__(self, values):
            self.values = list(values)

        def randint(self, low, high):
            value = self.values.pop(0)
            assert low <= value <= high
            return value

    assert realistic._pieces(Draws([50, 30]), 100, 2) == [30, 70]  # 50 and 50 drawn again
    assert realistic._pieces(Draws([30, 30, 20, 30]), 100, 3) == [20, 30, 50]  # 30, 30, 40 again
    assert realistic._pieces(Draws([]), 100, 1) == [100]  # one customer takes it all


def test_suspense_and_intercompany_clear_within_the_month(realistic_by_seed):
    for seed, (lines, _, activity) in realistic_by_seed.items():
        for acct in ("1900", "1950", "2950"):
            rows = lines[lines["account_code"] == acct]
            assert len(rows) and set(rows["entry_id"]) <= _added(activity), (seed, acct)
            net = (rows["debit"] - rows["credit"]).groupby(rows["posting_date"].map(_month)).sum()
            assert (net.abs() < 0.005).all(), (seed, acct)  # nothing left by any month's end
        for kind in (A.SUSPENSE, A.INTERCOMPANY):
            first = _entries(_of_kind(lines, activity, kind))
            refs = first["description"].str.extract(GROUP[kind])[0]
            for _, ids in refs.groupby(refs):
                pair = first.loc[ids.index].sort_values(["posting_date", "entered_at"], kind="stable")
                assert len(pair) == 2, (seed, kind)
                parked, cleared = pair["posting_date"]
                assert parked < cleared and _month(parked) == _month(cleared)
                assert pair["entered_at"].iloc[1] >= pair["entered_at"].iloc[0]


def test_some_realistic_entries_are_keyed_after_their_posting_date(realistic_by_seed):
    for seed, (lines, _, activity) in realistic_by_seed.items():
        entries = _entries(lines[lines["entry_id"].isin(_added(activity))])
        keyed, posted = entries["entered_at"].dt.normalize(), entries["posting_date"]
        late = entries[keyed > posted]
        assert 0.07 < len(late) / len(entries) < 0.13, seed  # about one in ten
        for _, entry in late.iterrows():
            stamp = entry["entered_at"]
            assert _business(stamp.date()) and 8 <= stamp.hour <= 17
            assert 1 <= _business_days_between(entry["posting_date"].date(), stamp.date()) <= 5
        assert (keyed >= posted).all()  # never before


def test_realistic_entries_are_keyed_as_the_ordinary_ledger_keys(realistic_by_seed):
    for seed, (lines, _, activity) in realistic_by_seed.items():
        rows = lines[lines["entry_id"].isin(_added(activity))]
        per_entry = rows.groupby("entry_id")[["posting_date", "entered_at", "source", "created_by"]]
        assert (per_entry.nunique() == 1).all().all(), seed  # one date, time, source, keyer an entry
        entries = _entries(rows)
        kind = activity.set_index("entry_id")["activity"].reindex(entries.index)
        # one source for each kind; a remittance's is the source of the kind whose liability it pays
        pays = entries["description"].str.extract(r"^(Payroll remittance |Sales tax remittance )")[0]
        expected = kind.where(kind != A.REMITTANCE, pays.map(REMITTANCES)).map(SOURCES)
        assert expected.notna().all() and (entries["source"] == expected).all(), seed
        assert entries["created_by"].isin(USERS).all()
        # manual entries come from an approver almost always, as the ordinary ones do
        manual = entries[entries["source"] == "Manual"]
        assert manual["created_by"].isin(MANUAL_JE_APPROVERS).mean() > 0.8
        stamp = entries["entered_at"]
        assert stamp.dt.hour.between(8, 17).all(), seed
        assert all(_business(d) for d in stamp.dt.date)
        assert all(_business(d) for d in entries["posting_date"].dt.date)
        assert entries["posting_date"].between(pd.Timestamp(2024, 1, 1), pd.Timestamp(2025, 12, 31)).all()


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


#: What a range ending on each day lacks: no payday by the 10th (the 15th is a holiday, so January's
#: first is the 12th), no month close by the 20th (the 31st), and so no accrual and no reversal.
@pytest.mark.parametrize("end, lacking", [
    (date(2024, 1, 10), {PAYROLL, ALLOCATION, A.ACCRUAL, A.ACCRUAL_REVERSAL}),
    (date(2024, 1, 20), {ALLOCATION, A.ACCRUAL, A.ACCRUAL_REVERSAL}),
    (date(2024, 1, 31), {A.ACCRUAL, A.ACCRUAL_REVERSAL}),  # a close, but no next month to reverse in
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
    # the rest all there, but a remittance, which falls due the next month: a range that ends
    # first leaves the liability owed, and that is no kind left out, so nothing warns of it
    assert set(activity["activity"]) == set(RealisticActivity.ALL) - lacking - {A.REMITTANCE}
    assert set(activity["entry_id"]) == set(lines["entry_id"])
    assert lines["posting_date"].between(pd.Timestamp(start), pd.Timestamp(end)).all()


def test_a_range_of_one_business_day_keeps_what_fits_in_it():
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        lines, _, activity = generate_realistic_ledger(start=date(2024, 1, 2), end=date(2024, 1, 2),
                                                       seed=DEV_SEEDS[2])
    skipped = {re.search(r"no (\w+) entry", str(w.message)).group(1)
               for w in caught if issubclass(w.category, ActivitySkipped)}
    # what needs a second day, a payday, a close or an earlier invoice is left out; the invoices
    # and bills of the day stay, and the day's sales tax is owed past the range's end
    assert set(activity["activity"]) == {ORDINARY, A.SALES_INVOICE, A.VENDOR_BILL}
    assert skipped == set(RealisticActivity.ALL) - {ORDINARY, A.SALES_INVOICE, A.VENDOR_BILL,
                                                     A.REMITTANCE}


def test_a_short_range_leaves_out_what_does_not_fit_with_a_warning():
    """1 to 10 January on the default seed: no payday (the 15th is a holiday, so the first is the
    12th) and no close, so no accrual or reversal either; everything else fits and is there.

    Every warning is recorded, not only ours: the ordinary generator warns of its own on this
    range (no month's last three days), and pytest.warns would pass that one on to the output.
    """
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        lines, labels, activity = generate_realistic_ledger(start=date(2024, 1, 1), end=date(2024, 1, 10))
    said = [str(w.message) for w in caught if issubclass(w.category, ActivitySkipped)]
    skipped = sorted(re.search(r", so no (\w+) entry was added$", note).group(1) for note in said)
    assert skipped == sorted([PAYROLL, ALLOCATION, A.ACCRUAL, A.ACCRUAL_REVERSAL])  # each once
    # and no remittance, the month's sales tax being owed past the range's end
    assert set(activity["activity"]) == set(RealisticActivity.ALL) - set(skipped) - {A.REMITTANCE}
    assert len(lines) and set(activity["entry_id"]) == set(lines["entry_id"])
    assert set(labels["entry_id"]) == set(lines["entry_id"])


def test_a_range_with_no_business_day_is_refused():
    with pytest.raises(ValueError, match="no business day"):
        generate_realistic_ledger(start=date(2024, 1, 1), end=date(2024, 1, 1))


def test_the_measurement_seed_is_guarded():
    with pytest.raises(pytest.fail.Exception, match="REALISTIC_SEED"):
        realistic._RealisticStreams(realistic.REALISTIC_SEED)
    # the ordinary half of the measured ledger comes from the same seed
    with pytest.raises(pytest.fail.Exception, match="REALISTIC_SEED"):
        generate_ledger(start=date(2024, 1, 1), end=date(2024, 1, 31), seed=realistic.REALISTIC_SEED)


# --- the multi-line review (docs/realistic.md) ---------------------------------------------

#: The stopping rule as the design wrote it, before any flag on a realistic ledger was looked at.
STOPPING_RULE = (
    "a test or feature misreads an entry when it gives a different answer for that entry only "
    "because the entry has more than two lines, for example by reading one line where its "
    "question is about the entry. A high flag rate is a finding, not a defect, and is never a "
    "reason to change a test."
)


def _doc_text():
    from pathlib import Path

    return (Path(__file__).resolve().parent.parent / "docs" / "realistic.md").read_text()


def test_realistic_doc_lists_every_test_with_its_reading():
    """Every test and model feature has a row saying whether it reads the entry or lines, what it
    does, and a verdict that is no misreading or an earlier fix; the stopping rule is quoted as
    it was written."""
    from ledgerlens.features import FEATURE_COLUMNS
    from ledgerlens.jets import REGISTRY

    text = _doc_text()
    assert STOPPING_RULE in " ".join(line.lstrip("> ").strip() for line in text.splitlines())
    rows = [line for line in text.splitlines() if line.startswith("| `")]
    for name in [*REGISTRY, *FEATURE_COLUMNS]:
        mine = [r for r in rows if r.startswith(f"| `{name}` |")]
        assert len(mine) == 1, f"{name} needs exactly one row in docs/realistic.md"
        cells = [c.strip() for c in mine[0].strip("|").split("|")]
        assert cells[1] in ("reads the entry", "reads lines"), f"{name}: {cells[1]!r}"
        assert cells[2], f"{name} needs what it does with an entry of more than two lines"
        assert cells[3].startswith(("No", "Fixed")), f"{name}: verdict {cells[3]!r}"


def test_realistic_doc_development_figures_carry_their_label_and_caveat():
    text = _doc_text()
    assert "\n### Development figures\n" in text
    section = text.split("\n### Development figures\n", 1)[1].split("\n## ", 1)[0]
    for needed in ("not the measurement", "not real books", "one generator",
                   "written for this project"):
        assert needed in section, f"the development figures lack {needed!r}"
    for seed in DEV_SEEDS:
        assert str(seed) in section, f"the development figures do not name seed {seed}"


def test_realistic_doc_names_the_known_simplifications():
    text = _doc_text()
    for phrase in ("stay open", "never funded", "keyed after `--end`",
                   "No test or feature reads an account balance"):
        assert phrase in text
    # the remittances are a kind of their own now, so no longer a simplification
    assert "typed as a sales invoice" not in text


def test_the_registration_is_complete():
    """The measurement is registered before it is made: the section names the seed, both ledgers,
    the four commands line for line, every figure to be reported and how it is read, the
    environment and the caveat, so what is reported cannot be shaped after the fact."""
    text = _doc_text()
    assert "\n## Registration" in text, "docs/realistic.md has no Registration section"
    section = text.split("\n## Registration", 1)[1].split("\n## ", 1)[0]
    lines = [line.strip() for line in section.splitlines()]
    flat = " ".join(" ".join(line.lstrip("> ") for line in lines).split()).lower()
    seed = str(realistic.REALISTIC_SEED)
    m, o = "out/realistic-measurement/M", "out/realistic-measurement/O"
    # Each command is a line of its own in a code block, as it will be typed.
    commands = [
        f"ledgerlens test {m}/realistic-ledger.csv --labels {m}/realistic-labels.csv"
        f" --activity {m}/realistic-activity.csv",
        f"ledgerlens score {m}/realistic-ledger.csv --labels {m}/realistic-labels.csv"
        f" --activity {m}/realistic-activity.csv",
        f"ledgerlens test {o}/ledger.csv --labels {o}/labels.csv",
        f"ledgerlens score {o}/ledger.csv --labels {o}/labels.csv",
    ]
    for command in commands:
        assert command in lines, f"the registration has no line {command!r}"
    for generate in (f"ledgerlens generate --realistic --out-dir {m}",
                     f"ledgerlens generate --seed {seed} --out-dir {o}"):
        assert generate in " ".join(section.split()), f"no generate line {generate!r}"
    for version in ("Python 3.9", "Python 3.12"):
        assert version in section, f"the environment does not name {version}"
    # The two kinds of false positive are each their own bullet, with their own tests.
    kinds = {
        "multi-line handling": ("JET-08", "JET-11"),
        "ordinary keying patterns": ("JET-07", "JET-12", "JET-02", "JET-03", "JET-04"),
    }
    for kind, ids in kinds.items():
        bullets = [line for line in lines if line.startswith("- false positives from")
                   and f"**{kind}" in line]
        assert len(bullets) == 1, f"no bullet for the false positives from {kind}"
        start = lines.index(bullets[0])
        block = " ".join(lines[start:start + 3])
        block = block.split("- false positives from", 2)
        block = "- false positives from" + (block[1] if len(block) > 1 else "")
        for test_id in ids:
            assert test_id in block, f"the {kind} bullet does not name {test_id}"
    assert "JET-07, JET-12 and the time-of-keying tests" in " ".join(section.split())
    # The groups are the tests in them, not a cause: a cause needs the stopping rule's evidence,
    # and what the development seeds showed of JET-11 is an observation, not the reading.
    needed_for_the_groups = [
        "the groups name which tests raised a flag, not why it was raised",
        "a group's name is no claim about the cause of a flag in it",
        "a cause is claimed only with the stopping rule's evidence",
        "never from a count or from the group a test sits in",
        "placed in neither group",
        "is a development observation, not how the measured flags are read",
    ]
    for phrase in needed_for_the_groups:
        assert phrase.lower() in flat, f"the registration does not say {phrase!r}"
    assert "would fire in a two-line entry" not in flat  # a cause the groups do not claim
    needed = [
        seed,
        "nothing has been generated with it",
        "byte-identical",
        "sha256",
        "ledger_digest",
        "realistic-freeze",
        "PYTHONPATH",
        "git check-ignore",
        "which ledgerlens",
        "status --porcelain",
        "pyarrow",
        "one seed of patterns written for this project: not real books",
        "re-measured",
        "nothing is regenerated",
        "rule flags only",
        "the same line or entry, in two-line form, answered differently",
        "true_anomalies",
        "no single cut is headlined",
        "(25, 50, 100 and 200)",
        "m's `ordinary` row of the activity table (entries flagged, per test) against o's"
        " flagged-entries count and o's `precision by test` entries column",
        "that ledger's `model only` plus `both` entries from its own tier comparison",
        "with no further arithmetic",
        "git -C <that worktree> rev-parse head",
        "in each of the two environments, `which ledgerlens`",
        "with no third generation",
        "that is reported as found and nothing is regenerated",
        "jet-07, jet-08, jet-09, jet-11",
        "precision by test",
        "the whole ledger",
        "are compared with o's file, line for line and label for label",
        "precision",
        "recall by archetype",
        "tier comparison",
        "lift",
        "n_lines",
        "posting_lag_days",
        "false positives",
    ]
    for phrase in needed:
        assert phrase.lower() in flat, f"the registration does not say {phrase!r}"


# --- JET-05 and JET-11 read a line: the same line gives the same flag in a longer entry ------


def _small_ledger(rows):
    """A prepared ledger from (entry id, account, account type, debit, credit) rows, manual, keyed
    on the 30th of a month; lines numbered in order within each entry."""
    lines, numbered = [], {}
    for entry_id, account, kind, debit, credit in rows:
        numbered[entry_id] = numbered.get(entry_id, 0) + 1
        lines.append({
            "entry_id": entry_id, "line_no": numbered[entry_id],
            "posting_date": pd.Timestamp("2024-03-30"), "entered_at": pd.Timestamp("2024-03-29 10:00"),
            "fiscal_year": 2024, "period": 3, "account_code": account,
            "account_name": "Account " + account, "account_type": kind,
            "description": "line", "debit": debit, "credit": credit,
            "source": "Manual", "created_by": "controller",
        })
    return ingest.prepare(pd.DataFrame(lines))


def test_jet05_flags_a_revenue_credit_alike_in_a_two_line_and_a_multi_line_entry():
    from ledgerlens import jets

    short = [("A", "1000", "Asset", 500.0, 0.0), ("A", "4000", "Revenue", 0.0, 500.0)]
    long_ = [("B", "1000", "Asset", 300.0, 0.0), ("B", "1100", "Asset", 150.0, 0.0),
             ("B", "2000", "Liability", 50.0, 0.0), ("B", "4000", "Revenue", 0.0, 500.0)]
    flags = jets.jet_period_end_manual_revenue(_small_ledger(short + long_))
    assert sorted(flags["entry_id"]) == ["A", "B"]
    reasons = dict(zip(flags["entry_id"], flags["reason"]))
    assert reasons["A"] == reasons["B"]
    # a credit to revenue that is not the largest line, and a debit to revenue, still count once
    mixed = [("C", "4000", "Revenue", 100.0, 0.0), ("C", "4000", "Revenue", 0.0, 500.0),
             ("C", "1000", "Asset", 0.0, 0.0), ("C", "1100", "Asset", 0.0, 100.0),
             ("C", "1200", "Asset", 100.0, 0.0)]
    flags = jets.jet_period_end_manual_revenue(_small_ledger(mixed))
    assert list(flags["entry_id"]) == ["C"]
    assert "$500.00" in flags["reason"].iloc[0]


def test_jet11_flags_a_line_alike_in_a_two_line_and_a_multi_line_entry():
    from ledgerlens import jets

    rows = []
    for n in range(40):  # the account's baseline: 40 lines of 100 to 139, so the MAD is not 0
        amount = 100.0 + n
        rows += [(f"N{n}", "4000", "Revenue", 0.0, amount), (f"N{n}", "1000", "Asset", amount, 0.0)]
    rows += [("BIG2", "4000", "Revenue", 0.0, 5000.0), ("BIG2", "1000", "Asset", 5000.0, 0.0)]
    rows += [("BIG4", "4000", "Revenue", 0.0, 5000.0), ("BIG4", "1000", "Asset", 2000.0, 0.0),
             ("BIG4", "1100", "Asset", 2000.0, 0.0), ("BIG4", "1200", "Asset", 1000.0, 0.0)]
    flags = jets.jet_large_value_outlier(_small_ledger(rows))
    revenue = flags[flags["reason"].str.contains("Account 4000")]  # the cash lines are judged too
    assert sorted(revenue["entry_id"]) == ["BIG2", "BIG4"]
    assert revenue["reason"].nunique() == 1


# --- a dress rehearsal of the measurement, on a development seed ----------------------------

#: The realistic ledger of seed 101 over the default range, as `generate --realistic --seed 101`
#: writes it, and the text `test` and `score` print for it with its labels and activity file:
#: the measurement's commands, run on a development seed. Pinned on a Mac, in the 3.9 and the
#: 3.12 environments (pandas 2.3.3 and 3.0.6), which printed the same bytes. The held-out
#: measurement's first Linux run printed tied rows in another order after its freeze; CI's Linux
#: jobs run this on every push, so a platform that orders a tie or reads a value differently
#: fails here before the realistic freeze. The figures behind these hashes are a development
#: seed's, not the measurement, and are quoted nowhere.
REHEARSAL = {
    "ledger_digest": "0628431125370c9e7029d7f654a0f8e0d013dbb07a710d1f4143967c0146d2c8",
    "activity_sha256": "0f029791f6eea4c138bac63852914fed4803710587f99c56710d762870342598",
    "test": "8adfa915b2762e8768bc6c1d209fcac86552df956d2209b4e1284918d50dbf52",
    "score": "3eef2b2cc5fefb81fe8e3e4716eb86c9334fa59eba0e96be21b9af32685667e4",
}


def test_a_rehearsal_of_the_measurement_prints_what_it_printed_on_a_mac(tmp_path):
    """The registered commands, in process as tests/test_limitations.py runs the held-out
    measurement's, on a development seed's realistic ledger: generated by the CLI, its digest
    and its activity file's sha256, then the exact text `test` and `score` print with
    ``--labels`` and ``--activity``. On a mismatch the text is shown, to be read against a Mac's."""
    from ledgerlens.cli import main

    seed = 101
    assert seed in DEV_SEEDS and seed != realistic.REALISTIC_SEED
    with contextlib.redirect_stdout(io.StringIO()):
        assert main(["generate", "--realistic", "--seed", str(seed), "--out-dir", str(tmp_path)]) == 0
    ledger, labels, activity = (str(tmp_path / f"realistic-{name}.csv")
                                for name in ("ledger", "labels", "activity"))
    assert ingest.ledger_digest(ingest.load_csv(ledger)) == REHEARSAL["ledger_digest"]
    with open(activity, "rb") as written:
        assert hashlib.sha256(written.read()).hexdigest() == REHEARSAL["activity_sha256"]
    for command in ("test", "score"):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            assert main([command, ledger, "--labels", labels, "--activity", activity]) == 0, command
        printed = buffer.getvalue()
        assert "\nFlags by activity type:\n" in printed, command  # the table is in what is pinned
        assert hashlib.sha256(printed.encode("utf-8")).hexdigest() == REHEARSAL[command], (
            f"`{command}` printed, on this platform:\n{printed}")
