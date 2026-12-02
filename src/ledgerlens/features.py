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

from .ingest import entry_level
from .jets import _entry_account_pairs, _entry_pairs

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


def _freq_encode(series: pd.Series) -> pd.Series:
    """Map each value to how often it occurs, as a proportion of the whole."""
    counts = series.value_counts(normalize=True)
    return series.map(counts).astype(float).fillna(0.0)


def _rarest(held: pd.DataFrame, column: str) -> pd.Series:
    """For each entry, how many entries hold the rarest of its values of ``column``.

    ``held`` has one row per entry and value. On a two-line entry each side has one
    value and the entry one pair, so this is the count of entries with that value, which
    is what a frequency encoding of the entry's own value counted.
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
    # An entry is read by its pairs, each account it debits against each it credits, as
    # JET-08 reads it, and by each account on either side: an entry's whole set of accounts
    # as one string made every payroll run and allocation a combination seen once. Each
    # frequency is the share of entries holding the entry's rarest pair or account. A share
    # is a count of entries divided by a number of entries, as value_counts(normalize=True)
    # divided them, so a two-line entry's values are what they were to the last bit.
    #
    # An entry with lines on one side only has no pair, and keeps the reading it had in full:
    # its pair, as JET-08 reads it, is that side's accounts as one string, and each side's
    # frequency is the share of entries whose accounts there are the same set (with none
    # there, for the side it lacks). Where another entry's rarest account is counted, it
    # counts once, by that string: so a two-line entry of two debit lines, which an extract
    # can hold, moves no other entry's count.
    sides = _entry_pairs(df).set_index("entry_id")
    two_sided = sides.index[sides["debit_accounts"].notna() & sides["credit_accounts"].notna()]
    is_two_sided = ids.isin(two_sided).to_numpy()
    pairs = _entry_account_pairs(df).drop_duplicates(["entry_id", "pair"])
    rarest_pair = _rarest(pairs, "pair")
    # of the entries that hold a pair (an entry of no debit and no credit holds none and
    # scores 0), as the encoding of the pair string left such an entry out
    pair_freq = (rarest_pair.reindex(ids) / len(rarest_pair)).fillna(0.0)
    side_freq: dict[str, np.ndarray] = {}
    for side in ("debit", "credit"):
        as_sets = sides[f"{side}_accounts"]
        held = (df.loc[(df[side] > 0) & df["entry_id"].isin(two_sided), ["entry_id", "account_code"]]
                .drop_duplicates().rename(columns={"account_code": "value"}))
        one_sided = as_sets[as_sets.notna() & ~as_sets.index.isin(two_sided)]
        if len(one_sided):
            held = pd.concat([held, one_sided.rename("value").reset_index()], ignore_index=True)
        rarest = _rarest(held, "value").reindex(ids).to_numpy(dtype=float) / n_entries
        before = _freq_encode(as_sets.reindex(ids).fillna("")).to_numpy(dtype=float)
        side_freq[side] = np.where(is_two_sided, rarest, before)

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
    # The entry is sized by that same line, not by its total: the baseline is one of lines, and
    # a payroll run's total is far larger than any line of it. A balanced two-line entry's
    # largest line is its total.
    entry_amount = entries.set_index("entry_id")["entry_amount"]
    # Capped at the entry's amount, because a negative debit or credit can make a line larger
    # than its entry: a line can exceed its side's total when another line on that side is
    # negative, and a negative line's absolute amount can exceed the entry's. The measured
    # held-out ledger's JE-2025-005094 debits 164.46 and credits -318.14, so its largest line
    # (318.14) is not its amount (164.46). Capped, no two-line entry moves.
    largest_line = per_entry_account["abs_amount"].clip(upper=entry_amount)
    # An entry with lines on one side only keeps its amount, as it had: a two-line entry of two
    # debit lines is sized by both. (JE-2025-005094, whose only credit is negative, is one.)
    size = largest_line.where(largest_line.index.isin(two_sided), entry_amount)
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

    out["account_pair_freq"] = pair_freq.to_numpy(dtype=float)
    out["user_freq"] = _freq_encode(entries["created_by"]).values
    out["source_freq"] = _freq_encode(entries["source"]).values
    out["debit_account_freq"] = side_freq["debit"]
    out["credit_account_freq"] = side_freq["credit"]

    out["amount_z_in_account"] = amount_z.reindex(out.index).fillna(0.0).values
    out["round_1000_remainder"] = (entries["entry_amount"] % 1000).values
    out["digit_entropy"] = _digit_entropy(entries["entry_amount"]).values

    return out[list(FEATURE_COLUMNS)].astype(float)
