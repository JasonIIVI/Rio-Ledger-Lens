"""Journal Entry Tests (JETs).

Deterministic, explainable tests of the kind an audit team runs over a full
population of journal entries. They are the first tier of LedgerLens: cheap,
transparent, and defensible in a workpaper. The ML layer (week 2) exists to
catch what these rules cannot describe, and the LLM layer (week 3) exists to
explain what both tiers produce.

Every test returns the same shape - one row per flagged entry with a plain
language ``reason`` - so the composite score can treat them uniformly and a
reviewer can read any single flag without reading the code.

A flag is a question, not a finding. The wording of every ``reason`` is
chosen with that in mind.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import numpy as np
import pandas as pd

from .controls import DEFAULT_CONTROLS, Controls, format_approvers, format_limit
from .ingest import entry_level, first_lines, known_values, plural
from .schema import ACCOUNT_TYPES, SOURCES

FLAG_COLUMNS = ("entry_id", "test_id", "test_name", "severity", "reason")

# Severity drives the composite score and the order a reviewer works the
# queue. High = a control may have failed; Medium = unusual, explain it;
# Low = worth a glance in aggregate.
HIGH, MEDIUM, LOW = "High", "Medium", "Low"


def _flags(rows: list[dict]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=list(FLAG_COLUMNS))
    return pd.DataFrame(rows, columns=list(FLAG_COLUMNS))


def _entry_pairs(df: pd.DataFrame) -> pd.DataFrame:
    """One row per entry with its debit and credit account codes."""
    debits = (
        df[df["debit"] > 0]
        .groupby("entry_id")["account_code"]
        .agg(lambda s: "|".join(sorted(set(s))))
        .rename("debit_accounts")
    )
    credits = (
        df[df["credit"] > 0]
        .groupby("entry_id")["account_code"]
        .agg(lambda s: "|".join(sorted(set(s))))
        .rename("credit_accounts")
    )
    pairs = pd.concat([debits, credits], axis=1).reset_index()
    pairs["pair"] = pairs["debit_accounts"].fillna("") + ">" + pairs["credit_accounts"].fillna("")
    return pairs


def _stacked(first: pd.DataFrame, second: pd.DataFrame) -> pd.DataFrame:
    """The two frames one above the other; an empty one is left out, so pandas has no empty
    frame to weigh when it sets the columns' types."""
    if not len(second):
        return first
    if not len(first):
        return second
    return pd.concat([first, second], ignore_index=True)


def _entry_account_pairs(df: pd.DataFrame, sides: pd.DataFrame | None = None) -> pd.DataFrame:
    """The pairs each entry is read by: columns ``entry_id``, ``debit_account``,
    ``credit_account``, ``pair`` and ``by_pairs``. ``sides`` is ``_entry_pairs(df)``, when the
    caller has it already.

    An entry is read by its pairs, one row per distinct (debit account, credit account) with
    ``pair`` as ``"{debit}>{credit}"`` and ``by_pairs`` true, only when it has more than two
    lines, an account on each side, and no line carrying both a debit and a credit. Every other
    entry (two lines or fewer, lines on one side only, or a line on both sides) keeps the reading
    it had: the one row ``_entry_pairs`` gives it, its whole set of debit accounts against its
    whole set of credit accounts (a side it lacks missing, and its pair ending or starting with
    ``>``), ``by_pairs`` false. So a two-line entry reads as it always did, by construction.
    Rows come by entry, then pair.
    """
    if sides is None:
        sides = _entry_pairs(df)
    lines = df.groupby("entry_id").size()
    both_columns = df.loc[(df["debit"] > 0) & (df["credit"] > 0), "entry_id"]
    by_pairs = (sides["debit_accounts"].notna() & sides["credit_accounts"].notna()
                & sides["entry_id"].map(lines).gt(2) & ~sides["entry_id"].isin(both_columns))
    read = df[df["entry_id"].isin(sides.loc[by_pairs, "entry_id"])]
    debits = (read.loc[read["debit"] > 0, ["entry_id", "account_code"]].drop_duplicates()
              .rename(columns={"account_code": "debit_account"}))
    credits = (read.loc[read["credit"] > 0, ["entry_id", "account_code"]].drop_duplicates()
               .rename(columns={"account_code": "credit_account"}))
    pairs = debits.merge(credits, on="entry_id")
    pairs["pair"] = pairs["debit_account"] + ">" + pairs["credit_account"]
    pairs["by_pairs"] = True
    kept = sides[~by_pairs].rename(columns={"debit_accounts": "debit_account",
                                            "credit_accounts": "credit_account"})
    pairs = _stacked(pairs, kept.assign(by_pairs=False))
    # The accounts break a tie on the pair, which only an account code holding ">" could make.
    return pairs.sort_values(["entry_id", "pair", "debit_account", "credit_account"]).reset_index(drop=True)


def _one_account(df: pd.DataFrame, side: str) -> pd.Index:
    """The entries whose lines on ``side`` ("debit" or "credit") hold exactly one account.

    Such a side is that account, so it is counted by every entry holding the account there,
    and an entry with one on each side, by every entry holding its one pair: longer entries
    included, as an entry read by its pairs is counted. Only a side of several accounts, or
    one an entry lacks, is still counted by its whole string.
    """
    held = df.loc[df[side] > 0].groupby("entry_id")["account_code"].nunique()
    return held.index[held.eq(1)]


# --- the tests --------------------------------------------------------------


def jet_round_amount(df: pd.DataFrame, min_amount: float = 1000.0) -> pd.DataFrame:
    """Entries for a suspiciously round value.

    Real invoices carry cents. Round thousands usually mean an estimate, an
    accrual, or a number somebody chose - all legitimate, all worth naming.
    """
    e = entry_level(df)
    hit = e[(e["entry_amount"] >= min_amount) & (e["entry_amount"] % 1000 == 0)]
    return _flags([
        {
            "entry_id": r.entry_id,
            "test_id": "JET-01",
            "test_name": "Round-dollar amount",
            "severity": MEDIUM,
            "reason": f"Entry total is exactly ${r.entry_amount:,.0f} - a round thousand. Confirm the "
                      "basis for the amount and whether it is an estimate or accrual."
                      ,
        }
        for r in hit.itertuples()
    ])


def jet_weekend_entry(df: pd.DataFrame) -> pd.DataFrame:
    """Entries keyed on a Saturday or Sunday."""
    e = entry_level(df)
    hit = e[e["is_weekend"]]
    return _flags([
        {
            "entry_id": r.entry_id,
            "test_id": "JET-02",
            "test_name": "Weekend posting",
            "severity": MEDIUM,
            "reason": "Keyed on {} (a weekend) by {}. Ask why the entry could not wait "
                      "for a business day.".format(r.entered_at.strftime("%A %Y-%m-%d"), r.created_by),
        }
        for r in hit.itertuples()
    ])


def jet_after_hours(df: pd.DataFrame, start_hour: int = 6, end_hour: int = 20) -> pd.DataFrame:
    """Entries keyed outside normal working hours."""
    e = entry_level(df)
    hit = e[(e["entered_hour"] < start_hour) | (e["entered_hour"] >= end_hour)]
    return _flags([
        {
            "entry_id": r.entry_id,
            "test_id": "JET-03",
            "test_name": "After-hours posting",
            "severity": MEDIUM,
            "reason": "Keyed at {} by {}, outside the {:02d}:00-{:02d}:00 window. "
                      "Corroborate with the user's normal working pattern."
                      .format(r.entered_at.strftime("%H:%M on %Y-%m-%d"), r.created_by,
                              start_hour, end_hour),
        }
        for r in hit.itertuples()
    ])


def jet_holiday_entry(df: pd.DataFrame) -> pd.DataFrame:
    """Entries keyed on a US federal holiday."""
    e = entry_level(df)
    hit = e[e["is_holiday"] & ~e["is_weekend"]]
    return _flags([
        {
            "entry_id": r.entry_id,
            "test_id": "JET-04",
            "test_name": "Holiday posting",
            "severity": MEDIUM,
            "reason": "Keyed on {}, a US federal holiday, by {}."
                      .format(r.entered_at.strftime("%Y-%m-%d"), r.created_by),
        }
        for r in hit.itertuples()
    ])


#: How many of a month's last days JET-05 reads as its close.
PERIOD_END_DAYS = 3


def _near_close(posting_date: pd.Series, days: int) -> pd.Series:
    month_end = posting_date + pd.offsets.MonthEnd(0)
    return (month_end - posting_date).dt.days < days


def jet_period_end_manual_revenue(df: pd.DataFrame, days: int = PERIOD_END_DAYS) -> pd.DataFrame:
    """Manual entries crediting revenue in the closing days of a period.

    AU-C 240 singles this pattern out: it is where revenue recognition gets
    stretched to hit a number.
    """
    rev = df[(df["account_type"] == "Revenue") & (df["credit"] > 0) & (df["source"] == "Manual")]
    if rev.empty:
        return _flags([])

    hit = rev[_near_close(rev["posting_date"], days)]

    seen, rows = set(), []
    for r in hit.itertuples():
        if r.entry_id in seen:
            continue
        seen.add(r.entry_id)
        rows.append({
            "entry_id": r.entry_id,
            "test_id": "JET-05",
            "test_name": "Period-end manual revenue",
            "severity": HIGH,
            "reason": "Manual credit of ${:,.2f} to {} on {}, within {} days of period close. "
                      "Obtain support and test cut-off."
                      .format(r.credit, r.account_name, r.posting_date.strftime("%Y-%m-%d"), days),
        })
    return _flags(rows)


def jet_just_under_threshold(
    df: pd.DataFrame, threshold: float = DEFAULT_CONTROLS.approval_limit, window: float = 0.03
) -> pd.DataFrame:
    """Amounts sitting just beneath an approval limit.

    One entry under the limit is nothing. A pattern of them is someone
    steering around a control. The limit is the company's (see ``controls``);
    the window is this test's own.
    """
    e = entry_level(df)
    lower = threshold * (1 - window)
    hit = e[(e["entry_amount"] >= lower) & (e["entry_amount"] < threshold)]
    return _flags([
        {
            "entry_id": r.entry_id,
            "test_id": "JET-06",
            "test_name": "Just under approval threshold",
            "severity": HIGH,
            "reason": f"${r.entry_amount:,.2f} falls within {window:.0%} beneath the {format_limit(threshold)} approval threshold. "
                      "Review for split or structured transactions."
                      ,
        }
        for r in hit.itertuples()
    ])


def jet_duplicate_entries(df: pd.DataFrame, days: int = 7) -> pd.DataFrame:
    """Near-identical entries posted within a short window.

    Matches on amount, account pair and description - the fingerprint of a
    double-posted invoice.
    """
    e = entry_level(df).merge(_entry_pairs(df), on="entry_id", how="left")

    rows = []
    key = ["entry_amount", "pair", "description"]
    # Only an entry whose fingerprint occurs again can be a duplicate. Nearly every
    # fingerprint occurs once, and visiting each of those groups was most of this test's
    # time on a large ledger (99,633 groups for 100,569 entries, 730 of them of two or more).
    again = e[e.duplicated(key, keep=False)]
    for _, group in again.groupby(key, dropna=False):
        # Two postings of one invoice on one day tie on the date. The one keyed
        # first stands as the original (then the lower id), so which of them is
        # flagged is not left to how a sort orders a tie.
        ordered = group.sort_values(["posting_date", "entered_at", "entry_id"])
        first = ordered.iloc[0]
        for r in ordered.iloc[1:].itertuples():
            gap = (r.posting_date - first["posting_date"]).days
            if 0 <= gap <= days:
                rows.append({
                    "entry_id": r.entry_id,
                    "test_id": "JET-07",
                    "test_name": "Possible duplicate entry",
                    "severity": HIGH,
                    "reason": "Same amount (${:,.2f}), accounts and description as {} posted "
                              "{} day(s) earlier. Confirm this is not a double posting."
                              .format(r.entry_amount, first["entry_id"], gap),
                })
    return _flags(rows)


def jet_rare_account_pair(df: pd.DataFrame, max_occurrences: int = 3) -> pd.DataFrame:
    """Account combinations that almost never occur in this ledger.

    The baseline is learned from the population itself, so the test adapts to
    whatever the entity actually does rather than to a hardcoded expectation.

    An entry of more than two lines is read by its pairs, each account it debits
    against each account it credits, and a pair's count is the number of entries
    holding it, each entry not read by pairs holding its whole string once. Read as
    one string of all its accounts, a payroll run or an allocation was a combination
    seen once, however common each of its pairs. Such an entry is flagged once when
    any of its pairs is rare, and the reason names each rare pair. Every other entry
    (``_entry_account_pairs`` says which) is read as it was, as one string. One with a
    single account on each side (a two-line entry, say) is that one pair, and is counted
    by every entry holding it, longer ones included: counted by its string it was rare
    while longer entries held its pair. Only an entry with one side, or with several
    accounts on a side, is counted by the entries whose whole sets of accounts are its
    own. On a ledger of two-line entries the two counts are the same.
    """
    sides = _entry_pairs(df)
    pairs = _entry_account_pairs(df, sides)
    holders = pairs.drop_duplicates(["entry_id", "pair"])["pair"].value_counts()
    as_before = sides["pair"].value_counts()
    one_pair = (pairs["entry_id"].isin(_one_account(df, "debit"))
                & pairs["entry_id"].isin(_one_account(df, "credit")))
    n = np.where((pairs["by_pairs"] | one_pair).to_numpy(),
                 pairs["pair"].map(holders).fillna(0).astype("int64").to_numpy(),
                 pairs["pair"].map(as_before).fillna(0).astype("int64").to_numpy())
    rare = pairs[n <= max_occurrences].assign(n=n[n <= max_occurrences])
    if rare.empty:
        return _flags([])

    # Each rare pair's words, built for every row at once: on a ledger where most entries are
    # rare, a Python loop over the entries was most of the test's time. str() writes a missing
    # side as the f-string did.
    named = ("Debit " + rare["debit_account"].astype(object).map(str)
             + " / credit " + rare["credit_account"].astype(object).map(str)
             + " occurs only " + rare["n"].astype(str) + " time(s)").astype(object)
    named.index = pd.Index(rare["entry_id"])
    alone = ~named.index.duplicated(keep=False)
    reasons = named[alone]
    if not alone.all():  # an entry with several rare pairs names them in the order of the pairs
        joined = named[~alone].groupby(level=0, sort=False).agg("; ".join)
        reasons = pd.concat([reasons, joined]).sort_index()
    return _flags([
        {
            "entry_id": entry_id,
            "test_id": "JET-08",
            "test_name": "Rare account combination",
            "severity": MEDIUM,
            "reason": reason + " in the population. Understand the business purpose.",
        }
        for entry_id, reason in zip(reasons.index.tolist(), reasons.tolist())
    ])


def jet_dormant_account(df: pd.DataFrame, dormant_days: int = 120) -> pd.DataFrame:
    """Activity in an account that had been quiet for a long stretch."""
    rows = []
    for account, chunk in df.groupby("account_code", observed=True):
        # Entries on the day an account wakes tie on the date; the gap goes to
        # the one keyed first (then the lower id), not to how a sort orders a tie.
        ordered = chunk.sort_values(["posting_date", "entered_at", "entry_id"])
        gaps = ordered["posting_date"].diff().dt.days
        woken = ordered[gaps > dormant_days]
        for r in woken.itertuples():
            rows.append({
                "entry_id": r.entry_id,
                "test_id": "JET-09",
                "test_name": "Dormant account activity",
                "severity": MEDIUM,
                "reason": f"Account {account} ({r.account_name}) had no activity for {gaps.loc[r.Index] if r.Index in gaps.index else dormant_days:.0f} days before this entry."
                          ,
            })
    return _flags(rows)


def jet_unbalanced_entry(df: pd.DataFrame, tolerance: float = 0.005) -> pd.DataFrame:
    """Entries whose debits do not equal their credits.

    A conforming ERP cannot produce these. If one appears, either a control
    failed or the extract is incomplete - and the population cannot be relied
    on until that is resolved.
    """
    e = entry_level(df)
    hit = e[e["imbalance"].abs() > tolerance]
    return _flags([
        {
            "entry_id": r.entry_id,
            "test_id": "JET-10",
            "test_name": "Unbalanced entry",
            "severity": HIGH,
            "reason": f"Debits ${r.total_debit:,.2f} do not equal credits ${r.total_credit:,.2f} (difference ${r.imbalance:,.2f}). "
                      "Resolve before relying on the population."
                      ,
        }
        for r in hit.itertuples()
    ])


def jet_large_value_outlier(df: pd.DataFrame, z_threshold: float = 3.5) -> pd.DataFrame:
    """Entries far larger than that account normally sees.

    Two deliberate choices here. First, a median/MAD robust z-score rather
    than mean/standard-deviation, because a handful of large entries would
    otherwise inflate the very baseline being used to judge them. Second, the
    score is computed on log10(amount): transaction values are lognormal, so
    scoring raw dollars flags the entire natural right tail of the
    distribution and buries the reviewer in false positives.

    The default threshold of 3.5 was picked empirically against the labelled
    ledger rather than chosen for roundness - see docs/tuning.md. It judges lines,
    so one entry can raise it twice: at 3.0 it raises 19 flags on 14 entries, 7 of
    them injected anomalies; at 3.5, 8 flags on 7 entries, 6 of them anomalies; at
    5.0 nothing at all.
    """
    rows = []
    for _account, chunk in df.groupby("account_code", observed=True):
        amounts = chunk["abs_amount"]
        amounts = amounts[amounts > 0]
        if len(amounts) < 30:
            continue
        logged = np.log10(amounts)
        median = logged.median()
        mad = (logged - median).abs().median()
        if mad == 0:
            continue
        robust_z = 0.6745 * (logged - median) / mad
        for idx, z in robust_z.items():
            if z > z_threshold:
                r = chunk.loc[idx]
                rows.append({
                    "entry_id": r["entry_id"],
                    "test_id": "JET-11",
                    "test_name": "Large value outlier",
                    "severity": MEDIUM,
                    "reason": "${:,.2f} in {} is {:.1f} robust standard deviations above the "
                              "account median of ${:,.2f} (measured on a log scale, since "
                              "transaction values are lognormal)."
                              .format(r["abs_amount"], r["account_name"], z, 10 ** median),
                })
    return _flags(rows)


def jet_unapproved_manual_entry(
    df: pd.DataFrame, approvers: tuple[str, ...] = DEFAULT_CONTROLS.manual_entry_approvers
) -> pd.DataFrame:
    """Manual journal entries keyed by someone outside the approved list.

    A segregation-of-duties test: who is allowed to touch the ledger directly?
    The list is the company's (see ``controls``), named in the reason as given.
    """
    e = entry_level(df)
    hit = e[(e["source"] == "Manual") & (~e["created_by"].isin(approvers))]
    return _flags([
        {
            "entry_id": r.entry_id,
            "test_id": "JET-12",
            "test_name": "Manual entry outside approver list",
            "severity": LOW,
            "reason": f"Manual entry keyed by {r.created_by}, who is not in the approved list "
                      f"({format_approvers(approvers)}). Confirm delegated authority.",
        }
        for r in hit.itertuples()
    ])


# --- registry ---------------------------------------------------------------

TestFn = Callable[[pd.DataFrame], pd.DataFrame]

REGISTRY: dict[str, tuple[str, TestFn]] = {
    "JET-01": ("Round-dollar amount", jet_round_amount),
    "JET-02": ("Weekend posting", jet_weekend_entry),
    "JET-03": ("After-hours posting", jet_after_hours),
    "JET-04": ("Holiday posting", jet_holiday_entry),
    "JET-05": ("Period-end manual revenue", jet_period_end_manual_revenue),
    "JET-06": ("Just under approval threshold", jet_just_under_threshold),
    "JET-07": ("Possible duplicate entry", jet_duplicate_entries),
    "JET-08": ("Rare account combination", jet_rare_account_pair),
    "JET-09": ("Dormant account activity", jet_dormant_account),
    "JET-10": ("Unbalanced entry", jet_unbalanced_entry),
    "JET-11": ("Large value outlier", jet_large_value_outlier),
    "JET-12": ("Manual entry outside approver list", jet_unapproved_manual_entry),
}

SEVERITY_WEIGHT = {HIGH: 3.0, MEDIUM: 2.0, LOW: 1.0}

RAN, RAN_ON_SOME, NOT_RUN = "ran", "ran on some entries", "not run"
#: Printed ahead of the gaps, in these words everywhere.
GAPS_NOTE = ("Some tests could not judge every entry, because the ledger does not record what they "
             "turn on. A test that did not run raises no flag, and that is not a clean result.")

_NO_DAY, _NO_HOUR, _NO_USER = "no entry date", "no time of day", "no user"
_NO_SOURCE = "a source that is not one of " + ", ".join(SOURCES)
_NO_TYPE = "an account type that is not one of " + ", ".join(ACCOUNT_TYPES)


@dataclass(frozen=True)
class Coverage:
    """How much of what a test looks at it could judge.

    ``scope`` counts the entries the test looks at (every entry; for JET-12 the ones that are
    manual or may be, and for JET-05 those that credit, or may credit, revenue near a month's
    close), ``left_out`` those of them it could not judge, and
    ``reasons`` says what was not recorded, with a count each. No word of it comes from the
    ledger, so every surface can print it as it stands.
    """

    test_id: str
    scope: int
    left_out: int = 0
    reasons: tuple[str, ...] = ()

    @property
    def state(self) -> str:
        if not self.left_out:
            return RAN
        return NOT_RUN if self.left_out == self.scope else RAN_ON_SOME

    def outcome(self) -> str:
        if self.state == RAN:
            return RAN
        how = NOT_RUN if self.state == NOT_RUN else (
            f"ran on {self.scope - self.left_out:,} of the {self.scope:,} entries it looks at")
        return "; ".join((how, *self.reasons))

    def sentence(self) -> str:
        return f"{self.test_id} {REGISTRY[self.test_id][0]}: {self.outcome()}"

    def as_dict(self) -> dict[str, Any]:
        return {"test_id": self.test_id, "test_name": REGISTRY[self.test_id][0],
                "state": self.state, "entries_in_scope": self.scope,
                "entries_left_out": self.left_out, "reasons": list(self.reasons)}


def _judged(df: pd.DataFrame) -> dict[str, tuple[int, pd.Index, tuple[str, ...]]]:
    """For each test that turns on a value a source system may not record: how many entries it
    looks at, the ones it cannot judge, and why. No other test turns on one: JET-07 and JET-09
    read ``entered_at`` only to order entries posted on one day, which decides the entry that
    carries a flag, not whether there is one."""
    first = first_lines(df)
    known = known_values(first)
    manual = (first["source"] == "Manual").fillna(False).astype(bool)

    def found(scope: pd.Series, missing: list[tuple[pd.Series, str]]
              ) -> tuple[int, pd.Index, tuple[str, ...]]:
        left = pd.Series(False, index=scope.index)
        reasons = []
        for lacks, what in missing:
            n = int((scope & lacks).sum())
            if n:
                left |= scope & lacks
                reasons.append(plural(n, "entry has ", "entries have ") + what)
        return int(scope.sum()), left.index[left], tuple(reasons)

    every = pd.Series(True, index=first.index)
    out = {
        "JET-02": found(every, [(~known["day"], _NO_DAY)]),
        "JET-03": found(every, [(~known["hour"], _NO_HOUR)]),
        "JET-04": found(every, [(~known["day"], _NO_DAY)]),
        "JET-12": found(manual | ~known["source"],
                        [(~known["source"], _NO_SOURCE), (manual & ~known["user"], _NO_USER)]),
    }
    # JET-05 reads lines: a credit near a month's close that is, or may be, a manual one to revenue.
    # Any other date settles the answer, whatever the source and the account type are. One line
    # with both known decides the entry, whatever the lines beside it lack.
    lines = known_values(df)
    may_be = ((df["credit"] > 0) & ((df["source"] == "Manual").fillna(False) | ~lines["source"])
              & ((df["account_type"] == "Revenue").fillna(False) | ~lines["account_type"])
              & _near_close(df["posting_date"], PERIOD_END_DAYS)).astype(bool)
    by_entry = df.loc[may_be, ["entry_id"]].assign(
        source=~lines.loc[may_be, "source"], account_type=~lines.loc[may_be, "account_type"])
    by_entry["decided"] = ~by_entry["source"] & ~by_entry["account_type"]
    seen = by_entry.groupby("entry_id").any()
    out["JET-05"] = found(pd.Series(True, index=seen.index),
                          [(seen["source"] & ~seen["decided"], _NO_SOURCE),
                           (seen["account_type"] & ~seen["decided"], _NO_TYPE)])
    return out


def unjudged(df: pd.DataFrame) -> dict[str, pd.Index]:
    """The entries each test could not judge, for the tests that have any."""
    return {test_id: left for test_id, (_, left, _) in _judged(df).items() if len(left)}


def coverage(df: pd.DataFrame, only: list[str] | None = None) -> list[Coverage]:
    """What each registered test (or just ``only``) could judge, in order."""
    judged, entries = _judged(df), int(df["entry_id"].nunique())
    out = []
    for test_id in only or list(REGISTRY):
        scope, left, reasons = judged.get(test_id, (entries, (), ()))
        out.append(Coverage(test_id, scope, len(left), reasons))
    return out


def gaps(df: pd.DataFrame, only: list[str] | None = None) -> list[Coverage]:
    """The tests that did not run, or ran on some entries only: what every surface has to say
    beside the flags, because a test that judged nothing raises nothing."""
    return [c for c in coverage(df, only) if c.left_out]


def run_all(
    df: pd.DataFrame, only: list[str] | None = None, controls: Controls | None = None
) -> pd.DataFrame:
    """Run every registered test (or just `only`) and stack the flags.

    ``controls`` are the company's approver list and approval limit, which JET-12
    and JET-06 read; None is the synthetic company's (``DEFAULT_CONTROLS``).

    An entry a test cannot judge, because what it turns on was not recorded, raises no flag
    from it: ``gaps`` says which tests those are, and has to be shown beside the flags.
    """
    controls = DEFAULT_CONTROLS if controls is None else controls
    settings: dict[str, dict[str, Any]] = {
        "JET-06": {"threshold": controls.approval_limit},
        "JET-12": {"approvers": controls.manual_entry_approvers},
    }
    selected = only or list(REGISTRY)
    left_out = unjudged(df)
    frames = []
    for test_id in selected:
        if test_id not in REGISTRY:
            raise KeyError(f"unknown test id: {test_id}")
        _, fn = REGISTRY[test_id]
        frame = fn(df, **settings.get(test_id, {}))
        if test_id in left_out:
            frame = frame[~frame["entry_id"].isin(left_out[test_id])]
        frames.append(frame)
    if not frames:
        return _flags([])
    return pd.concat(frames, ignore_index=True)


def score_entries(df: pd.DataFrame, flags: pd.DataFrame) -> pd.DataFrame:
    """Roll flags up into one risk-scored row per entry.

    The score is a severity-weighted sum over the flags raised. A test that flags
    two lines of one entry (JET-09 and JET-11 judge lines) counts twice, while
    ``n_flags`` counts the distinct tests. It is
    deliberately simple and readable: a reviewer can reconstruct it by hand,
    which matters more at this tier than squeezing out accuracy. The ML layer
    in week 2 contributes a second, separate score rather than muddying this
    one.
    """
    e = entry_level(df)
    if flags.empty:
        e["risk_score"] = 0.0
        e["n_flags"] = 0
        e["tests_fired"] = ""
        e["reasons"] = ""
        return e.sort_values("entry_id").reset_index(drop=True)

    weights = flags["severity"].map(SEVERITY_WEIGHT).fillna(1.0)
    scored = flags.assign(weight=weights)

    agg = scored.groupby("entry_id").agg(
        risk_score=("weight", "sum"),
        n_flags=("test_id", "nunique"),
        tests_fired=("test_id", lambda s: ", ".join(sorted(set(s)))),
        reasons=("reason", lambda s: " | ".join(s)),
    ).reset_index()

    out = e.merge(agg, on="entry_id", how="left")
    out["risk_score"] = out["risk_score"].fillna(0.0)
    out["n_flags"] = out["n_flags"].fillna(0).astype(int)
    out["tests_fired"] = out["tests_fired"].fillna("")
    out["reasons"] = out["reasons"].fillna("")
    # Entries tied on score and amount go by id, as the context layer's cuts already do: `test`
    # prints the top of this order, and the default ledger ties at its tenth row.
    return out.sort_values(["risk_score", "entry_amount", "entry_id"],
                           ascending=[False, False, True]).reset_index(drop=True)
