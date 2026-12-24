"""Turn journal entries into a numeric feature matrix for the model tier.

The rule tier asks specific questions. This asks a vaguer one: how unusual is
this entry compared with everything else in the population? To answer that,
every entry has to become a row of numbers.

Two rules shaped what is in here:

1. **No feature may encode a rule's answer.** If a column said "posted on a
   weekend", the model would simply relearn JET-02 and the two tiers would
   stop being independent. Day-of-week is encoded cyclically instead, so the
   model can discover that weekends are unusual without being told.
2. **Frequency, not identity.** Account codes and user ids are categorical
   with no meaningful order. What matters is how *common* a value is, so they
   become frequency encodings.
"""

from __future__ import annotations

from collections import Counter

import numpy as np
import pandas as pd

from .ingest import entry_level, first_lines, known_values
from .jets import _entry_account_pairs, _entry_pairs, _one_account, _stacked
from .schema import UNKNOWN

#: Column order is fixed so a fitted model always sees the same matrix.
FEATURE_COLUMNS = (
    "log_amount",
    "n_lines",
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
    "days_to_period_end",
    "posting_lag_days",
    "account_pair_freq",
    "user_freq",
    "source_freq",
    "debit_account_freq",
    "credit_account_freq",
    "amount_z_in_account",
    "round_1000_remainder",
    "digit_entropy",
)


#: The features built from a value a source system may not record, by that value.
_BUILT_FROM = {
    "hour": ("hour_sin", "hour_cos"),
    "day": ("dow_sin", "dow_cos", "posting_lag_days"),
    "user": ("user_freq",),
    "source": ("source_freq",),
}


def _recorded(df: pd.DataFrame) -> pd.DataFrame:
    """For each entry, in ``entry_level``'s order, whether each value above was recorded."""
    first = first_lines(df).sort_index(kind="stable")
    known = known_values(first)
    # A source the tests do not read is still one somebody recorded, and how common it is says
    # as much as it does for any other. Only the word for "not known" is nobody's.
    return known.assign(source=first["source"].ne(UNKNOWN).fillna(False).astype(bool))


def unrecorded_features(df: pd.DataFrame) -> dict[str, int]:
    """The features some entries have no value for, with how many entries that is."""
    known = _recorded(df)
    return {column: int((~known[value]).sum())
            for value, columns in _BUILT_FROM.items() for column in columns
            if not known[value].all()}


def _freq_encode(series: pd.Series) -> pd.Series:
    """Map each value to how often it occurs, as a proportion of the whole."""
    counts = series.value_counts(normalize=True)
    return series.map(counts).astype(float).fillna(0.0)


def _rarest(held: pd.DataFrame, column: str) -> pd.Series:
    """For each entry, how many entries hold the rarest of its values of ``column``.

    ``held`` has one row per entry and value: an entry read by its pairs a row for each of
    its pairs or accounts, every other entry one row, its string.
    """
    counts = held[column].value_counts()
    return held[column].map(counts).astype("int64").groupby(held["entry_id"]).min()


def _cyclical(values: pd.Series, period: int) -> tuple[pd.Series, pd.Series]:
    """Encode a cyclical quantity so that 23:00 and 00:00 are neighbours."""
    radians = 2 * np.pi * values.astype(float) / period
    return np.sin(radians), np.cos(radians)


def _digit_entropy(amounts: pd.Series) -> pd.Series:
    """Shannon entropy of the digits in each amount.

    Invented numbers are often unnaturally repetitive (5,555.00) or unnaturally
    flat. This gives the model a handle on that without hardcoding what a
    suspicious amount looks like.
    """
    # The entropy depends only on how often each digit occurs, not on which digits they are:
    # the proportions, largest first, are the same array for 5,555.00 and 7,777.00. So it is
    # worked out once for each such pattern, by the arithmetic it always was. A pandas call
    # for every amount made this the slowest step of the model tier (nearly half of
    # `score`'s time on 100,000 entries).
    known: dict[tuple[int, ...], float] = {}

    def entropy(value: float) -> float:
        digits = [c for c in f"{abs(value):.2f}" if c.isdigit()]
        if not digits:
            return 0.0
        pattern = tuple(sorted(Counter(digits).values(), reverse=True))
        if pattern not in known:
            counts = pd.Series(digits).value_counts(normalize=True)
            known[pattern] = float(-(counts * np.log2(counts)).sum())
        return known[pattern]

    return amounts.map(entropy)


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """Build the entry-level feature matrix.

    Returns a frame indexed by ``entry_id`` with exactly ``FEATURE_COLUMNS``.
    """
    entries = entry_level(df)

    ids = entries["entry_id"]
    n_entries = len(entries)

    # --- per-entry account structure -------------------------------------
    # An entry of more than two lines is read by its pairs, each account it debits against
    # each it credits, as JET-08 reads it, and by each account on either side: an entry's whole
    # set of accounts as one string made every payroll run and allocation a combination seen
    # once. Each such frequency is the share of entries holding the entry's rarest pair or
    # account, counting each entry not read by pairs once, by its string.
    #
    # Every other entry (two lines or fewer, lines on one side only, or a line carrying both a
    # debit and a credit: ``_entry_account_pairs`` says which) keeps its sides and its pair as
    # strings. A side of one account is that account, and a pair of two such sides that pair,
    # so they are counted as JET-08 counts them, by every entry holding them, longer entries
    # included. Only a side of several accounts or none, and the pair of such an entry, is
    # frequency-encoded as it was, by the entries with the same string. On a ledger of
    # two-line entries the two counts are the same, so the values are what they were to the
    # last bit (the same integers, divided by the same number of entries).
    sides = _entry_pairs(df)
    pairs = _entry_account_pairs(df, sides).drop_duplicates(["entry_id", "pair"])
    paired = pairs.loc[pairs["by_pairs"], "entry_id"].unique()
    by_pairs = ids.isin(paired).to_numpy()
    one = {side: ids.isin(_one_account(df, side)).to_numpy() for side in ("debit", "credit")}
    sides = sides.set_index("entry_id")
    # A share is a count of entries divided by a number of entries, the division
    # value_counts(normalize=True) makes. The pair's is of the entries that hold one (an entry
    # of no debit and no credit holds none), as the encoding of the pair string's was.
    rarest_pair = _rarest(pairs, "pair").reindex(ids).to_numpy(dtype=float) / len(sides)
    pair_freq = np.where(by_pairs | (one["debit"] & one["credit"]), rarest_pair,
                         _freq_encode(sides["pair"].reindex(ids)).to_numpy(dtype=float))
    side_freq: dict[str, np.ndarray] = {}
    for side in ("debit", "credit"):
        as_sets = sides[f"{side}_accounts"]
        held = (df.loc[(df[side] > 0) & df["entry_id"].isin(paired), ["entry_id", "account_code"]]
                .drop_duplicates().rename(columns={"account_code": "value"}))
        others = as_sets[as_sets.notna() & ~as_sets.index.isin(paired)]
        held = _stacked(held, others.rename("value").reset_index())
        rarest = _rarest(held, "value").reindex(ids).to_numpy(dtype=float) / n_entries
        before = _freq_encode(as_sets.reindex(ids).fillna("")).to_numpy(dtype=float)
        side_freq[side] = np.where(by_pairs | one[side], rarest, before)

    # --- amount relative to the account it landed in ----------------------
    # Robust z-score in log space, matching JET-11's reasoning: transaction
    # values are lognormal, so raw dollars would make every large-but-normal
    # entry look extreme.
    line_amounts = df[df["abs_amount"] > 0].copy()
    line_amounts["log_amount"] = np.log10(line_amounts["abs_amount"])
    stats = line_amounts.groupby("account_code")["log_amount"].agg(["median", "count"])
    mad = (
        line_amounts.assign(
            dev=(line_amounts["log_amount"]
                 - line_amounts["account_code"].map(stats["median"])).abs()
        )
        .groupby("account_code")["dev"].median()
    )
    # The entry's account is its largest line's. A balanced two-line entry has
    # two largest lines (nearly every entry the generator makes is one), and the
    # tie goes to the entry's first line. The sort has to say so: a one-key sort
    # is not stable, and which line it put first differed between a Mac and the
    # x86-64 Linux runners, which moved the model-tier figures between a
    # developer's machine and CI.
    per_entry_account = (
        df.sort_values(["abs_amount", "line_no"], ascending=[False, True])
        .groupby("entry_id")
        .first()
    )
    entry_account = per_entry_account["account_code"]
    # An entry read by its pairs is sized by that same line, not by its total: the baseline is
    # one of lines, and a payroll run's total is far larger than any line of it. The line is
    # capped at the entry's amount, because a negative debit or credit can make a line larger
    # than its entry: an entry that debits 100 and credits 150 and -50 has a line of 150 on a
    # side whose total is 100.
    entry_amount = entries.set_index("entry_id")["entry_amount"]
    largest_line = per_entry_account["abs_amount"].clip(upper=entry_amount)
    # Every other entry is sized at its amount, as it was.
    size = largest_line.where(largest_line.index.isin(paired), entry_amount)
    entry_log_amount = np.log10(size.clip(lower=0.01))

    med = entry_account.map(stats["median"])
    dev = entry_account.map(mad).replace(0, np.nan)
    amount_z = (0.6745 * (entry_log_amount - med) / dev).fillna(0.0)

    # --- assemble ---------------------------------------------------------
    out = pd.DataFrame(index=entries["entry_id"])
    out.index.name = "entry_id"

    out["log_amount"] = np.log10(entries["entry_amount"].clip(lower=0.01)).values
    out["n_lines"] = entries["n_lines"].astype(float).values

    hour_sin, hour_cos = _cyclical(entries["entered_hour"], 24)
    out["hour_sin"] = hour_sin.values
    out["hour_cos"] = hour_cos.values

    dow = entries["entered_at"].dt.day_of_week
    dow_sin, dow_cos = _cyclical(dow, 7)
    out["dow_sin"] = dow_sin.values
    out["dow_cos"] = dow_cos.values

    month_end = entries["posting_date"] + pd.offsets.MonthEnd(0)
    out["days_to_period_end"] = (month_end - entries["posting_date"]).dt.days.astype(float).values

    lag = (entries["posting_date"].dt.normalize() - entries["entered_at"].dt.normalize()).dt.days
    out["posting_lag_days"] = lag.astype(float).values

    out["account_pair_freq"] = pair_freq
    out["user_freq"] = _freq_encode(entries["created_by"]).values
    out["source_freq"] = _freq_encode(entries["source"]).values
    out["debit_account_freq"] = side_freq["debit"]
    out["credit_account_freq"] = side_freq["credit"]

    out["amount_z_in_account"] = amount_z.reindex(out.index).fillna(0.0).values
    out["round_1000_remainder"] = (entries["entry_amount"] % 1000).values
    out["digit_entropy"] = _digit_entropy(entries["entry_amount"]).values

    # Where the value was not recorded, its feature stands at the middle of the entries that have
    # one (0 where none has): no entry is unusual for a time or a user nobody wrote down.
    known = _recorded(df).reindex(out.index)
    for value, columns in _BUILT_FROM.items():
        if not known[value].all():
            for column in columns:
                have = out.loc[known[value], column]
                out[column] = out[column].where(known[value], have.median() if len(have) else 0.0)

    return out[list(FEATURE_COLUMNS)].astype(float)
