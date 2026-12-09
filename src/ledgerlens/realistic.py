"""A realistic ledger: the ordinary ledger for a seed, plus the multi-line activity real books hold.

The ordinary generator writes two-line entries only, so an entry's line count never varies and
every figure measured on it was measured on tidier books than any company keeps. This module
adds legitimate business on top and labels all of it normal: payroll runs and their monthly
remittances, allocations of shared costs, sales invoices with their tax, vendor bills of several
lines, invoices paid in pieces, month-end accruals and their reversals, an entry posted with an
amount wrong and put right, and amounts parked in suspense or between the company and an
affiliate and cleared within the month. As the held-out archetypes do, it draws from its own
random streams and numbers its entries after every other one, so taking them out gives back the
ordinary ledger for the seed, byte for byte, and a figure that moves on this ledger moves
because of them.

It is keyed as the ordinary ledger is keyed: the source each kind of business would have, the
same approver mix for manual entries, business days and hours, and about one entry in ten keyed
a few business days after the day it is posted to. It keeps clear of the eleven archetypes'
fingerprints (their fixed descriptions, an unbalanced entry, the rarely used accounts), so what
the tests flag on it says something about the tests, not about something put there for them to
find.
"""

from __future__ import annotations

import itertools
import random
import warnings
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import NamedTuple

import numpy as np
import pandas as pd

from .coa import account_name, account_type
from .generate import (
    _CUSTOMERS,
    DEFAULT_SEED,
    MANUAL_JE_APPROVERS,
    USERS,
    _business_datetime,
    _business_days,
    _is_business_day,
    _month_end,
    generate_ledger,
)

#: The realistic ledger's measurement seed, written down before the code that reads multi-line
#: entries was fixed, and passed to the generator for the first time only once that code was
#: frozen (the `realistic-freeze` tag): nothing is tuned on what it gives. The tests use other
#: seeds; until the measurement they also failed if anything generated with this one, and since
#: it two session fixtures regenerate the measured ledgers from it, each pinned by its digest
#: (`realistic_raw` and `realistic_ordinary_raw` in `tests/conftest.py`).
REALISTIC_SEED = 20261202


class RealisticActivity:
    """What kind of business each entry of a realistic ledger records.

    ``ORDINARY`` is every entry of the ordinary ledger, its anomalies included; the rest is the
    activity this module adds, all of it legitimate and labelled normal. The kind is written
    beside the labels, for evaluation only: detection code never reads it. ``REMITTANCE`` is a
    month's payroll withholdings and taxes, or its sales tax, paid the next month: not a payroll
    run or an invoice, though it pays what they left owed.
    """

    ORDINARY = "ordinary"
    PAYROLL = "payroll"
    ALLOCATION = "allocation"
    SALES_INVOICE = "sales_invoice"
    VENDOR_BILL = "vendor_bill"
    REMITTANCE = "remittance"
    PARTIAL_PAYMENT = "partial_payment"
    ACCRUAL = "accrual"
    ACCRUAL_REVERSAL = "accrual_reversal"
    CORRECTION = "correction"
    SUSPENSE = "suspense"
    INTERCOMPANY = "intercompany"

    ALL = (
        ORDINARY,
        PAYROLL,
        ALLOCATION,
        SALES_INVOICE,
        VENDOR_BILL,
        # after the documents that raise what it pays (payroll's withholdings and taxes, the
        # invoices' sales tax), and before the partial payments, which settle invoices
        REMITTANCE,
        PARTIAL_PAYMENT,
        ACCRUAL,
        ACCRUAL_REVERSAL,
        CORRECTION,
        SUSPENSE,
        INTERCOMPANY,
    )


_A = RealisticActivity

#: How many of each kind the default two-year range gets, in ``RealisticActivity.ALL``'s order:
#: entries, or groups for the four kinds built from several (an invoice's two or three payments;
#: an entry posted, reversed and posted again; an amount parked and cleared; a charge between
#: the company and its affiliate and its settlement). Payroll (two runs a month), allocations and
#: accruals follow the calendar, so another range gets as many as its months hold; so do the 48
#: insurance and software bills among the vendor bills, and the remittances: each month's
#: payroll withholdings and taxes and each month's sales tax, paid the next month (23 of each),
#: added by the payroll and the sales invoices' recipes after the runs and invoices they pay
#: (`_RECIPES` holds the order the kinds are added in). The rest is spread over the business
#: days (`_SPREAD`).
REALISTIC_MIX: dict[str, int] = {
    _A.PAYROLL: 48,
    _A.ALLOCATION: 72,
    _A.SALES_INVOICE: 900,
    _A.VENDOR_BILL: 648,
    _A.REMITTANCE: 46,
    _A.PARTIAL_PAYMENT: 100,
    _A.ACCRUAL: 23,
    _A.ACCRUAL_REVERSAL: 23,
    _A.CORRECTION: 20,
    _A.SUSPENSE: 48,
    _A.INTERCOMPANY: 48,
}

#: The activity spread over a range's business days rather than set by the calendar: how much
#: the default range gets, counted as REALISTIC_MIX counts it. Another range gets its share by
#: business days (`_share`), and at least one where it has room.
_SPREAD: dict[str, int] = {
    _A.SALES_INVOICE: 900,
    _A.VENDOR_BILL: 600,
    _A.PARTIAL_PAYMENT: 100,
    _A.CORRECTION: 20,
    _A.SUSPENSE: 48,
    _A.INTERCOMPANY: 48,
}

#: The business days of `generate_realistic_ledger`'s default range, which `_SPREAD` is set for.
_DEFAULT_BUSINESS_DAYS = len(_business_days(date(2024, 1, 1), date(2025, 12, 31)))

#: The source each kind is posted from, the one the ordinary ledger gives the same business:
#: invoices through AR, bills through AP, payroll through Payroll, a customer's payment through
#: Bank, and what is keyed by hand as Manual. A remittance has none of its own: it is posted
#: from the source of the kind whose liability it pays (`_post`'s ``pays``).
_SOURCES: dict[str, str] = {
    _A.PAYROLL: "Payroll",
    _A.ALLOCATION: "Manual",
    _A.SALES_INVOICE: "AR",
    _A.VENDOR_BILL: "AP",
    _A.PARTIAL_PAYMENT: "Bank",
    _A.ACCRUAL: "Manual",
    _A.ACCRUAL_REVERSAL: "Manual",
    _A.CORRECTION: "Manual",
    _A.SUSPENSE: "Manual",
    _A.INTERCOMPANY: "Manual",
}


class ActivitySkipped(UserWarning):
    """A range has no day an activity can land on, so the ledger is generated without it."""


class _RealisticStreams:
    """The realistic activity's own random streams, seeded apart from the ordinary and held-out ones."""

    def __init__(self, seed: int) -> None:
        self.rng = random.Random(f"ledgerlens-realistic:{seed}")
        self.nprng = np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(2,)))


class _Range:
    """The range a realistic ledger covers, and its business days in order."""

    def __init__(self, start: date, end: date) -> None:
        self.start = start
        self.end = end
        self.business = _business_days(start, end)


#: One line of an entry: account, debit and credit in cents (one of the two 0), description.
_Line = tuple[str, int, int, str]


class _Invoice(NamedTuple):
    """A sales invoice the realistic activity raised, for its payments to find."""

    day: date
    keyed: datetime
    number: int
    customer: str
    total: int  # cents


class _Entries:
    """Balanced entries of any number of lines, numbered on from the ordinary ledger's.

    Ids and rows take the form ``generate._EntryBuilder`` gives them. Amounts are whole cents
    until they are written, so an entry balances exactly rather than to a float's precision.
    It also keeps what one kind leaves for a later one: the invoices partial payments pay, each
    month's insurance and software cost for the month's bills, and the accruals to reverse.
    """

    def __init__(self, ordinary_count: int) -> None:
        self.rows: list[dict] = []
        self.labels: list[dict] = []
        self.kinds: dict[str, str] = {}
        self.invoices: list[_Invoice] = []
        self.pooled: list[tuple[date, str, int]] = []  # close, pool account, cents allocated
        self.accruals: list[tuple[date, datetime, list[_Line]]] = []  # posted, keyed, costs
        self._seq = ordinary_count

    def add(self, day: date, entered_at: datetime, lines: list[_Line], source: str,
            created_by: str, kind: str) -> None:
        self._seq += 1
        entry_id = f"JE-{day.year}-{self._seq:06d}"
        for line_no, (acct, debit, credit, description) in enumerate(lines, start=1):
            self.rows.append(
                {
                    "entry_id": entry_id,
                    "line_no": line_no,
                    "posting_date": day,
                    "entered_at": entered_at,
                    "fiscal_year": day.year,
                    "period": day.month,
                    "account_code": acct,
                    "account_name": account_name(acct),
                    "account_type": account_type(acct),
                    "description": description,
                    "debit": debit / 100,
                    "credit": credit / 100,
                    "source": source,
                    "created_by": created_by,
                }
            )
        self.labels.append({"entry_id": entry_id, "is_anomaly": False, "anomaly_type": ""})
        self.kinds[entry_id] = kind


def _cents(dollars: float) -> int:
    return round(dollars * 100)


def _amount(s: _RealisticStreams, mean: float, sigma: float) -> int:
    """An amount in cents, drawn lognormal as the ordinary ledger draws its amounts."""
    return _cents(float(s.nprng.lognormal(mean, sigma)))


def _debits(lines: list[_Line]) -> int:
    return sum(debit for _, debit, _, _ in lines)


def _manual_keyer(rng: random.Random) -> str:
    """Who keys a manual entry: an approver almost always, as ``generate._generate_normal`` draws it."""
    return rng.choice(MANUAL_JE_APPROVERS) if rng.random() < 0.94 else rng.choice(USERS)


#: About one realistic entry in ten is keyed after the day it is posted to: during the close,
#: or once its paperwork came in.
_LATE_SHARE = 0.1


def _keyed_at(s: _RealisticStreams, day: date) -> datetime:
    """When an entry posted on ``day`` is keyed: that day, or 1 to 5 business days later; in
    business hours either way."""
    if s.rng.random() < _LATE_SHARE:
        for _ in range(s.rng.randint(1, 5)):
            day = _on_or_after(day + timedelta(days=1))
    return _business_datetime(s.rng, day)


def _post(added: _Entries, s: _RealisticStreams, day: date, lines: list[_Line], kind: str,
          not_before: datetime | None = None, pays: str | None = None) -> datetime:
    """Add an entry as the ordinary ledger keys one, and return when it was keyed.

    Its source is its kind's, or for a remittance that of ``pays``, the kind whose liability it
    pays; a manual entry is keyed by an approver almost always, any other by any user. An entry
    that answers an earlier one (a reversal, a payment, a clearing) is keyed no earlier than
    that one was: when it would be, it is keyed with it.
    """
    source = _SOURCES[kind if pays is None else pays]
    entered_at = _keyed_at(s, day)
    if not_before is not None and entered_at < not_before:
        entered_at = not_before
    user = _manual_keyer(s.rng) if source == "Manual" else s.rng.choice(USERS)
    added.add(day, entered_at, lines, source, user, kind)
    return entered_at


def _split(total: int, key: dict[str, int]) -> list[int]:
    """``total`` cents shared by ``key`` (tenths of a percent adding up to 1000): each share to the
    nearest cent and the last what is left, so the shares add up to the total exactly, with the
    rounding cents on the last, as a split worked out in a spreadsheet has them."""
    shares, left = [], total
    for i, tenths in enumerate(key.values(), start=1):
        share = left if i == len(key) else (total * tenths + 500) // 1000
        shares.append(share)
        left -= share
    return shares


def _pieces(rng: random.Random, total: int, k: int) -> list[int]:
    """``k`` different amounts in cents adding up to ``total``: each but the last between a fifth
    and two fifths of it (four fifths when there are two), the last what is left."""
    high = total * (4 if k == 2 else 2) // 5
    while True:
        parts = [rng.randint(total // 5, high) for _ in range(k - 1)]
        parts.append(total - sum(parts))
        if len(set(parts)) == k:
            return parts


def _share(kind: str, r: _Range) -> int:
    """How much of a spread kind a range gets: the default range's, by its share of the business
    days, and at least one."""
    return max(1, round(_SPREAD[kind] * len(r.business) / _DEFAULT_BUSINESS_DAYS))


def _spread_days(s: _RealisticStreams, r: _Range, kind: str) -> list[date]:
    """A spread kind's days: its share of the range drawn from the business days, in date order
    (equal days are the same value, so their order does not matter)."""
    return sorted(s.rng.choice(r.business) for _ in range(_share(kind, r)))


# --- the calendar ---------------------------------------------------------------


def _on_or_before(day: date) -> date:
    """The business day on or before ``day``: a payday or a close that falls on a weekend or
    holiday is brought forward, as a company pays before a closed day rather than after it."""
    while not _is_business_day(day):
        day -= timedelta(days=1)
    return day


def _on_or_after(day: date) -> date:
    """The business day on or after ``day``."""
    while not _is_business_day(day):
        day += timedelta(days=1)
    return day


def _next_month(day: date) -> date:
    """The first day of the month after ``day``'s."""
    return _month_end(day) + timedelta(days=1)


def _months(start: date, end: date) -> list[date]:
    """The first day of each month the range touches."""
    months, cur = [], date(start.year, start.month, 1)
    while cur <= end:
        months.append(cur)
        cur = _next_month(cur)
    return months


def _paydays(start: date, end: date) -> list[date]:
    """Two a month, on the 15th and the last day; within the range only, so a range that ends
    on the 10th has no payday that month (the pay date itself is after it)."""
    days = []
    for first in _months(start, end):
        for target in (first.replace(day=15), _month_end(first)):
            day = _on_or_before(target)
            if start <= day <= end:
                days.append(day)
    return days


def _month_closes(start: date, end: date) -> list[date]:
    """Each month's last business day within the range: when its shared costs are allocated."""
    return [day for day in (_on_or_before(_month_end(first)) for first in _months(start, end))
            if start <= day <= end]


def _accrual_closes(start: date, end: date) -> list[date]:
    """The closes whose next month's first business day is in the range too, for the reversal:
    so the range's last month accrues nothing, and no reversal falls after the range."""
    return [day for day in _month_closes(start, end) if _on_or_after(_next_month(day)) <= end]


def _later_in_month(r: _Range, i: int) -> list[date]:
    """The range's business days after its ``i``-th, in the same month."""
    month = r.business[i].replace(day=1)
    return list(itertools.takewhile(lambda d: d.replace(day=1) == month, r.business[i + 1:]))


def _cleared_in_month(r: _Range) -> list[int]:
    """Which of the range's business days have a later one in their month, for what is parked
    on one to be cleared on the other."""
    return [i for i in range(len(r.business) - 1)
            if r.business[i + 1].replace(day=1) == r.business[i].replace(day=1)]


# --- payroll runs and remittances ------------------------------------------------

#: The departments, each with its semi-monthly gross wages in dollars before a run's own
#: variation: a distributor of about a dozen people.
_WAGES: dict[str, float] = {
    "Warehouse": 3_800.0,
    "Delivery": 2_600.0,
    "Sales": 3_100.0,
    "Customer Service": 1_700.0,
    "Purchasing": 1_500.0,
    "Finance": 1_900.0,
    "Administration": 2_200.0,
}

#: The hourly departments, whose overtime some runs carry.
_PAID_OVERTIME: tuple[str, ...] = ("Warehouse", "Delivery", "Customer Service")

_EMPLOYER_TAXES: tuple[tuple[str, float], ...] = (("Social Security", 0.062), ("Medicare", 0.0145))

#: Charged only on the first $7,000 of each person's wages in a year, which this payroll has
#: paid out by the end of March.
_UNEMPLOYMENT_TAXES: tuple[tuple[str, float], ...] = (
    ("federal unemployment tax", 0.006), ("state unemployment tax", 0.027))


def _add_payroll(added: _Entries, s: _RealisticStreams, r: _Range) -> None:
    """A run each payday, then each month's withholdings and payroll taxes remitted.

    A run puts wages and employer taxes in and withholdings and net pay out, 15 to 20 lines;
    net pay is what is left once every other line is rounded to the cent, so a run balances
    exactly with the rounding on its last line. What a month's runs withheld and owe in payroll
    taxes is paid from the operating account on the business day on or before the 15th of the
    next month, when monthly deposits are due; a range that ends before then leaves it owed.
    """
    owed: dict[date, dict[tuple[str, str], int]] = {}  # month: (account, what) -> cents
    for day in _paydays(r.start, r.end):
        run = f"Payroll {day}"
        lines: list[_Line] = [
            ("6000", _cents(base * float(s.nprng.lognormal(0.0, 0.03))), 0, f"{run} - wages, {dept}")
            for dept, base in _WAGES.items()
        ]
        for dept in _PAID_OVERTIME:
            if s.rng.random() < 0.4:
                lines.append(("6000", _cents(_WAGES[dept] * s.rng.uniform(0.04, 0.12)), 0,
                              f"{run} - overtime, {dept}"))
        gross = _debits(lines)
        taxes = _EMPLOYER_TAXES + (_UNEMPLOYMENT_TAXES if day.month <= 3 else ())
        employer = [("6010", round(gross * rate), 0, f"{run} - employer {name}") for name, rate in taxes]
        withheld = [
            ("2210", round(gross * s.rng.uniform(0.10, 0.12)), "federal income tax withheld"),
            ("2210", round(gross * 0.0765), "employee Social Security and Medicare withheld"),
            ("2220", round(gross * s.rng.uniform(0.045, 0.055)), "health insurance deductions"),
            ("2220", round(gross * s.rng.uniform(0.03, 0.04)), "401(k) deferrals"),
        ]
        payable = withheld + [("2200", _debits(employer), "employer payroll taxes payable")]
        lines += employer
        lines += [(acct, 0, cents, f"{run} - {what}") for acct, cents, what in payable]
        lines.append(("1010", 0, gross - sum(cents for _, cents, _ in withheld), f"{run} - net pay"))
        _post(added, s, day, lines, _A.PAYROLL)
        month = owed.setdefault(day.replace(day=1), {})
        for acct, cents, what in payable:
            month[(acct, what)] = month.get((acct, what), 0) + cents

    for first, amounts in owed.items():  # in date order: the paydays are
        day = _on_or_before(_next_month(first).replace(day=15))
        if day > r.end:
            continue
        label = f"Payroll remittance {first:%Y-%m}"
        lines = [(acct, cents, 0, f"{label} - {what}") for (acct, what), cents in amounts.items()]
        lines.append(("1000", 0, _debits(lines), f"{label} - paid from the operating account"))
        _post(added, s, day, lines, _A.REMITTANCE, pays=_A.PAYROLL)


# --- allocations ----------------------------------------------------------------

#: The departments' cost centres (`coa.py`), which shared costs are allocated to.
_COST_CENTRES: dict[str, str] = {
    "Warehouse": "7100",
    "Delivery": "7110",
    "Sales": "7120",
    "Customer Service": "7130",
    "Purchasing": "7140",
    "Finance": "7150",
    "Administration": "7160",
}

#: Each cost allocated at a month's close: what it is, the account it was pooled in, about what
#: a month of it comes to, what it is shared by, and each department's share in tenths of a
#: percent (adding up to 1000).
_SHARED_COSTS: tuple[tuple[str, str, float, str, dict[str, int]], ...] = (
    ("Rent", "6100", 6_400.0, "floor area",
     {"Warehouse": 457, "Delivery": 128, "Sales": 93, "Customer Service": 74, "Purchasing": 61,
      "Finance": 79, "Administration": 108}),
    ("Software", "6450", 2_150.0, "seats",
     {"Sales": 300, "Customer Service": 250, "Purchasing": 150, "Finance": 200,
      "Administration": 100}),
    ("Insurance", "6300", 1_850.0, "insured value", {"Warehouse": 583, "Delivery": 417}),
)


def _add_allocations(added: _Entries, s: _RealisticStreams, r: _Range) -> None:
    """At each close, each shared cost leaves its pool for the departments that share it.

    One credit to the pool, then a debit for each department (3 to 8 lines), shared as `_split`
    shares, so the rounding cents sit on the last line. A reclassification from one expense
    account to others is keyed by hand, so it is manual. The month's software and insurance
    are billed in the same month (`_POOL_BILLS`), for the amount allocated here.
    """
    for day in _month_closes(r.start, r.end):
        for cost, pool, base, basis, key in _SHARED_COSTS:
            total = _cents(base * float(s.nprng.lognormal(0.0, 0.03)))
            what = f"{cost} allocation {day:%Y-%m}"  # numbers, not a month's name: no locale
            lines: list[_Line] = [(pool, 0, total, f"{what} - by {basis}")]
            lines += [(_COST_CENTRES[dept], share, 0, f"{what} - {dept} {tenths // 10}.{tenths % 10}%")
                      for (dept, tenths), share in zip(key.items(), _split(total, key))]
            _post(added, s, day, lines, _A.ALLOCATION)
            if pool in _POOL_BILLS:
                added.pooled.append((day, pool, total))


# --- sales invoices and the tax on them -------------------------------------------

#: Sales tax on every invoice: the state's 6% and the county's 1% surtax, charged as one line.
_SALES_TAX_PERCENT = 7

#: Five digits, apart from the ordinary ledger's four-digit invoice numbers.
_FIRST_INVOICE_NUMBER = 10_001

_PRODUCT_LINES: tuple[str, ...] = (
    "paper goods", "janitorial supplies", "packaging", "food service disposables",
    "safety equipment", "breakroom supplies")


def _add_sales_invoices(added: _Entries, s: _RealisticStreams, r: _Range) -> None:
    """Invoices of one to four product lines and the sales tax on them, 3 to 6 lines.

    Numbered in date order. The receivable is the products plus the tax, which is rounded to
    the cent, half up. Each month's tax is remitted from the operating account on the business
    day on or before the 20th of the next month, when the return is due; a range that ends
    before then leaves it owed.
    """
    tax_by_month: dict[date, int] = {}
    for number, day in enumerate(_spread_days(s, r, _A.SALES_INVOICE), start=_FIRST_INVOICE_NUMBER):
        customer = s.rng.choice(_CUSTOMERS)
        what = f"Invoice {number} - customer {customer}"
        sold = [(_amount(s, 6.3, 0.8), product)
                for product in s.rng.sample(_PRODUCT_LINES, s.rng.randint(1, 4))]
        subtotal = sum(cents for cents, _ in sold)
        tax = (subtotal * _SALES_TAX_PERCENT + 50) // 100
        lines: list[_Line] = [("1200", subtotal + tax, 0, what)]
        lines += [("4000", 0, cents, f"{what} - {product}") for cents, product in sold]
        lines.append(("2300", 0, tax, f"{what} - sales tax {_SALES_TAX_PERCENT}%"))
        keyed = _post(added, s, day, lines, _A.SALES_INVOICE)
        added.invoices.append(_Invoice(day, keyed, number, customer, subtotal + tax))
        tax_by_month[day.replace(day=1)] = tax_by_month.get(day.replace(day=1), 0) + tax

    for first, tax in tax_by_month.items():  # in date order: the invoices are
        day = _on_or_before(_next_month(first).replace(day=20))
        if day <= r.end:
            label = f"Sales tax remittance {first:%Y-%m}"
            _post(added, s, day, [("2300", tax, 0, label), ("1000", 0, tax, label)], _A.REMITTANCE,
                  pays=_A.SALES_INVOICE)


# --- vendor bills -----------------------------------------------------------------

#: The pools billed each month, by whom, how the bill names them, and what each line of it is
#: for with its share of the month's cost in tenths of a percent. Rent is paid as the ordinary
#: ledger pays it.
_POOL_BILLS: dict[str, tuple[str, str, dict[str, int]]] = {
    "6450": ("Cloudline Software", "subscriptions",
             {"ERP licences": 400, "CRM seats": 250, "office suite": 200, "warehouse management": 150}),
    "6300": ("Nexa Insurance", "premium",
             {"general liability": 300, "property": 250, "commercial auto": 300,
              "workers' compensation": 150}),
}

#: The vendors whose bills run to several lines, and what each bills for: the account a line is
#: expensed to and what it says.
_BILLED_ITEMS: dict[str, tuple[tuple[str, str], ...]] = {
    "Citywide Supply": (("6600", "copy paper"), ("6600", "toner cartridges"),
                        ("6600", "binders and folders"), ("6700", "cleaning supplies"),
                        ("6700", "light bulbs"), ("6700", "hand tools")),
    "Acme Paper": (("6600", "copy paper"), ("6600", "envelopes"), ("6600", "labels"),
                   ("6600", "shipping forms"), ("6600", "notepads"), ("6600", "printer ink")),
    "Gulf Freight": (("5000", "inbound freight"), ("5000", "fuel surcharge"),
                     ("5000", "liftgate service"), ("5000", "detention charges"),
                     ("5000", "pallet fees"), ("5000", "residential delivery fee")),
    "Miami Power": (("6200", "electricity, warehouse"), ("6200", "electricity, office"),
                    ("6200", "electricity, yard lighting"), ("6200", "demand charge"),
                    ("6200", "franchise fee"), ("6200", "storm protection charge")),
    "Torres CPA": (("6400", "monthly bookkeeping review"), ("6400", "payroll tax filings"),
                   ("6400", "sales tax return preparation"), ("6400", "advisory hours"),
                   ("6400", "1099 preparation"), ("6400", "audit support")),
    "BlueRock Media": (("6500", "search ads"), ("6500", "social media ads"),
                       ("6500", "design hours"), ("6500", "trade show booth"),
                       ("6500", "email campaign"), ("6500", "print brochures")),
    "PrintWorks": (("6500", "product catalogs"), ("6500", "flyers"), ("6600", "business cards"),
                   ("6600", "invoice forms"), ("6600", "shipping labels"), ("6500", "banners")),
    "Coastal Facilities": (("6700", "HVAC service"), ("6700", "forklift maintenance"),
                           ("6700", "dock door repair"), ("6700", "pest control"),
                           ("6700", "fire extinguisher inspection"), ("6200", "waste removal")),
}


def _add_vendor_bills(added: _Entries, s: _RealisticStreams, r: _Range) -> None:
    """Bills of 3 to 6 expense lines and the payable they add up to.

    First the month's insurance premium and software subscriptions, each billed for what the
    month's close allocates, on the month's first business day in the range: so the two pools
    the allocations credit are funded, and each comes back to zero by the month's end. Then the
    bills spread over the range, each from one vendor for several of what it sells.
    """
    for close, pool, total in added.pooled:
        vendor, billed, key = _POOL_BILLS[pool]
        day = _on_or_after(max(close.replace(day=1), r.start))
        what = f"{vendor} {billed} {close:%Y-%m}"
        lines: list[_Line] = [(pool, share, 0, f"{what} - {item}")
                              for item, share in zip(key, _split(total, key))]
        lines.append(("2000", 0, total, what))
        _post(added, s, day, lines, _A.VENDOR_BILL)

    for day in _spread_days(s, r, _A.VENDOR_BILL):
        vendor = s.rng.choice(tuple(_BILLED_ITEMS))
        what = f"Bill {s.rng.randint(10_000, 99_999)} - {vendor}"
        lines = [(acct, _amount(s, 5.2, 0.8), 0, f"{what} - {item}")
                 for acct, item in s.rng.sample(_BILLED_ITEMS[vendor], s.rng.randint(3, 6))]
        lines.append(("2000", 0, _debits(lines), what))
        _post(added, s, day, lines, _A.VENDOR_BILL)


# --- partial payments -------------------------------------------------------------

#: How long after an invoice its pieces come in.
_PAYMENT_WINDOW = timedelta(days=60)


def _payment_days(r: _Range, invoice: _Invoice) -> list[date]:
    """The business days an invoice can be paid on: after it, within the window and the range."""
    last = min(invoice.day + _PAYMENT_WINDOW, r.end)
    return [d for d in r.business if invoice.day < d <= last]


def _paid_in_pieces(added: _Entries, r: _Range) -> list[_Invoice]:
    """The invoices a customer might pay in pieces: $100 or more, with three days to pay on."""
    return [inv for inv in added.invoices
            if inv.total >= 100_00 and len(_payment_days(r, inv)) >= 3]


def _add_partial_payments(added: _Entries, s: _RealisticStreams, r: _Range) -> None:
    """Invoices paid in two or three unequal pieces, on different days within two months.

    Each piece is a payment received, as the ordinary ledger records one: cash in, the
    receivable down by the piece. The pieces add up to the invoice exactly.
    """
    candidates = _paid_in_pieces(added, r)
    chosen = s.rng.sample(candidates, min(_share(_A.PARTIAL_PAYMENT, r), len(candidates)))
    for invoice in sorted(chosen, key=lambda inv: inv.number):  # each number is unique: no tie
        k = s.rng.choice((2, 3))
        days = sorted(s.rng.sample(_payment_days(r, invoice), k))
        for i, (day, cents) in enumerate(zip(days, _pieces(s.rng, invoice.total, k)), start=1):
            what = (f"Payment received - customer {invoice.customer} - invoice {invoice.number}, "
                    f"part {i} of {k}")
            _post(added, s, day, [("1000", cents, 0, what), ("1200", 0, cents, what)],
                  _A.PARTIAL_PAYMENT, not_before=invoice.keyed)


# --- accruals and their reversals --------------------------------------------------

#: What a close accrues: costs the month incurred whose bills come in the next.
_ACCRUED: tuple[tuple[str, str], ...] = (
    ("6200", "electricity used, not yet billed"),
    ("6200", "water and waste, not yet billed"),
    ("6400", "audit fees for the month"),
    ("6400", "legal fees, not yet billed"),
    ("6700", "repairs completed, not yet invoiced"),
    ("5000", "inbound freight, not yet invoiced"),
    ("7000", "interest on the note payable"),
)


def _accrual(costs: list[_Line], said: str) -> list[_Line]:
    """An accrual's lines: each cost, then accrued liabilities for them all."""
    lines: list[_Line] = [(acct, cents, 0, f"{said} - {item}") for acct, cents, _, item in costs]
    return lines + [("2100", 0, _debits(costs), f"{said} - accrued liabilities")]


def _add_accruals(added: _Entries, s: _RealisticStreams, r: _Range) -> None:
    """At each close but the range's last, three to five costs accrued against accrued liabilities."""
    for day in _accrual_closes(r.start, r.end):
        costs: list[_Line] = [(acct, _amount(s, 6.4, 0.5), 0, item)
                              for acct, item in s.rng.sample(_ACCRUED, s.rng.randint(3, 5))]
        keyed = _post(added, s, day, _accrual(costs, f"Accrual {day:%Y-%m}"), _A.ACCRUAL)
        added.accruals.append((day, keyed, costs))


def _add_accrual_reversals(added: _Entries, s: _RealisticStreams, r: _Range) -> None:
    """Each accrual reversed on the next month's first business day: its lines again, debit and
    credit swapped, so the cost falls in the month its bill is booked in. Where the accrual was
    keyed late, during the close, after the reversal's date, the reversal is keyed with it."""
    for day, keyed, costs in added.accruals:
        lines = _accrual(costs, f"Reversal of accrual {day:%Y-%m}")
        _post(added, s, _on_or_after(_next_month(day)),
              [(acct, credit, debit, what) for acct, debit, credit, what in lines],
              _A.ACCRUAL_REVERSAL, not_before=keyed)


# --- corrections ------------------------------------------------------------------

#: What a company card buys, keyed by hand from its statement.
_CARD_ITEMS: tuple[tuple[str, str], ...] = (
    ("6600", "office supplies"), ("6600", "postage"), ("6500", "online ads"),
    ("6700", "parts and tools"), ("6400", "filing fees"), ("6200", "internet service"))


def _card_statement(items: list[tuple[str, str]], amounts: list[int], said: str) -> list[_Line]:
    """A card statement's lines: each purchase, then the card's balance paid from cash."""
    lines: list[_Line] = [(acct, cents, 0, f"{said} - {item}")
                          for (acct, item), cents in zip(items, amounts)]
    return lines + [("1000", 0, sum(amounts), f"{said} - card balance paid")]


def _add_corrections(added: _Entries, s: _RealisticStreams, r: _Range) -> None:
    """A card statement keyed with one amount wrong, reversed and keyed again as it should be.

    The error comes to light 1 to 10 business days later, when the account is reconciled; that
    day the entry is reversed line for line and posted again with the right amount, so the
    re-post differs from the original in one line and in the total.
    """
    picks = sorted(s.rng.randrange(len(r.business) - 1) for _ in range(_share(_A.CORRECTION, r)))
    for ref, i in enumerate(picks, start=1):  # equal picks are the same value: no tie to break
        tag = f"CS-{ref:04d}"
        items = s.rng.sample(_CARD_ITEMS, s.rng.randint(2, 4))
        right = [_amount(s, 4.8, 0.8) for _ in items]
        wrong = list(right)
        j = s.rng.randrange(len(items))
        wrong[j] += s.rng.choice((-1, 1)) * max(1, round(right[j] * s.rng.uniform(0.05, 0.5)))
        keyed = _post(added, s, r.business[i],
                      _card_statement(items, wrong, f"Company card statement {tag}"), _A.CORRECTION)
        found = s.rng.choice(r.business[i + 1:i + 11])
        undone = _card_statement(items, wrong, f"Reversal of {tag}, keyed in error")
        _post(added, s, found, [(acct, credit, debit, what) for acct, debit, credit, what in undone],
              _A.CORRECTION, not_before=keyed)
        _post(added, s, found, _card_statement(items, right, f"Company card statement {tag}, as corrected"),
              _A.CORRECTION, not_before=keyed)


# --- suspense and intercompany ------------------------------------------------------


def _add_suspense(added: _Entries, s: _RealisticStreams, r: _Range) -> None:
    """A receipt nobody can place, held in suspense and applied before the month is out.

    It is cleared to the receivables of the one to three customers it turns out to be from,
    so the suspense account is back to zero by every month's end.
    """
    days = _cleared_in_month(r)
    for ref, i in enumerate(sorted(s.rng.choice(days) for _ in range(_share(_A.SUSPENSE, r))), start=1):
        tag = f"SR-{ref:04d}"
        total = _amount(s, 7.2, 0.6)
        held = f"Unidentified receipt {tag} - held in suspense"
        keyed = _post(added, s, r.business[i], [("1000", total, 0, held), ("1900", 0, total, held)],
                      _A.SUSPENSE)
        customers = s.rng.sample(_CUSTOMERS, s.rng.randint(1, 3))
        lines: list[_Line] = [("1900", total, 0, f"Suspense {tag} applied")]
        lines += [("1200", 0, cents, f"Suspense {tag} applied - customer {customer}")
                  for customer, cents in zip(customers, _pieces(s.rng, total, len(customers)))]
        _post(added, s, s.rng.choice(_later_in_month(r, i)), lines, _A.SUSPENSE, not_before=keyed)


#: The company's affiliate, which shares its warehouse and some of its staff.
_AFFILIATE = "Brightline Logistics"

#: What the company recharges the affiliate its share of (credited back to the cost), and what
#: the affiliate charges the company for.
_RECHARGED: tuple[tuple[str, str], ...] = (
    ("6100", "share of warehouse rent"), ("6200", "share of utilities"),
    ("6700", "share of maintenance"), ("6600", "share of supplies"))
_CHARGED: tuple[tuple[str, str], ...] = (
    ("6400", "shared accounting services"), ("6500", "shared marketing"),
    ("6600", "shared office supplies"), ("5000", "freight handled for the company"))


def _add_intercompany(added: _Entries, s: _RealisticStreams, r: _Range) -> None:
    """A charge between the company and its affiliate, settled in cash before the month is out.

    Either the company recharges the affiliate its share of costs (due from the affiliate) or
    the affiliate charges the company (due to it); two or three lines of costs either way, so
    both accounts are back to zero by every month's end.
    """
    days = _cleared_in_month(r)
    for ref, i in enumerate(sorted(s.rng.choice(days) for _ in range(_share(_A.INTERCOMPANY, r))), start=1):
        tag = f"IC-{ref:04d}"
        recharge = s.rng.random() < 0.5
        items = s.rng.sample(_RECHARGED if recharge else _CHARGED, s.rng.randint(2, 3))
        amounts = [_amount(s, 6.2, 0.5) for _ in items]
        total = sum(amounts)
        lines: list[_Line]
        if recharge:
            what = f"Recharge to {_AFFILIATE} {tag}"
            lines = [("1950", total, 0, what)]
            lines += [(acct, 0, cents, f"{what} - {item}") for (acct, item), cents in zip(items, amounts)]
            settled = f"{_AFFILIATE} settles {tag}"
            settlement: list[_Line] = [("1000", total, 0, settled), ("1950", 0, total, settled)]
        else:
            what = f"Charge from {_AFFILIATE} {tag}"
            lines = [(acct, cents, 0, f"{what} - {item}") for (acct, item), cents in zip(items, amounts)]
            lines.append(("2950", 0, total, what))
            settled = f"Paid {_AFFILIATE} {tag}"
            settlement = [("2950", total, 0, settled), ("1000", 0, total, settled)]
        keyed = _post(added, s, r.business[i], lines, _A.INTERCOMPANY)
        _post(added, s, s.rng.choice(_later_in_month(r, i)), settlement, _A.INTERCOMPANY,
              not_before=keyed)


# --- public API -------------------------------------------------------------------

#: Each kind's recipe, in the order they are added: that order is the draws' order, so it is the
#: ledger. The remittances have none of their own: payroll's and the sales invoices' add them.
_RECIPES: dict[str, Callable[[_Entries, _RealisticStreams, _Range], None]] = {
    _A.PAYROLL: _add_payroll,
    _A.ALLOCATION: _add_allocations,
    _A.SALES_INVOICE: _add_sales_invoices,
    _A.VENDOR_BILL: _add_vendor_bills,
    _A.PARTIAL_PAYMENT: _add_partial_payments,
    _A.ACCRUAL: _add_accruals,
    _A.ACCRUAL_REVERSAL: _add_accrual_reversals,
    _A.CORRECTION: _add_corrections,
    _A.SUSPENSE: _add_suspense,
    _A.INTERCOMPANY: _add_intercompany,
}

#: What a kind needs that a short range can lack, and how the warning words its absence. Sales
#: invoices and vendor bills need only a business day, and a range without one is refused.
_NEEDS: dict[str, tuple[Callable[[_Entries, _Range], bool], str]] = {
    _A.PAYROLL: (lambda added, r: bool(_paydays(r.start, r.end)),
                 "no payday (the business day on or before a month's 15th or its last day)"),
    _A.ALLOCATION: (lambda added, r: bool(_month_closes(r.start, r.end)),
                    "no month's last business day"),
    _A.PARTIAL_PAYMENT: (lambda added, r: bool(_paid_in_pieces(added, r)),
                         "no sales invoice of $100 or more with three business days to be paid on"),
    _A.ACCRUAL: (lambda added, r: bool(_accrual_closes(r.start, r.end)),
                 "no month's last business day with the next month's first after it"),
    _A.ACCRUAL_REVERSAL: (lambda added, r: bool(_accrual_closes(r.start, r.end)),
                          "no month's last business day with the next month's first after it"),
    _A.CORRECTION: (lambda added, r: len(r.business) > 1,
                    "no second business day to correct an entry on"),
    _A.SUSPENSE: (lambda added, r: bool(_cleared_in_month(r)),
                  "no month with two business days in it"),
    _A.INTERCOMPANY: (lambda added, r: bool(_cleared_in_month(r)),
                      "no month with two business days in it"),
}


def generate_realistic_ledger(
    start: date = date(2024, 1, 1),
    end: date = date(2025, 12, 31),
    entries_per_day: int = 10,
    anomaly_rate: float = 0.015,
    seed: int = DEFAULT_SEED,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """The ordinary ledger ``generate_ledger`` gives for these arguments, plus realistic activity.

    Returns ``(lines, labels, activity)``. ``lines`` and ``labels`` have the ordinary ledger's
    shape, sorted as it sorts them; every added entry is labelled normal. ``activity`` has one
    row per entry, in the labels' order: its ``entry_id`` and its ``activity``, a
    :class:`RealisticActivity` value (``ordinary`` for every entry ``generate_ledger`` wrote).

    The added entries come from :class:`_RealisticStreams` and are numbered after every
    ordinary entry, so without them the ledger is the ordinary one for the seed. How much of
    each kind is added follows the calendar or the range's business days (``REALISTIC_MIX``),
    not ``entries_per_day``. A range with no room for a kind leaves it out, with an
    :class:`ActivitySkipped` warning naming it, and the other kinds keep their counts; what
    ``generate_ledger`` refuses (a range with no business day) is refused here too. A month's
    remittance falls due in the next month, so a range that ends before then leaves that
    liability owed, with no remittance for it and no warning: nothing that fits the range is
    left out.
    """
    lines, labels = generate_ledger(start, end, entries_per_day, anomaly_rate, seed)
    streams = _RealisticStreams(seed)
    r = _Range(start, end)
    added = _Entries(len(labels))
    for kind in _RECIPES:
        if kind in _NEEDS:
            fits, lacking = _NEEDS[kind]
            if not fits(added, r):
                warnings.warn(f"{start}..{end} has {lacking}, so no {kind} entry was added",
                              ActivitySkipped, stacklevel=2)
                continue
        _RECIPES[kind](added, streams, r)

    if added.rows:  # concatenating an empty frame would change the columns' dtypes
        extra = pd.DataFrame(added.rows)
        extra["posting_date"] = pd.to_datetime(extra["posting_date"])
        extra["entered_at"] = pd.to_datetime(extra["entered_at"])
        # (entry_id, line_no) is unique, so neither order has a tie for the sort to break
        lines = (pd.concat([lines, extra], ignore_index=True)
                 .sort_values(["posting_date", "entry_id", "line_no"]).reset_index(drop=True))
        labels = (pd.concat([labels, pd.DataFrame(added.labels)], ignore_index=True)
                  .sort_values("entry_id").reset_index(drop=True))

    activity = labels[["entry_id"]].copy()
    activity["activity"] = [added.kinds.get(e, _A.ORDINARY) for e in labels["entry_id"]]
    return lines, labels, activity
