"""A realistic ledger: the ordinary ledger for a seed, plus the multi-line activity real books hold.

The ordinary generator writes two-line entries only, so an entry's line count never varies and
every figure measured on it was measured on tidier books than any company keeps. This module
adds legitimate business on top - payroll runs, allocations of shared costs and the like, each
entry several lines long - and labels all of it normal. As the held-out archetypes do, it draws
from its own random streams and numbers its entries after every other one, so taking them out
gives back the ordinary ledger for the seed, byte for byte, and a figure that moves on this
ledger moves because of them.

It is keyed as the ordinary ledger is keyed: the source each kind of business would have, the
same approver mix for manual entries, business days and hours. It keeps clear of the eleven
archetypes' fingerprints (their fixed descriptions, an unbalanced entry, the rarely used
accounts), so what the tests flag on it says something about the tests, not about something
put there for them to find.
"""

from __future__ import annotations

import random
import warnings
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from .coa import account_name, account_type
from .generate import (
    DEFAULT_SEED,
    MANUAL_JE_APPROVERS,
    USERS,
    _business_datetime,
    _is_business_day,
    _month_end,
    generate_ledger,
)

#: The realistic ledger's measurement seed, written down before the code that reads multi-line
#: entries is fixed, and passed to the generator for the first time only once that code is
#: frozen (the `realistic-freeze` tag): nothing is tuned on what it gives. The tests use other
#: seeds, and fail if anything generates with this one.
REALISTIC_SEED = 20261202


class RealisticActivity:
    """What kind of business each entry of a realistic ledger records.

    ``ORDINARY`` is every entry of the ordinary ledger, its anomalies included; the rest is the
    activity this module adds, all of it legitimate and labelled normal. The kind is written
    beside the labels, for evaluation only: detection code never reads it.
    """

    ORDINARY = "ordinary"
    PAYROLL = "payroll"
    ALLOCATION = "allocation"
    SALES_INVOICE = "sales_invoice"
    VENDOR_BILL = "vendor_bill"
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
        PARTIAL_PAYMENT,
        ACCRUAL,
        ACCRUAL_REVERSAL,
        CORRECTION,
        SUSPENSE,
        INTERCOMPANY,
    )


#: How many entries of each kind the default two-year range gets, in the order they are added.
#: Payroll and allocations follow the calendar (two paydays a month; rent, software and
#: insurance allocated at each month's close), so another range gets as many as its months hold.
REALISTIC_MIX: dict[str, int] = {
    RealisticActivity.PAYROLL: 48,
    RealisticActivity.ALLOCATION: 72,
}


class ActivitySkipped(UserWarning):
    """A range has no day an activity can land on, so the ledger is generated without it."""


class _RealisticStreams:
    """The realistic activity's own random streams, seeded apart from the ordinary and held-out ones."""

    def __init__(self, seed: int) -> None:
        self.rng = random.Random(f"ledgerlens-realistic:{seed}")
        self.nprng = np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(2,)))


#: One line of an entry: account, debit and credit in cents (one of the two 0), description.
_Line = tuple[str, int, int, str]


class _Entries:
    """Balanced entries of any number of lines, numbered on from the ordinary ledger's.

    Ids and rows take the form ``generate._EntryBuilder`` gives them. Amounts are whole cents
    until they are written, so an entry balances exactly rather than to a float's precision.
    """

    def __init__(self, ordinary_count: int) -> None:
        self.rows: list[dict] = []
        self.labels: list[dict] = []
        self.kinds: dict[str, str] = {}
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


def _manual_keyer(rng: random.Random) -> str:
    """Who keys a manual entry: an approver almost always, as ``generate._generate_normal`` draws it."""
    return rng.choice(MANUAL_JE_APPROVERS) if rng.random() < 0.94 else rng.choice(USERS)


# --- the calendar ---------------------------------------------------------------


def _on_or_before(day: date) -> date:
    """The business day on or before ``day``: a payday or a close that falls on a weekend or
    holiday is brought forward, as a company pays before a closed day rather than after it."""
    while not _is_business_day(day):
        day -= timedelta(days=1)
    return day


def _months(start: date, end: date) -> list[date]:
    """The first day of each month the range touches."""
    months, cur = [], date(start.year, start.month, 1)
    while cur <= end:
        months.append(cur)
        cur = _month_end(cur) + timedelta(days=1)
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


# --- payroll runs ---------------------------------------------------------------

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


def _add_payroll_runs(added: _Entries, s: _RealisticStreams, paydays: list[date]) -> None:
    """A run each payday: wages and employer taxes in, withholdings and net pay out, 15 to 20 lines.

    Net pay is what is left once every other line is rounded to the cent, so a run balances
    exactly with the rounding on its last line.
    """
    for day in paydays:
        entered_at, user = _business_datetime(s.rng, day), s.rng.choice(USERS)
        run = f"Payroll {day}"
        lines: list[_Line] = [
            ("6000", _cents(base * float(s.nprng.lognormal(0.0, 0.03))), 0, f"{run} - wages, {dept}")
            for dept, base in _WAGES.items()
        ]
        for dept in _PAID_OVERTIME:
            if s.rng.random() < 0.4:
                lines.append(("6000", _cents(_WAGES[dept] * s.rng.uniform(0.04, 0.12)), 0,
                              f"{run} - overtime, {dept}"))
        gross = sum(debit for _, debit, _, _ in lines)
        taxes = _EMPLOYER_TAXES + (_UNEMPLOYMENT_TAXES if day.month <= 3 else ())
        employer = [("6010", round(gross * rate), 0, f"{run} - employer {name}") for name, rate in taxes]
        withheld = [
            ("2210", round(gross * s.rng.uniform(0.10, 0.12)), "federal income tax withheld"),
            ("2210", round(gross * 0.0765), "employee Social Security and Medicare withheld"),
            ("2220", round(gross * s.rng.uniform(0.045, 0.055)), "health insurance deductions"),
            ("2220", round(gross * s.rng.uniform(0.03, 0.04)), "401(k) deferrals"),
        ]
        lines += employer
        lines += [(acct, 0, cents, f"{run} - {what}") for acct, cents, what in withheld]
        lines.append(("2200", 0, sum(debit for _, debit, _, _ in employer),
                      f"{run} - employer payroll taxes payable"))
        lines.append(("1010", 0, gross - sum(cents for _, cents, _ in withheld), f"{run} - net pay"))
        added.add(day, entered_at, lines, "Payroll", user, RealisticActivity.PAYROLL)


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


def _add_allocations(added: _Entries, s: _RealisticStreams, closes: list[date]) -> None:
    """At each close, each shared cost leaves its pool for the departments that share it.

    One credit to the pool, then a debit for each department (3 to 8 lines): each share rounded
    to the cent, and the last department takes what is left, so the entry balances with the
    rounding cents on its last line, as an allocation worked out in a spreadsheet does. A
    reclassification from one expense account to others is keyed by hand, so it is manual.
    """
    for day in closes:
        for cost, pool, base, basis, key in _SHARED_COSTS:
            entered_at, user = _business_datetime(s.rng, day), _manual_keyer(s.rng)
            total = _cents(base * float(s.nprng.lognormal(0.0, 0.03)))
            what = f"{cost} allocation {day:%Y-%m}"  # numbers, not a month's name: no locale
            lines: list[_Line] = [(pool, 0, total, f"{what} - by {basis}")]
            left = total
            for i, (dept, tenths) in enumerate(key.items(), start=1):
                share = left if i == len(key) else (total * tenths + 500) // 1000
                left -= share
                lines.append((_COST_CENTRES[dept], share, 0,
                              f"{what} - {dept} {tenths // 10}.{tenths % 10}%"))
            added.add(day, entered_at, lines, "Manual", user, RealisticActivity.ALLOCATION)


# --- public API -------------------------------------------------------------------

#: When each activity can land, and what a range with no such day lacks.
_SCHEDULES = {
    RealisticActivity.PAYROLL: (
        _paydays, "no payday (the business day on or before a month's 15th or its last day)"),
    RealisticActivity.ALLOCATION: (_month_closes, "no month's last business day"),
}

_RECIPES = {
    RealisticActivity.PAYROLL: _add_payroll_runs,
    RealisticActivity.ALLOCATION: _add_allocations,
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
    ordinary entry, so without them the ledger is the ordinary one for the seed. A range with
    no day for an activity leaves it out, with an :class:`ActivitySkipped` warning naming it;
    what ``generate_ledger`` refuses (a range with no business day) is refused here too.
    """
    lines, labels = generate_ledger(start, end, entries_per_day, anomaly_rate, seed)
    streams = _RealisticStreams(seed)
    added = _Entries(len(labels))
    for kind in REALISTIC_MIX:
        schedule, lacking = _SCHEDULES[kind]
        days = schedule(start, end)
        if not days:
            warnings.warn(f"{start}..{end} has {lacking}, so no {kind} entry was added",
                          ActivitySkipped, stacklevel=2)
            continue
        _RECIPES[kind](added, streams, days)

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
    activity["activity"] = [added.kinds.get(e, RealisticActivity.ORDINARY) for e in labels["entry_id"]]
    return lines, labels, activity
