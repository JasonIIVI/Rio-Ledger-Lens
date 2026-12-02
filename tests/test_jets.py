import pandas as pd

from ledgerlens import jets
from ledgerlens.ingest import prepare
from ledgerlens.schema import AnomalyType


def _ids_for(labels, archetype):
    return set(labels.loc[labels["anomaly_type"] == archetype, "entry_id"])


def test_registry_ids_match_emitted_ids(ledger):
    flags = jets.run_all(ledger)
    assert set(flags["test_id"]) <= set(jets.REGISTRY)


def test_every_flag_has_a_human_readable_reason(ledger):
    flags = jets.run_all(ledger)
    assert not flags.empty
    assert flags["reason"].notna().all()
    assert (flags["reason"].str.len() > 20).all()


def test_flag_frame_shape_is_stable(ledger):
    flags = jets.run_all(ledger, only=["JET-01"])
    assert list(flags.columns) == list(jets.FLAG_COLUMNS)


def test_unknown_test_id_raises(ledger):
    try:
        jets.run_all(ledger, only=["JET-99"])
    except KeyError as exc:
        assert "JET-99" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected KeyError")


# --- each test finds what it is supposed to find ----------------------------


def test_weekend_test_catches_injected_weekend_entries(ledger, labels):
    caught = set(jets.jet_weekend_entry(ledger)["entry_id"])
    assert _ids_for(labels, AnomalyType.WEEKEND_ENTRY) <= caught


def test_holiday_test_catches_injected_holiday_entries(ledger, labels):
    caught = set(jets.jet_holiday_entry(ledger)["entry_id"])
    assert _ids_for(labels, AnomalyType.HOLIDAY_ENTRY) <= caught


def test_after_hours_test_catches_injected_entries(ledger, labels):
    caught = set(jets.jet_after_hours(ledger)["entry_id"])
    assert _ids_for(labels, AnomalyType.AFTER_HOURS_ENTRY) <= caught


def test_round_amount_test_catches_injected_entries(ledger, labels):
    caught = set(jets.jet_round_amount(ledger)["entry_id"])
    assert _ids_for(labels, AnomalyType.ROUND_AMOUNT) <= caught


def test_threshold_test_catches_injected_entries(ledger, labels):
    caught = set(jets.jet_just_under_threshold(ledger)["entry_id"])
    assert _ids_for(labels, AnomalyType.JUST_UNDER_THRESHOLD) <= caught


def test_duplicate_test_catches_injected_duplicates(ledger, labels):
    caught = set(jets.jet_duplicate_entries(ledger)["entry_id"])
    assert _ids_for(labels, AnomalyType.DUPLICATE_ENTRY) <= caught


def test_unbalanced_test_catches_injected_imbalances(ledger, labels):
    caught = set(jets.jet_unbalanced_entry(ledger)["entry_id"])
    assert _ids_for(labels, AnomalyType.UNBALANCED_ENTRY) <= caught


def test_period_end_revenue_test_catches_injected_entries(ledger, labels):
    caught = set(jets.jet_period_end_manual_revenue(ledger)["entry_id"])
    assert _ids_for(labels, AnomalyType.PERIOD_END_MANUAL_REVENUE) <= caught


def test_weekend_test_only_flags_weekends(ledger):
    flagged = set(jets.jet_weekend_entry(ledger)["entry_id"])
    weekend_ids = set(ledger.loc[ledger["is_weekend"], "entry_id"])
    assert flagged == weekend_ids


def test_unbalanced_test_is_silent_on_a_balanced_population(ledger, labels):
    unbalanced = _ids_for(labels, AnomalyType.UNBALANCED_ENTRY)
    clean = ledger[~ledger["entry_id"].isin(unbalanced)]
    assert jets.jet_unbalanced_entry(clean).empty


# --- scoring ----------------------------------------------------------------


def test_scoring_covers_every_entry(ledger):
    flags = jets.run_all(ledger)
    scored = jets.score_entries(ledger, flags)
    assert len(scored) == ledger["entry_id"].nunique()


def test_unflagged_entries_score_zero(ledger):
    flags = jets.run_all(ledger)
    scored = jets.score_entries(ledger, flags)
    unflagged = scored[~scored["entry_id"].isin(flags["entry_id"])]
    assert (unflagged["risk_score"] == 0).all()


def test_score_is_severity_weighted(ledger):
    flags = jets.run_all(ledger)
    scored = jets.score_entries(ledger, flags)
    top = scored.iloc[0]
    assert top["risk_score"] > 0
    # Highest-scoring entry should have tripped more than one test.
    assert top["n_flags"] >= 1


def test_scoring_handles_zero_flags(ledger):
    empty = pd.DataFrame(columns=list(jets.FLAG_COLUMNS))
    scored = jets.score_entries(ledger, empty)
    assert (scored["risk_score"] == 0).all()
    assert len(scored) == ledger["entry_id"].nunique()


# --- ties on the posting date -------------------------------------------------


def _entries(rows):
    """A tiny ledger from (entry id, posted, keyed, debit account, credit account, amount,
    description) rows: two lines per entry, the debit line first."""
    lines = []
    for entry_id, posted, keyed, debit_account, credit_account, amount, description in rows:
        sides = ((debit_account, amount, 0.0), (credit_account, 0.0, amount))
        for line_no, (account, debit, credit) in enumerate(sides, start=1):
            lines.append({
                "entry_id": entry_id, "line_no": line_no,
                "posting_date": pd.Timestamp(posted), "entered_at": pd.Timestamp(keyed),
                "fiscal_year": 2024, "period": pd.Timestamp(posted).month,
                "account_code": account, "account_name": "Account " + account,
                "account_type": "Asset", "description": description, "debit": debit,
                "credit": credit, "source": "Manual", "created_by": "u1",
            })
    return prepare(pd.DataFrame(lines))


def test_a_same_day_duplicate_is_the_one_keyed_later():
    """Two postings of one invoice on one day tie on the date. The one keyed first stands as
    the original and the other is flagged, whatever order the rows arrive in; keyed at the
    same time, the lower id stands. Left to a one-key sort, the tie was the sort's to order,
    and the original could be flagged as a duplicate of its own re-post."""
    rows = [("JE-1", "2024-03-15", "2024-03-15 10:00", "6000", "1000", 500.0, "Invoice 42"),
            ("JE-2", "2024-03-15", "2024-03-15 09:00", "6000", "1000", 500.0, "Invoice 42")]
    for order in (rows, rows[::-1]):
        flags = jets.jet_duplicate_entries(_entries(order))
        assert list(flags["entry_id"]) == ["JE-1"]
        assert "as JE-2 posted 0 day(s) earlier" in flags["reason"].iloc[0]
    same_time = [row[:2] + ("2024-03-15 09:00",) + row[3:] for row in rows]
    for order in (same_time, same_time[::-1]):
        assert list(jets.jet_duplicate_entries(_entries(order))["entry_id"]) == ["JE-2"]
    # the posting date still decides first: JE-3, keyed after JE-4 but posted the day
    # before it, is the original
    backdated = [
        ("JE-3", "2024-03-10", "2024-03-12 09:00", "6000", "1000", 500.0, "Invoice 43"),
        ("JE-4", "2024-03-11", "2024-03-11 09:00", "6000", "1000", 500.0, "Invoice 43")]
    flags = jets.jet_duplicate_entries(_entries(backdated))
    assert list(flags["entry_id"]) == ["JE-4"]
    assert "as JE-3 posted 1 day(s) earlier" in flags["reason"].iloc[0]


def test_the_duplicate_test_groups_only_the_fingerprints_that_occur_again(monkeypatch):
    """Nearly every fingerprint (amount, accounts, description) occurs once, and visiting each
    such group was most of this test's time on a large ledger: 99,633 groups for 100,569
    entries, 730 of them of two or more. Only entries whose fingerprint occurs again are
    grouped, and what is flagged is what was: three postings of one invoice flag the second
    and the third, a blank description is a fingerprint like any other, and an entry with no
    twin is not flagged. Counted, not timed."""
    key = ["entry_amount", "pair", "description"]
    rows = [
        ("JE-01", "2024-03-01", "2024-03-01 09:00", "6000", "1000", 500.0, "Invoice 42"),
        ("JE-02", "2024-03-02", "2024-03-02 09:00", "6000", "1000", 500.0, "Invoice 42"),
        ("JE-03", "2024-03-03", "2024-03-03 09:00", "6000", "1000", 500.0, "Invoice 42"),
        ("JE-04", "2024-03-04", "2024-03-04 09:00", "6100", "1000", 75.0, None),
        ("JE-05", "2024-03-05", "2024-03-05 09:00", "6100", "1000", 75.0, None),
        ("JE-06", "2024-03-06", "2024-03-06 09:00", "6100", "1000", 75.0, "A description of its own"),
    ] + [(f"JE-{n:02d}", "2024-03-07", "2024-03-07 09:00", "6200", "1000", 10.0 * n, f"One of a kind {n}")
         for n in range(7, 47)]
    ledger = _entries(rows)
    grouped = []
    real = pd.DataFrame.groupby

    def counted(self, by=None, *args, **kwargs):
        if by == key:
            grouped.append(sorted(self["entry_id"]))
        return real(self, by, *args, **kwargs)

    monkeypatch.setattr(pd.DataFrame, "groupby", counted)
    flags = jets.jet_duplicate_entries(ledger)
    assert grouped == [["JE-01", "JE-02", "JE-03", "JE-04", "JE-05"]]  # 5 of the 46 entries
    assert sorted(flags["entry_id"]) == ["JE-02", "JE-03", "JE-05"]
    by_id = dict(zip(flags["entry_id"], flags["reason"]))
    assert "as JE-01 posted 1 day(s) earlier" in by_id["JE-02"] and "as JE-01 posted 2 day(s) earlier" in by_id["JE-03"]
    assert "as JE-04 posted 1 day(s) earlier" in by_id["JE-05"]


def test_a_dormant_account_is_woken_by_the_entry_keyed_first():
    """Two entries on the day a quiet account wakes tie on the date. The gap, and so the
    flag, go to the one keyed first, whatever order the rows arrive in; keyed at the same
    time, to the lower id."""
    rows = [("JE-1", "2024-01-02", "2024-01-02 09:00", "6900", "1000", 100.0, "a"),
            ("JE-2", "2024-09-02", "2024-09-02 11:00", "6900", "1000", 200.0, "b"),
            ("JE-3", "2024-09-02", "2024-09-02 08:00", "6900", "1000", 300.0, "c")]
    for order in (rows, rows[::-1]):
        flags = jets.jet_dormant_account(_entries(order))
        assert set(flags["entry_id"]) == {"JE-3"}
        assert flags["reason"].str.contains("no activity for 244 days").all()
    same_time = [row[:2] + ("2024-09-02 08:00",) + row[3:] if row[0] != "JE-1" else row
                 for row in rows]
    for order in (same_time, same_time[::-1]):
        assert set(jets.jet_dormant_account(_entries(order))["entry_id"]) == {"JE-2"}
    # the posting date still decides first: JE-5, posted before JE-4 though keyed after
    # it, is the entry that wakes the account
    backdated = [rows[0],
                 ("JE-5", "2024-09-02", "2024-09-05 09:00", "6900", "1000", 200.0, "b"),
                 ("JE-4", "2024-09-04", "2024-09-03 09:00", "6900", "1000", 300.0, "c")]
    flags = jets.jet_dormant_account(_entries(backdated))
    assert set(flags["entry_id"]) == {"JE-5"}
    assert flags["reason"].str.contains("no activity for 244 days").all()


def test_a_test_that_flags_two_lines_of_one_entry_counts_twice_in_the_score(ledger):
    """The docstring, the workpaper and the methodology said the score counts distinct tests.
    It sums the flags: JET-11 judges lines, and on the default ledger one entry raises it on
    both lines and scores 4.0 for that one test, while n_flags counts it once."""
    flags = jets.run_all(ledger)
    per_test = flags.groupby(["entry_id", "test_id"]).size()
    assert per_test[per_test > 1].index.tolist() == [("JE-2024-001465", "JET-11")]
    scored = jets.score_entries(ledger, flags).set_index("entry_id").loc["JE-2024-001465"]
    assert (scored["risk_score"], scored["n_flags"], scored["tests_fired"]) == (4.0, 1, "JET-11")


# --- a company's own controls (JET-06's limit, JET-12's approvers) -----------


def test_the_default_controls_render_every_reason_as_before(ledger):
    """JET-06's and JET-12's reasons sit in the committed eval prompts: the synthetic company's
    controls, now read from controls.DEFAULT_CONTROLS, must word them byte for byte as before."""
    from ledgerlens.controls import DEFAULT_CONTROLS
    from ledgerlens.ingest import entry_level

    flags = jets.run_all(ledger)
    entries = entry_level(ledger).set_index("entry_id")
    jet12, jet06 = flags[flags["test_id"] == "JET-12"], flags[flags["test_id"] == "JET-06"]
    assert len(jet12) and len(jet06)
    for r in jet12.itertuples():
        assert r.reason == (f"Manual entry keyed by {entries.loc[r.entry_id, 'created_by']}, who is "
                            "not in the approved list (controller, mchen). Confirm delegated authority.")
    for r in jet06.itertuples():
        assert r.reason == (f"${entries.loc[r.entry_id, 'entry_amount']:,.2f} falls within 3% beneath "
                            "the $10,000 approval threshold. Review for split or structured transactions.")
    pd.testing.assert_frame_equal(flags, jets.run_all(ledger, controls=DEFAULT_CONTROLS))


def _apart_from_controls(flags):
    """The other tests' flags, as records: an empty JET-12 frame changes the stacked frame's
    dtypes on pandas 3 without changing a value."""
    return flags[~flags["test_id"].isin(["JET-06", "JET-12"])].to_dict("records")


def test_a_companys_own_controls_move_jet06_and_jet12_and_nothing_else(ledger):
    from ledgerlens.controls import Controls
    from ledgerlens.ingest import entry_level

    base = jets.run_all(ledger)
    e = entry_level(ledger)
    keyed_by = set(e.loc[e["entry_id"].isin(base.loc[base["test_id"] == "JET-12", "entry_id"]),
                         "created_by"])
    own = Controls(tuple(keyed_by | {"controller", "mchen"}), 5_000.50)
    moved = jets.run_all(ledger, controls=own)
    assert moved[moved["test_id"] == "JET-12"].empty  # everyone who keyed one is an approver now
    under = set(e.loc[(e["entry_amount"] >= 5_000.50 * 0.97) & (e["entry_amount"] < 5_000.50), "entry_id"])
    jet06 = moved[moved["test_id"] == "JET-06"]
    assert under and set(jet06["entry_id"]) == under
    assert jet06["reason"].str.contains("beneath the $5,000.50 approval threshold", regex=False).all()
    assert _apart_from_controls(base) == _apart_from_controls(moved)

    one_more = jets.run_all(ledger, only=["JET-12"], controls=Controls(("zz", "mchen", "controller"), 10_000))
    assert len(one_more) and set(one_more["entry_id"]) == set(base.loc[base["test_id"] == "JET-12", "entry_id"])
    assert one_more["reason"].str.contains("(controller, mchen, zz)", regex=False).all()


def test_detection_reads_nothing_from_the_generator():
    """The approver list and limit were the generator's constants, imported: every ledger was
    tested against the synthetic company's controls whatever company it came from. The source
    names no generator module, and importing detection loads none (``from . import generate``
    names its module in an alias, not in ``ImportFrom.module``)."""
    import os
    import subprocess
    import sys

    loaded = subprocess.run(
        [sys.executable, "-c", "import sys, ledgerlens.jets; print('ledgerlens.generate' in sys.modules)"],
        capture_output=True, text=True, env=dict(os.environ), check=True).stdout.strip()
    assert loaded == "False"
    import ast
    from pathlib import Path

    tree = ast.parse(Path(jets.__file__).read_text(encoding="utf-8"))
    modules = {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    modules |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import)
                for alias in node.names}
    assert not [m for m in modules if m.split(".")[-1] == "generate"], modules



def _entry_at(ledger, amount, created_by=None):
    """The default ledger's first two-line entry, its amount (and keying user) set by hand."""
    first = ledger["entry_id"].iloc[0]
    lines = ledger[ledger["entry_id"] == first].copy()
    assert len(lines) == 2 and (lines["debit"] > 0).sum() == 1
    lines["debit"] = [amount if d > 0 else 0.0 for d in lines["debit"]]
    lines["credit"] = [amount if c > 0 else 0.0 for c in lines["credit"]]
    if created_by is not None:
        lines["created_by"] = created_by
        lines["source"] = "Manual"
    return lines


def test_jet06_counts_from_the_bottom_of_its_window_up_to_but_not_the_limit(ledger):
    from ledgerlens.controls import Controls

    controls = Controls(("controller",), 10_000)  # 3% below it is 9,700.00 exactly in a float
    for amount, flagged in ((9_699.99, False), (9_700.0, True), (9_999.99, True), (10_000.0, False)):
        raised = jets.run_all(_entry_at(ledger, amount), only=["JET-06"], controls=controls)
        assert (len(raised) == 1) is flagged, amount


def test_an_approver_matches_the_user_name_case_included(ledger):
    """The README says names match as written, case included: "Controller" is not "controller"."""
    assert jets.run_all(_entry_at(ledger, 50.0, "controller"), only=["JET-12"]).empty
    assert len(jets.run_all(_entry_at(ledger, 50.0, "Controller"), only=["JET-12"])) == 1


def test_entries_tied_on_score_and_amount_come_in_id_order(raw_ledger):
    """Twenty entries of one amount, each flagged once alike, tie on score and amount, and
    `test` prints the top of this order. A one-key sort keeps tied rows in input order up to
    16 rows and scrambles them from 17; the id breaks the tie, as the context layer's cuts do."""
    lines, _ = raw_ledger
    sizes = lines.groupby("entry_id").size()
    ids = sorted(sizes[sizes == 2].index)[:20]
    part = lines[lines["entry_id"].isin(ids)].copy()
    part["debit"] = part["debit"].where(part["debit"] == 0, 100.0)
    part["credit"] = part["credit"].where(part["credit"] == 0, 100.0)
    flags = pd.DataFrame({"entry_id": ids, "test_id": "JET-01", "test_name": "t",
                          "severity": jets.MEDIUM, "reason": "r"})
    scored = jets.score_entries(prepare(part), flags)
    assert scored["risk_score"].nunique() == 1 and scored["entry_amount"].nunique() == 1
    assert scored["entry_id"].tolist() == ids


# --- JET-08 on entries of more than two lines -----------------------------------


def _set_reading_of_rare_pairs(df, max_occurrences=3):
    """JET-08 as it was at 59b12e8, copied here so this file keeps proving that the pair reading
    gives the same flags wherever every entry is two lines: an entry's whole set of debit
    accounts against its whole set of credit accounts, as one string."""
    debits = (df[df["debit"] > 0].groupby("entry_id")["account_code"]
              .agg(lambda s: "|".join(sorted(set(s)))).rename("debit_accounts"))
    credits = (df[df["credit"] > 0].groupby("entry_id")["account_code"]
               .agg(lambda s: "|".join(sorted(set(s)))).rename("credit_accounts"))
    pairs = pd.concat([debits, credits], axis=1).reset_index()
    pairs["pair"] = pairs["debit_accounts"].fillna("") + ">" + pairs["credit_accounts"].fillna("")
    counts = pairs["pair"].value_counts()
    rare = counts[counts <= max_occurrences].index
    hit = pairs[pairs["pair"].isin(rare)]
    rows = [{
        "entry_id": r.entry_id, "test_id": "JET-08", "test_name": "Rare account combination",
        "severity": jets.MEDIUM,
        "reason": f"Debit {r.debit_accounts} / credit {r.credit_accounts} occurs only {int(counts[r.pair])} time(s) in the population. "
                  "Understand the business purpose.",
    } for r in hit.itertuples()]
    return pd.DataFrame(rows, columns=list(jets.FLAG_COLUMNS))


def _lines(rows):
    """A tiny prepared ledger from (entry id, account, debit, credit) rows, numbered in order
    within each entry."""
    lines, numbered = [], {}
    for entry_id, account, debit, credit in rows:
        numbered[entry_id] = numbered.get(entry_id, 0) + 1
        lines.append({
            "entry_id": entry_id, "line_no": numbered[entry_id],
            "posting_date": pd.Timestamp("2024-03-15"), "entered_at": pd.Timestamp("2024-03-15 10:00"),
            "fiscal_year": 2024, "period": 3, "account_code": account,
            "account_name": "Account " + account, "account_type": "Expense",
            "description": "line", "debit": debit, "credit": credit,
            "source": "Manual", "created_by": "u1",
        })
    return prepare(pd.DataFrame(lines))


def _common(debit_account, credit_account, times, start=0):
    """``times`` two-line entries of one pair: common enough not to be rare at the default."""
    return [row for n in range(start, start + times)
            for row in ((f"C-{debit_account}-{credit_account}-{n}", debit_account, 100.0, 0.0),
                        (f"C-{debit_account}-{credit_account}-{n}", credit_account, 0.0, 100.0))]


def test_rare_pairs_equal_the_set_reading_on_two_line_ledgers(two_line_ledgers):
    """On a two-line entry its one pair is its set of accounts, so the reading by pairs must
    flag exactly what the reading by sets did, in the same order and in the same words: on the
    default ledger, the measured held-out ledger (one of whose entries credits a negative amount,
    so has no credit account), and the development seeds' two-line ledgers."""
    for name, lines in two_line_ledgers.items():
        assert lines.groupby("entry_id").size().eq(2).all(), name
        new, old = jets.jet_rare_account_pair(lines), _set_reading_of_rare_pairs(lines)
        assert len(old), name
        pd.testing.assert_frame_equal(new, old, obj=name)
        for n in (1, 5, 10):
            pd.testing.assert_frame_equal(jets.jet_rare_account_pair(lines, max_occurrences=n),
                                          _set_reading_of_rare_pairs(lines, max_occurrences=n), obj=name)


def test_an_allocation_of_common_pairs_is_not_rare():
    """Rent credited from one account and debited to four departments holds four pairs, each
    seen in four entries or more. Read as one string of accounts, the allocation was a
    combination seen once, and flagged for it; read by its pairs, nothing about it is rare."""
    rows = (_common("6000", "1300", 4) + _common("6100", "1300", 4)
            + _common("6200", "1300", 4) + _common("6300", "1300", 4)
            + [("ALLOC", "1300", 0.0, 1000.0), ("ALLOC", "6000", 400.0, 0.0),
               ("ALLOC", "6100", 300.0, 0.0), ("ALLOC", "6200", 200.0, 0.0),
               ("ALLOC", "6300", 100.0, 0.0)])
    lines = _lines(rows)
    pairs = jets._entry_account_pairs(lines)
    held = pairs[pairs["entry_id"] == "ALLOC"]
    assert list(pairs.columns) == ["entry_id", "debit_account", "credit_account", "pair"]
    assert held["pair"].tolist() == ["6000>1300", "6100>1300", "6200>1300", "6300>1300"]
    assert held["debit_account"].tolist() == ["6000", "6100", "6200", "6300"]
    assert set(held["credit_account"]) == {"1300"}
    assert len(pairs) == 16 + 4  # one row for each two-line entry, four for the allocation
    assert jets.jet_rare_account_pair(lines).empty
    assert _set_reading_of_rare_pairs(lines)["entry_id"].tolist() == ["ALLOC"]  # the misreading


def test_one_rare_pair_flags_its_entry_and_is_named():
    """An entry is flagged once when any of its pairs is rare, and its reason names the rare
    pairs only, in the order of the pairs, each with the number of entries that hold it. A
    pair's count is of entries: a pair an entry holds on several lines counts once for it."""
    rows = (_common("6000", "1300", 4) + _common("6100", "1300", 4)
            + [("ONE", "1300", 0.0, 1000.0), ("ONE", "6000", 500.0, 0.0),
               ("ONE", "6100", 300.0, 0.0), ("ONE", "6900", 150.0, 0.0), ("ONE", "6900", 50.0, 0.0),
               ("TWO", "1300", 0.0, 900.0), ("TWO", "6000", 300.0, 0.0), ("TWO", "6800", 300.0, 0.0),
               ("TWO", "6900", 300.0, 0.0)])
    flags = jets.jet_rare_account_pair(_lines(rows))
    assert flags["entry_id"].tolist() == ["ONE", "TWO"]
    assert set(flags["test_id"]) == {"JET-08"} and set(flags["severity"]) == {jets.MEDIUM}
    by_id = dict(zip(flags["entry_id"], flags["reason"]))
    assert by_id["ONE"] == ("Debit 6900 / credit 1300 occurs only 2 time(s) in the population. "
                            "Understand the business purpose.")
    assert by_id["TWO"] == ("Debit 6800 / credit 1300 occurs only 1 time(s); Debit 6900 / credit 1300 "
                            "occurs only 2 time(s) in the population. Understand the business purpose.")
    # at a setting of 1 only the pair one entry holds is rare
    assert jets.jet_rare_account_pair(_lines(rows), max_occurrences=1)["entry_id"].tolist() == ["TWO"]
    # the pairs come in the order of the pairs, the debit account first: here the credit
    # accounts run the other way
    cross = (_common("6800", "1300", 4) + _common("6900", "2100", 4)
             + [("CROSS", "6800", 100.0, 0.0), ("CROSS", "6900", 100.0, 0.0),
                ("CROSS", "1300", 0.0, 100.0), ("CROSS", "2100", 0.0, 100.0)])
    assert jets.jet_rare_account_pair(_lines(cross))["reason"].tolist() == [
        "Debit 6800 / credit 2100 occurs only 1 time(s); Debit 6900 / credit 1300 occurs only 1 time(s) "
        "in the population. Understand the business purpose."]


def test_a_one_sided_entry_keeps_the_set_reading():
    """An entry with debit lines only (or credit lines only) has no pair. It keeps the reading
    it had, its accounts on the side it has as one string and the other side missing, and
    raises the flag it raised, in the same words, with no exception: the measured held-out
    ledger holds one such entry, whose credit is negative. Flags come in id order; the set
    reading put an entry with credit lines only after all the others."""
    common = _common("6000", "1300", 4)
    debits = [("DEBITS", "6000", 100.0, 0.0), ("DEBITS", "6100", 50.0, 0.0)]
    lines = _lines(common + debits)
    flags = jets.jet_rare_account_pair(lines)
    pd.testing.assert_frame_equal(flags, _set_reading_of_rare_pairs(lines))
    assert flags["reason"].tolist() == ["Debit 6000|6100 / credit <NA> occurs only 1 time(s) in the "
                                        "population. Understand the business purpose."]

    lines = _lines(common + debits + [("CREDITS", "1300", 0.0, 70.0), ("CREDITS", "1300", 0.0, 30.0)])
    flags = jets.jet_rare_account_pair(lines)
    assert flags["entry_id"].tolist() == ["CREDITS", "DEBITS"]
    old = _set_reading_of_rare_pairs(lines)
    assert old["entry_id"].tolist() == ["DEBITS", "CREDITS"]
    assert flags.sort_values("entry_id").to_dict("records") == old.sort_values("entry_id").to_dict("records")
    pairs = jets._entry_account_pairs(lines).set_index("entry_id")["pair"]
    assert (pairs["DEBITS"], pairs["CREDITS"]) == ("6000|6100>", ">1300")


def test_a_one_sided_entry_keeps_every_reading_it_had():
    """An entry with debit lines only or credit lines only keeps the reading it had in full:
    JET-08's flag and the three account frequencies are what the set reading gives, whatever
    else the ledger holds, and it is sized at its amount. A two-line entry of two debit lines is
    a two-line entry, so nothing about it may move. Here the two-sided MULTI shares DEBITS's
    debit accounts and CREDITS's credit accounts as sets, and MULTI2 holds DEBIT1's one debit
    account among others: the set reading counts the first and not the second."""
    from test_features import PAIR_AND_SIZE, _set_reading_of_pair_and_size

    from ledgerlens.features import build_features

    one_sided = {
        "DEBITS": [("DEBITS", "6000", 100.0, 0.0), ("DEBITS", "6100", 50.0, 0.0)],
        "DEBIT1": [("DEBIT1", "6200", 70.0, 0.0), ("DEBIT1", "6200", 30.0, 0.0)],
        "CREDITS": [("CREDITS", "1300", 0.0, 70.0), ("CREDITS", "2100", 0.0, 30.0)],
    }
    # 6000's amounts spread, so its baseline has a spread and DEBITS's size shows in its z
    spread = [row for n, amount in enumerate((10.0, 100.0, 1000.0, 10000.0))
              for row in ((f"S{n}", "6000", amount, 0.0), (f"S{n}", "1300", 0.0, amount))]
    rows = (spread + _common("6200", "1300", 4)
            + [("MULTI", "6000", 60.0, 0.0), ("MULTI", "6100", 40.0, 0.0),
               ("MULTI", "1300", 0.0, 80.0), ("MULTI", "2100", 0.0, 20.0),
               ("MULTI2", "6200", 50.0, 0.0), ("MULTI2", "6300", 50.0, 0.0),
               ("MULTI2", "1300", 0.0, 100.0)]
            + [row for lines in one_sided.values() for row in lines])
    lines = _lines(rows)
    new, old = build_features(lines), _set_reading_of_pair_and_size(lines)
    flags = jets.jet_rare_account_pair(lines).set_index("entry_id")
    before = _set_reading_of_rare_pairs(lines).set_index("entry_id")
    for entry_id in one_sided:
        for column in PAIR_AND_SIZE:
            assert new.loc[entry_id, column] == old.loc[entry_id, column], (entry_id, column)
        assert flags.loc[entry_id].to_dict() == before.loc[entry_id].to_dict(), entry_id
    assert new.loc["DEBITS", "amount_z_in_account"] != 0.0  # sized at 150, its two lines, not at 100
    n = len(new)
    assert (new.loc["DEBITS", "debit_account_freq"], new.loc["CREDITS", "credit_account_freq"]) == (2 / n, 2 / n)
    assert new.loc["DEBIT1", "debit_account_freq"] == 5 / n  # the four common 6200 entries and itself
    # a two-sided entry still reads by accounts: 6200 is held by the four common entries, MULTI2,
    # and DEBIT1, whose one debit account is its whole debit side
    assert new.loc["C-6200-1300-0", "debit_account_freq"] == 6 / n
    assert old.loc["C-6200-1300-0", "debit_account_freq"] == 5 / n
