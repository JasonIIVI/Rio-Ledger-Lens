import numpy as np
import pandas as pd
import pytest

from ledgerlens.features import FEATURE_COLUMNS, build_features
from ledgerlens.ingest import prepare


def test_shape_and_columns(ledger):
    X = build_features(ledger)
    assert list(X.columns) == list(FEATURE_COLUMNS)
    assert len(X) == ledger["entry_id"].nunique()
    assert X.index.name == "entry_id"


def test_no_nulls_or_infinities(ledger):
    X = build_features(ledger)
    assert not X.isna().any().any()
    assert np.isfinite(X.to_numpy()).all()


def test_all_numeric(ledger):
    X = build_features(ledger)
    assert all(np.issubdtype(dt, np.number) for dt in X.dtypes)


def test_no_feature_directly_encodes_a_rule(ledger):
    """The tiers must stay independent.

    If a feature said 'is a weekend' the model would just relearn JET-02, and
    the disagreement between tiers - the whole point of having two - would
    become meaningless.
    """
    X = build_features(ledger)
    forbidden = {"is_weekend", "is_holiday", "entered_dow", "entered_hour"}
    assert forbidden.isdisjoint(set(X.columns))


def test_cyclical_encoding_wraps(ledger):
    X = build_features(ledger)
    for col in ("hour_sin", "hour_cos", "dow_sin", "dow_cos"):
        assert X[col].between(-1, 1).all()


def test_dow_features_are_the_weekday_encoded(ledger):
    """dow_sin and dow_cos put the entry's weekday (Monday 0, from its first line's entered_at)
    on the unit circle. They are the model's only view of the day, so their values must not
    move: this pins them to datetime.weekday, not to the pandas accessor that computes them."""
    from ledgerlens.ingest import entry_level

    X = build_features(ledger)
    weekday = entry_level(ledger).set_index("entry_id")["entered_at"].map(lambda t: t.weekday())
    radians = 2 * np.pi * weekday.reindex(X.index).to_numpy() / 7
    assert np.allclose(X["dow_sin"].to_numpy(), np.sin(radians), rtol=0, atol=1e-12)
    assert np.allclose(X["dow_cos"].to_numpy(), np.cos(radians), rtol=0, atol=1e-12)


def test_deterministic(ledger):
    a = build_features(ledger)
    b = build_features(ledger)
    assert a.equals(b)


def test_frequency_features_are_proportions(ledger):
    X = build_features(ledger)
    for col in ("account_pair_freq", "user_freq", "source_freq"):
        assert X[col].between(0, 1).all()


def _ledger(lines):
    """A tiny prepared ledger from (entry id, line number, account, debit, credit) rows."""
    return prepare(pd.DataFrame([{
        "entry_id": entry_id, "line_no": line_no,
        "posting_date": pd.Timestamp("2024-03-15"),
        "entered_at": pd.Timestamp("2024-03-15 10:00"),
        "fiscal_year": 2024, "period": 3,
        "account_code": account, "account_name": "Account " + account,
        "account_type": "Asset", "description": "line", "debit": debit,
        "credit": credit, "source": "Manual", "created_by": "u1",
    } for entry_id, line_no, account, debit, credit in lines]))


def _two_line_entries(rows):
    """(entry id, debit account, credit account, amount) rows as two lines each, the debit
    line first."""
    return [line for entry_id, debit_account, credit_account, amount in rows
            for line in ((entry_id, 1, debit_account, amount, 0.0),
                         (entry_id, 2, credit_account, 0.0, amount))]


def test_the_entry_account_is_the_first_of_its_largest_lines(ledger):
    """Nearly every entry in the default ledger is two lines of equal amount, so "the largest
    line's account" is a tie. It goes to the first line of the entry, and only the line
    numbers say which that is.
    (The default sort is not stable: left to it, which line came first differed between a Mac
    and the x86-64 Linux runners, and the README's model-tier figures moved with it.)"""
    rows = [("E1", "1000", "2000", 100.0),
            ("E2", "1000", "9000", 10.0), ("E3", "1000", "9000", 1000.0),
            ("E4", "9000", "2000", 10000.0), ("E5", "9000", "2000", 100000.0)]
    # account 1000's log amounts are 1, 2, 3 (median 2, MAD 1); account 2000's are 2, 4, 5
    # (median 4, MAD 1). E1 is 100, log 2: a z of 0 under 1000 and of -1.349 under 2000.
    tiny = _ledger(_two_line_entries(rows))
    assert build_features(tiny).loc["E1", "amount_z_in_account"] == pytest.approx(0.0)
    swapped = tiny.copy()
    is_e1 = swapped["entry_id"] == "E1"
    swapped.loc[is_e1, "line_no"] = swapped.loc[is_e1, "line_no"].to_numpy()[::-1]
    z = build_features(swapped).loc["E1", "amount_z_in_account"]
    assert z == pytest.approx(0.6745 * (2 - 4) / 1)
    # the amount decides before the line number does: E6's largest line is its third, in
    # account 2000 (log amounts 1, 2, 4, 5: median 3, MAD 1.5, so its 100 is a z of
    # -0.450), and its first line is in an account seen nowhere else (no spread: a z of 0)
    split = _ledger([("E6", 1, "7000", 40.0, 0.0), ("E6", 2, "8000", 60.0, 0.0),
                     ("E6", 3, "2000", 0.0, 100.0)]
                    + _two_line_entries([("G1", "1000", "2000", 10.0),
                                         ("G2", "1000", "2000", 10000.0),
                                         ("G3", "1000", "2000", 100000.0)]))
    z = build_features(split).loc["E6", "amount_z_in_account"]
    assert z == pytest.approx(0.6745 * (2 - 3) / 1.5)
    # and the order the rows arrive in changes nothing, on the real ledger either (its line
    # numbers are unique within an entry; where they are not, the file's order decides)
    forward = build_features(ledger)["amount_z_in_account"]
    backward = build_features(ledger.iloc[::-1])["amount_z_in_account"]
    pd.testing.assert_series_equal(backward.sort_index(), forward.sort_index())


def _entropy_of(amount):
    """The digit entropy as it is defined: Shannon entropy, in bits, of an amount's digits."""
    digits = [c for c in f"{abs(amount):.2f}" if c.isdigit()]
    if not digits:
        return 0.0
    share = pd.Series(digits).value_counts(normalize=True)
    return float(-(share * np.log2(share)).sum())


def test_digit_entropy_is_each_amounts_own_entropy_to_the_last_bit():
    """The entropy is worked out once for each pattern of digit counts and looked up after
    that. Every amount must still get exactly what its own digits give, to the last bit of
    the float: the model reads this column, and a difference in the last place can move a
    score. Amounts that share a pattern with other digits (5,555.00 and 7,777.00), share a
    length but not a pattern (1,111.11 and 1,234.56), or have no digits at all are here."""
    from ledgerlens.features import _digit_entropy

    amounts = pd.Series([
        5555.00, 7777.00, 5500.55, 1111.11, 1234.56, 6543.21, 1122.33, 9.99, 0.00, -0.0, 100000.00,
        -5555.00, 0.004, 0.005, 1234567890.12, 99999999999.99, 1e15, 0.1 + 0.2, 12.3, 123.456,
        float("nan"), float("inf"), float("-inf"), 1.0, 10.0, 100.0, 1000.0, 7.0, 77.0, 777.77,
    ])
    got = _digit_entropy(amounts).to_numpy(dtype="float64")
    want = np.array([_entropy_of(a) for a in amounts], dtype="float64")
    assert np.array_equal(got.view(np.int64), want.view(np.int64))
    assert got[0] == got[1] == got[2] != got[3]  # one pattern, three amounts; another pattern
    assert got[3] < got[4] and got[4] == got[5]  # six distinct digits carry more than one repeated
    assert got[20] == got[21] == got[22] == 0.0  # no digits: nothing to measure


def test_digit_entropy_asks_pandas_once_for_each_pattern_not_once_for_each_amount(monkeypatch):
    """One pandas call for every amount made this the slowest step of the model tier: nearly
    half of `score`'s time on a ledger of 100,000 entries. The patterns are few (37 on that
    ledger), so the calls must be too. Counted, not timed."""
    from ledgerlens.features import _digit_entropy

    calls = []
    real = pd.Series.value_counts

    def counted(self, *args, **kwargs):
        calls.append(len(self))
        return real(self, *args, **kwargs)

    monkeypatch.setattr(pd.Series, "value_counts", counted)
    amounts = pd.Series([round(1000 + 0.37 * i, 2) for i in range(3000)])
    result = _digit_entropy(amounts)
    assert len(result) == 3000 and result.nunique() == len(calls)  # one call for each distinct pattern
    assert len(calls) < 60


# --- entries of more than two lines ------------------------------------------------

def test_pair_and_size_features_equal_todays_on_two_line_ledgers(two_line_ledgers, set_reading):
    """On a two-line entry its rarest pair is its one pair, its rarest account on each side its
    one account, and its largest line its amount, so the four columns must be what they were,
    bit for bit: the model is fitted on them, and a difference in the last place can move a
    score. The measured held-out ledger holds an entry whose credit line is negative, so that
    line's absolute amount is larger than the entry's: it is sized at the entry's amount."""
    for name, lines in two_line_ledgers.items():
        got = build_features(lines)[set_reading.columns]
        pd.testing.assert_frame_equal(got, set_reading.pair_and_size(lines), check_exact=True, obj=name)


def _entry(entry_id, *lines):
    """(account, debit, credit) lines of one entry, numbered in order."""
    return [(entry_id, n, account, debit, credit) for n, (account, debit, credit) in enumerate(lines, start=1)]


def test_a_multi_line_entry_is_sized_by_its_largest_line(set_reading):
    """A payroll run's total is far larger than any line of it, and its account's baseline is a
    baseline of lines: compared with it, the total made a routine run look large. The entry is
    sized by its largest line, the line whose account it is measured in: not its first line, not
    the mean of its lines, not its total."""
    # the run's lines differ: its largest, 300 to 6000, is its third; its first is 50, the mean
    # of its eight lines 100, its total 400. Account 6000's log amounts are log 30, log 300 and
    # log 3,000 from three two-line entries and log 300 from the run (median log 300, MAD ~0.5).
    run = _entry("RUN", ("6010", 50.0, 0.0), ("6020", 30.0, 0.0), ("6000", 300.0, 0.0),
                 ("6030", 20.0, 0.0), ("2100", 0.0, 150.0), ("2110", 0.0, 100.0),
                 ("2120", 0.0, 100.0), ("2130", 0.0, 50.0))
    tiny = _ledger(run + _two_line_entries([("G1", "6000", "1000", 30.0), ("G2", "6000", "1000", 300.0),
                                            ("G3", "6000", "1000", 3000.0)]))
    z = build_features(tiny).loc["RUN", "amount_z_in_account"]
    assert z == 0.0  # log 300 against a median of log 300
    spread = min(np.log10(3000) - np.log10(300), np.log10(300) - np.log10(30)) / 2  # the MAD
    for amount in (50.0, 100.0, 400.0):  # its first line, its mean line, its total
        assert 0.6745 * (np.log10(amount) - np.log10(300)) / spread != pytest.approx(0.0, abs=0.1)
    old = set_reading.pair_and_size(tiny).loc["RUN", "amount_z_in_account"]
    assert old == pytest.approx(0.6745 * (np.log10(400) - np.log10(300)) / spread)  # the total


def _z_of(amount, logged):
    """The robust z of a log amount against a baseline of four log amounts."""
    logged = sorted(logged)
    median = (logged[1] + logged[2]) / 2
    spread = sorted(abs(v - median) for v in logged)
    return 0.6745 * (np.log10(amount) - median) / ((spread[1] + spread[2]) / 2)


def test_a_line_larger_than_its_entry_is_sized_at_the_entry(set_reading):
    """A negative debit or credit can make a line's absolute amount larger than the entry it is
    in. Here TWO's 150 credit outweighs its side's total, 100, because another credit there is
    -50: a line is never sized above its entry, so TWO is sized at 100, as it was, in the
    account of its largest line. The measured held-out ledger's JE-2025-005094 (NEG here)
    debits 164.46 and credits -318.14: with no credit line it is one-sided, and keeps its
    amount as every one-sided entry does."""
    baseline = _two_line_entries([(f"G{n}", "6000", "2000", amount)
                                  for n, amount in enumerate((10.0, 100.0, 1000.0))])
    rows = (_entry("TWO", ("6900", 100.0, 0.0), ("2000", 0.0, 150.0), ("2100", 0.0, -50.0))
            + _entry("NEG", ("6900", 164.46, 0.0), ("2000", 0.0, -318.14)) + baseline)
    tiny = _ledger(rows)
    got, old = build_features(tiny), set_reading.pair_and_size(tiny)
    for entry_id in ("TWO", "NEG"):  # each in account 2000, its largest line's
        assert got.loc[entry_id, "amount_z_in_account"] == old.loc[entry_id, "amount_z_in_account"]
    alone = _ledger(rows[:3] + baseline)  # TWO without NEG: a baseline of four
    assert build_features(alone).loc["TWO", "amount_z_in_account"] == pytest.approx(
        _z_of(100.0, [1.0, 2.0, 3.0, np.log10(150.0)]))


def test_an_entry_of_one_pair_is_counted_with_the_longer_entries_holding_it(set_reading):
    """The model reads a pair and an account as JET-08 counts a pair: by every entry holding it,
    longer entries included. SALE, two lines, debits 1200 and credits 4000; ten invoices of three
    lines hold the same pair (and 1200>2300), and four cash sales of two lines credit 4000 too.
    Its pair is held by eleven of the fifteen entries, its debit account by eleven and its credit
    account by all fifteen; counted by its strings, as before, the pair was seen once and 4000
    alone on the credit side five times. A share is a count divided by a number of entries."""
    invoices = [(f"INV{n}", ("1200", 107.0, 0.0), ("4000", 0.0, 100.0), ("2300", 0.0, 7.0))
                for n in range(10)]
    rows = (_two_line_entries([("SALE", "1200", "4000", 50.0)]
                              + [(f"CASH{n}", "1000", "4000", 20.0 + n) for n in range(4)])
            + [line for entry_id, *lines in invoices for line in _entry(entry_id, *lines)])
    tiny = _ledger(rows)
    X, old = build_features(tiny), set_reading.pair_and_size(tiny)
    n = 15
    assert (X.loc["SALE", "account_pair_freq"], old.loc["SALE", "account_pair_freq"]) == (11 / n, 1 / n)
    assert X.loc["SALE", "debit_account_freq"] == old.loc["SALE", "debit_account_freq"] == 11 / n
    assert (X.loc["SALE", "credit_account_freq"], old.loc["SALE", "credit_account_freq"]) == (15 / n, 5 / n)
    # the cash sales' pair only they hold, as before; their credit account is held by all fifteen
    assert X.loc["CASH0", "account_pair_freq"] == old.loc["CASH0", "account_pair_freq"] == 4 / n
    assert (X.loc["CASH0", "credit_account_freq"], old.loc["CASH0", "credit_account_freq"]) == (15 / n, 5 / n)
    assert X.loc["SALE", "amount_z_in_account"] == old.loc["SALE", "amount_z_in_account"]  # sized as it was


def test_a_multi_line_entry_is_read_by_its_rarest_pair_and_accounts(set_reading):
    """Each debit account an entry of more than two lines touches against each credit account
    is a pair. Its pair frequency is the share of entries holding its rarest pair, and each
    side's the share of entries holding its rarest account there, where every other entry counts
    once, by its string. Each share is a count divided by a number of entries, to the last bit
    (5/12 is not 5 x 1/12 in a float). A two-line entry, one pair and one account on each side,
    is counted the same way, by every entry holding them, ALLOC included. An entry with one side
    only (a side with no account: the share of entries with none there) and one of no debit and
    no credit, which holds no pair at all and scores 0, keep the reading they had."""
    rows = (_two_line_entries([(f"A{n}", "6000", "1300", 100.0) for n in range(5)]
                              + [(f"B{n}", "6100", "1300", 100.0) for n in range(4)])
            + _entry("ALLOC", ("1300", 0.0, 600.0), ("6000", 300.0, 0.0), ("6100", 300.0, 0.0))
            + _entry("ONLY", ("6000", 50.0, 0.0), ("6100", 50.0, 0.0))
            + _entry("ZERO", ("6000", 0.0, 0.0), ("1300", 0.0, 0.0)))
    tiny = _ledger(rows)
    X, old = build_features(tiny), set_reading.pair_and_size(tiny)
    entries, holding_a_pair = 12, 11
    # ALLOC holds 6000>1300 (six entries: the five A, as their strings, and itself) and 6100>1300
    # (five). The shares are of the eleven entries that hold a pair, as before. Its whole string,
    # "6000|6100>1300", is held by it alone.
    assert (X.loc["ALLOC", "account_pair_freq"], old.loc["ALLOC", "account_pair_freq"]) == (
        5 / holding_a_pair, 1 / holding_a_pair)
    # debits: 6000 in six entries, 6100 in five; ONLY counts once, as "6000|6100", which the set
    # reading shares between the two
    assert (X.loc["ALLOC", "debit_account_freq"], old.loc["ALLOC", "debit_account_freq"]) == (
        5 / entries, 2 / entries)
    # credits: 1300 in ten entries
    assert X.loc["ALLOC", "credit_account_freq"] == 10 / entries
    for entry_id in ("ONLY", "ZERO"):  # one side only, and no side: as before
        for column in ("account_pair_freq", "debit_account_freq", "credit_account_freq"):
            assert X.loc[entry_id, column] == old.loc[entry_id, column], (entry_id, column)
    # which, for the record: ONLY's pair is its string, held by it alone, and ZERO holds none;
    # ONLY's set of debit accounts is ALLOC's too, and ZERO alone has no debit
    assert [X.loc[e, "account_pair_freq"] for e in ("ONLY", "ZERO")] == [1 / holding_a_pair, 0.0]
    assert [X.loc[e, "debit_account_freq"] for e in ("ONLY", "ZERO")] == [2 / entries, 1 / entries]
    assert [X.loc[e, "credit_account_freq"] for e in ("ONLY", "ZERO")] == [2 / entries, 2 / entries]
    # the two-line entries are counted with ALLOC: 6000>1300 and 6000 by six, 6100>1300 and 6100
    # by five, 1300 by ten; by their strings ALLOC's whole sets were another, so one fewer
    for entry_id, held_pair, held_debit in (("A0", 6, 6), ("B0", 5, 5)):
        assert (X.loc[entry_id, "account_pair_freq"], old.loc[entry_id, "account_pair_freq"]) == (
            held_pair / holding_a_pair, (held_pair - 1) / holding_a_pair)
        assert (X.loc[entry_id, "debit_account_freq"], old.loc[entry_id, "debit_account_freq"]) == (
            held_debit / entries, (held_debit - 1) / entries)
        assert X.loc[entry_id, "credit_account_freq"] == old.loc[entry_id, "credit_account_freq"] == 10 / entries
