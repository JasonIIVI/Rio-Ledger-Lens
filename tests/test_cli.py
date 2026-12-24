import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from ledgerlens.benford import MAD_BANDS, SMALL_SAMPLE_NOTE
from ledgerlens.cli import build_parser, main
from ledgerlens.controls import DEFAULT_CONTROLS, controls_path

BANDS = tuple(label for _, label in MAD_BANDS)


def test_generate_writes_both_files(tmp_path):
    code = main(["generate", "--start", "2024-01-01", "--end", "2024-02-29",
                 "--out-dir", str(tmp_path)])
    assert code == 0
    assert (tmp_path / "ledger.csv").exists()
    assert (tmp_path / "labels.csv").exists()


def test_generate_held_out_writes_its_own_files_and_leaves_the_ledger_alone(tmp_path, capsys):
    import pandas as pd

    from ledgerlens.schema import HeldOutType

    (tmp_path / "ledger.csv").write_text("left alone\n")
    code = main(["generate", "--held-out", "--seed", "101", "--start", "2024-01-01",
                 "--end", "2024-03-31", "--out-dir", str(tmp_path)])
    assert code == 0
    assert (tmp_path / "ledger.csv").read_text() == "left alone\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "heldout-labels.csv", "heldout-ledger.csv", "ledger.csv"]
    labels = pd.read_csv(tmp_path / "heldout-labels.csv", keep_default_na=False)
    assert set(HeldOutType.ALL) <= set(labels["anomaly_type"])
    out = capsys.readouterr().out
    assert str(tmp_path / "heldout-ledger.csv") in out and ", 43 of them held out) to " in out


def test_generate_held_out_without_a_seed_uses_the_held_out_seed(tmp_path, monkeypatch):
    """Without --seed, --held-out gives the measured ledger's seed (docs/limitations.md)."""
    from ledgerlens import cli
    from ledgerlens.generate import HELD_OUT_SEED

    seen, real = {}, cli.generate_ledger

    def spy(**kwargs):
        seen.update(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(cli, "generate_ledger", spy)
    assert main(["generate", "--held-out", "--start", "2024-01-01", "--end", "2024-01-31",
                 "--out-dir", str(tmp_path)]) == 0
    assert seen["seed"] == HELD_OUT_SEED and seen["held_out"] is True


def test_generate_without_held_out_still_uses_the_default_seed(tmp_path):
    for name, seed in (("plain", []), ("seeded", ["--seed", "20260922"])):
        main(["generate", "--start", "2024-01-01", "--end", "2024-01-31", *seed,
              "--out-dir", str(tmp_path / name)])
    for name in ("ledger.csv", "labels.csv"):
        assert (tmp_path / "plain" / name).read_bytes() == (tmp_path / "seeded" / name).read_bytes()


def test_generate_says_which_archetype_a_short_range_left_out(tmp_path, capsys):
    code = main(["generate", "--start", "2024-01-01", "--end", "2024-01-10",
                 "--out-dir", str(tmp_path)])
    assert code == 0
    out = capsys.readouterr().out
    (warning,) = [line for line in out.splitlines() if line.startswith("Warning:")]
    assert "period_end_manual_revenue" in warning
    assert (tmp_path / "ledger.csv").exists()
    assert (tmp_path / "labels.csv").exists()


def test_generate_passes_on_a_warning_that_is_not_its_own(tmp_path, capsys, monkeypatch):
    import warnings

    from ledgerlens import cli

    real = cli.generate_ledger

    def warns_too(**kwargs):
        warnings.warn("from a dependency", FutureWarning, stacklevel=1)
        return real(**kwargs)

    monkeypatch.setattr(cli, "generate_ledger", warns_too)
    with pytest.warns(FutureWarning, match="from a dependency"):
        code = main(["generate", "--start", "2024-01-01", "--end", "2024-01-10",
                     "--out-dir", str(tmp_path)])
    assert code == 0
    assert "from a dependency" not in capsys.readouterr().out


@pytest.mark.parametrize("start, end", [
    ("2024-01-13", "2024-01-15"),  # Saturday to MLK Day: no business day
    ("2024-01-10", "2024-01-01"),
])
def test_generate_refuses_a_range_it_cannot_fill_in_one_line(tmp_path, capsys, start, end):
    code = main(["generate", "--start", start, "--end", end, "--out-dir", str(tmp_path / "out")])
    assert code == 2
    out = capsys.readouterr().out
    assert out.startswith("error: ") and out.count("\n") == 1
    assert not (tmp_path / "out").exists()


def test_test_command_runs_against_generated_data(tmp_path, capsys):
    main(["generate", "--start", "2024-01-01", "--end", "2024-06-30",
          "--out-dir", str(tmp_path)])
    capsys.readouterr()
    code = main(["test", str(tmp_path / "ledger.csv"),
                 "--labels", str(tmp_path / "labels.csv")])
    assert code == 0
    out = capsys.readouterr().out
    assert "Precision" in out
    assert "Recall by archetype" in out
    # recall alone cannot say whether the test written for an archetype is what caught it
    table = out.split("Caught by the test written for each archetype, or by others:\n", 1)[1]
    header = table.splitlines()[0].split()
    assert header == ["anomaly_type", "intended_test", "n", "caught", "by_intended_test",
                      "by_other_tests", "only_by_other_tests", "missed"]
    benford = next(line.split() for line in table.splitlines() if line.split()[:1] == ["benford_drift"])
    assert benford[1] == "none"  # no test was written for it, said in a word, not left blank


def test_test_command_can_run_a_single_test(tmp_path, capsys):
    main(["generate", "--start", "2024-01-01", "--end", "2024-03-31",
          "--out-dir", str(tmp_path)])
    capsys.readouterr()
    main(["test", str(tmp_path / "ledger.csv"), "--only", "JET-02"])
    out = capsys.readouterr().out
    assert "Ran 1 test(s)" in out


def test_benford_command_reports_conformity(tmp_path, capsys):
    main(["generate", "--start", "2024-01-01", "--end", "2025-12-31",
          "--out-dir", str(tmp_path)])
    capsys.readouterr()
    main(["benford", str(tmp_path / "ledger.csv")])
    out = capsys.readouterr().out
    assert "MAD" in out
    assert "conformity" in out
    assert SMALL_SAMPLE_NOTE not in out and "insufficient data" not in out

    # Every segment kept has 300 amounts or more: no note.
    main(["benford", str(tmp_path / "ledger.csv"), "--by", "source"])
    out = capsys.readouterr().out
    assert SMALL_SAMPLE_NOTE not in out and "insufficient data" not in out and "conformity" in out
    # One short segment among the rest (account 6200, 299 amounts): the note once, first, and
    # that row alone without a band.
    main(["benford", str(tmp_path / "ledger.csv"), "--by", "account_code", "--min-n", "50"])
    out = capsys.readouterr().out
    assert out.count(SMALL_SAMPLE_NOTE) == 1 and out.index(SMALL_SAMPLE_NOTE) < out.index("label")
    short = [line.split()[:2] for line in out.splitlines() if line.endswith("insufficient data")]
    assert short == [["6200", "299"]] and "acceptable conformity" in out


def test_benford_gives_no_band_below_300_amounts_and_says_so_first(tmp_path, capsys):
    """It printed a warning and then the band anyway ("MAD 0.02782 (nonconformity)" for the 297
    amounts of a sandbox pull); with ``--min-n`` lowered the table gave bands with no warning."""
    main(["generate", "--start", "2024-01-01", "--end", "2024-01-10", "--out-dir", str(tmp_path)])
    capsys.readouterr()
    main(["benford", str(tmp_path / "ledger.csv")])
    out = capsys.readouterr().out
    assert "over 180 amounts" in out
    assert out.count(SMALL_SAMPLE_NOTE) == 1 and out.index(SMALL_SAMPLE_NOTE) < out.index("MAD ")
    assert "(insufficient data)" in out and not any(band in out for band in BANDS)

    main(["benford", str(tmp_path / "ledger.csv"), "--by", "source", "--min-n", "1"])
    out = capsys.readouterr().out
    assert out.count(SMALL_SAMPLE_NOTE) == 1 and out.index(SMALL_SAMPLE_NOTE) < out.index("label")
    assert "insufficient data" in out and not any(band in out for band in BANDS)


def test_benford_says_when_no_segment_has_enough_rows(tmp_path, capsys):
    main(["generate", "--start", "2024-01-01", "--end", "2024-01-10", "--out-dir", str(tmp_path)])
    capsys.readouterr()
    assert main(["benford", str(tmp_path / "ledger.csv"), "--by", "source"]) == 0
    assert capsys.readouterr().out == "No segment of 'source' had at least 300 rows.\n"


def test_benford_by_a_column_the_ledger_lacks_is_one_error_line(tmp_path, capsys):
    """`benford --by nosuch` was pandas' KeyError out of the groupby: a traceback. It is one
    line now: the name as typed, quoted so a stray space, another case or an escape byte
    shows, then the columns there are. Nothing is tested or printed after it."""
    from ledgerlens.ingest import load_csv

    main(["generate", "--start", "2024-01-01", "--end", "2024-01-10", "--out-dir", str(tmp_path)])
    capsys.readouterr()
    ledger = str(tmp_path / "ledger.csv")
    columns = ", ".join(load_csv(ledger).columns)
    assert columns.startswith("entry_id, line_no, ") and columns.endswith(", is_holiday, posting_lag_days")
    for typed in ("nosuch", "Account_Code", "account_code ", "first_digit", "no\x1bsuch",
                  "caf" + chr(233)):  # ascii() writes the last one 'caf\xe9'; repr() would not
        assert main(["benford", ledger, "--by", typed]) == 2, typed
        assert capsys.readouterr().out == (
            f"error: cannot segment by {ascii(typed)}: not a column of this ledger "
            f"(its columns: {columns})\n"), typed


def test_benford_by_takes_any_column_the_loaded_ledger_has_and_lists_them_as_one_line(tmp_path, capsys):
    """The name is checked against the ledger as loaded, not against the contract: a column
    an extract adds and a derived one are segment keys, as they were. And a header is ledger
    text: one that holds an escape byte and a line break is listed as visible text on the one
    line."""
    import pandas as pd

    main(["generate", "--start", "2024-01-01", "--end", "2024-01-10", "--out-dir", str(tmp_path)])
    raw = pd.read_csv(tmp_path / "ledger.csv", dtype=str, keep_default_na=False)
    raw["department"] = ["east" if i % 2 else "west" for i in range(len(raw))]
    raw["odd\x1b]0;owned\x07\nname"] = "v"
    wide = tmp_path / "wide.csv"
    raw.to_csv(wide, index=False)
    capsys.readouterr()
    for column, keys in (("department", ("east", "west")), ("is_weekend", ("False",)),
                         ("account_type", ("Asset", "Expense"))):
        assert main(["benford", str(wide), "--by", column, "--min-n", "1"]) == 0, column
        out = capsys.readouterr().out
        assert f"segmented by {column} " in out and not out.startswith("error:"), column
        labels = {line.split()[0] for line in out.splitlines()[4:]}
        assert set(keys) <= labels, (column, labels)
    assert main(["benford", str(wide), "--by", "Department"]) == 2
    out = capsys.readouterr().out
    assert out.count("\n") == 1 and out.endswith(")\n") and "\x1b" not in out and "\x07" not in out
    assert ", department, odd]0;owned name, amount, " in out


def test_bad_date_is_rejected():
    parser = build_parser()
    try:
        parser.parse_args(["generate", "--start", "01/01/2024"])
    except SystemExit as exc:
        assert exc.code != 0
    else:  # pragma: no cover
        raise AssertionError("expected SystemExit")


def test_score_command_reports_tier_agreement(tmp_path, capsys):
    main(["generate", "--start", "2024-01-01", "--end", "2024-12-31",
          "--out-dir", str(tmp_path)])
    capsys.readouterr()
    code = main(["score", str(tmp_path / "ledger.csv"),
                 "--labels", str(tmp_path / "labels.csv")])
    assert code == 0
    out = capsys.readouterr().out
    assert "Tier agreement" in out
    assert "Isolation Forest" in out
    assert "lift_vs_random" in out


def test_score_command_writes_csv(tmp_path, capsys):
    main(["generate", "--start", "2024-01-01", "--end", "2024-06-30",
          "--out-dir", str(tmp_path)])
    capsys.readouterr()
    out_csv = tmp_path / "combined.csv"
    main(["score", str(tmp_path / "ledger.csv"), "--out", str(out_csv)])
    assert out_csv.exists()


def test_report_command_writes_workpaper(tmp_path, capsys):
    main(["generate", "--start", "2024-01-01", "--end", "2024-12-31",
          "--out-dir", str(tmp_path)])
    capsys.readouterr()
    xlsx = tmp_path / "wp.xlsx"
    code = main(["report", str(tmp_path / "ledger.csv"),
                 "--labels", str(tmp_path / "labels.csv"), "--out", str(xlsx)])
    assert code == 0
    assert xlsx.exists()
    assert "Workpaper written" in capsys.readouterr().out


def test_report_command_can_skip_the_model(tmp_path, capsys):
    main(["generate", "--start", "2024-01-01", "--end", "2024-06-30",
          "--out-dir", str(tmp_path)])
    capsys.readouterr()
    xlsx = tmp_path / "rules_only.xlsx"
    main(["report", str(tmp_path / "ledger.csv"), "--no-model", "--out", str(xlsx)])
    assert xlsx.exists()


def test_narrate_without_a_key_explains_and_fails(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)  # a developer's real .env must not leak into the test
    main(["generate", "--start", "2024-01-01", "--end", "2024-03-31",
          "--out-dir", str(tmp_path)])
    capsys.readouterr()
    code = main(["narrate", str(tmp_path / "ledger.csv"), "--db", str(tmp_path / "r.sqlite"),
                 "--no-model"])
    assert code == 1
    assert ".env" in capsys.readouterr().out


def test_narrate_caches_narratives_and_moves_on_next_time(tmp_path, capsys, monkeypatch, llm):
    from ledgerlens import cli
    from ledgerlens.ingest import ledger_identity, load_csv
    from ledgerlens.narrate import Narrator
    from ledgerlens.review import ReviewStore

    monkeypatch.chdir(tmp_path)
    main(["generate", "--start", "2024-01-01", "--end", "2024-06-30",
          "--out-dir", str(tmp_path)])
    capsys.readouterr()
    client = llm.client()
    monkeypatch.setattr(cli, "Narrator", lambda **kw: Narrator(client=client, **kw))
    db = tmp_path / "review.sqlite"
    ledger = str(tmp_path / "ledger.csv")
    ident = ledger_identity(load_csv(ledger), ledger)

    assert main(["narrate", ledger, "--db", str(db), "--top", "4", "--no-model"]) == 0
    out = capsys.readouterr().out
    assert "Narrated 4/4" in out
    assert "read from cache" in out
    assert len(ReviewStore(db, ident).narrative_ids()) == 4
    assert client.calls[0]["output_config"]["effort"] == "medium"

    # Cached entries are skipped, so the next run narrates the next four down.
    assert main(["narrate", ledger, "--db", str(db), "--top", "4", "--no-model"]) == 0
    assert "Skipped 4" in capsys.readouterr().out
    assert len(ReviewStore(db, ident).narrative_ids()) == 8
    assert len(client.calls) == 8

    # --force redoes the top four instead of moving on.
    assert main(["narrate", ledger, "--db", str(db), "--top", "4", "--no-model", "--force"]) == 0
    assert len(ReviewStore(db, ident).narrative_ids()) == 8
    assert len(client.calls) == 12


def test_narrate_stores_the_model_each_response_names_not_the_one_requested(
        tmp_path, capsys, monkeypatch, llm):
    from ledgerlens import cli
    from ledgerlens.ingest import ledger_identity, load_csv
    from ledgerlens.narrate import Narrator
    from ledgerlens.review import ReviewStore

    monkeypatch.chdir(tmp_path)
    main(["generate", "--start", "2024-01-01", "--end", "2024-06-30",
          "--out-dir", str(tmp_path)])
    capsys.readouterr()
    dated = "claude-opus-5-20261001"
    client = llm.client([llm.response(model=dated), llm.response()])
    monkeypatch.setattr(cli, "Narrator", lambda **kw: Narrator(client=client, **kw))
    db, ledger = tmp_path / "review.sqlite", str(tmp_path / "ledger.csv")

    assert main(["narrate", ledger, "--db", str(db), "--top", "2", "--no-model"]) == 0

    assert [call["model"] for call in client.calls] == ["claude-opus-5", "claude-opus-5"]
    first, second = (call["messages"][0]["content"].split()[2] for call in client.calls)
    store = ReviewStore(db, ledger_identity(load_csv(ledger), ledger))
    assert store.get_narrative(first)["model"] == dated
    assert store.get_narrative(second)["model"] == "claude-opus-5"
    assert ("Narrated 2/2 entries (0 failed): requested claude-opus-5; the responses name "
            f"claude-opus-5 (1), {dated} (1)") in capsys.readouterr().out


@pytest.mark.parametrize("summary, why", [
    pytest.param({"text": "Manual credit"}, "summary must be text, got dict", id="object"),
    pytest.param("Manual credit " + chr(0xD800),
                 "summary is not text the store can keep: it holds a lone surrogate",
                 id="lone-surrogate"),
])
def test_narrate_refuses_a_reply_outside_the_schema_and_goes_on(
        tmp_path, capsys, monkeypatch, llm, summary, why):
    """A summary that is an object, or text holding a lone surrogate, is that entry's failure,
    and the batch goes on. Before, the first reached the insert as a value the driver cannot
    bind and the second as text sqlite3 cannot encode: a traceback that lost that note and
    every note after it."""
    from ledgerlens import cli
    from ledgerlens.ingest import ledger_identity, load_csv
    from ledgerlens.narrate import Narrator
    from ledgerlens.review import ReviewStore

    monkeypatch.chdir(tmp_path)
    main(["generate", "--start", "2024-01-01", "--end", "2024-06-30",
          "--out-dir", str(tmp_path)])
    capsys.readouterr()
    outside = llm.response(payload=dict(llm.good, summary=summary))
    client = llm.client([llm.response(), outside, llm.response()])
    monkeypatch.setattr(cli, "Narrator", lambda **kw: Narrator(client=client, **kw))
    db, ledger = tmp_path / "review.sqlite", str(tmp_path / "ledger.csv")

    assert main(["narrate", ledger, "--db", str(db), "--top", "3", "--no-model"]) == 0

    first, second, third = (call["messages"][0]["content"].split()[2] for call in client.calls)
    out = capsys.readouterr().out
    assert "Narrated 2/3 entries with claude-opus-5 (1 failed)\n3 request(s): " in out
    assert f"  FAILED {second}: {why}\n" in out
    assert "\n2 narrative(s) saved to " in out
    store = ReviewStore(db, ledger_identity(load_csv(ledger), ledger))
    assert store.narrative_ids() == {first, third}


def _six_months_to_narrate(tmp_path, monkeypatch, capsys, client):
    """A six-month ledger in tmp_path, and the CLI's Narrator on the fake client."""
    from ledgerlens import cli
    from ledgerlens.narrate import Narrator

    monkeypatch.chdir(tmp_path)
    main(["generate", "--start", "2024-01-01", "--end", "2024-06-30",
          "--out-dir", str(tmp_path)])
    capsys.readouterr()
    monkeypatch.setattr(cli, "Narrator", lambda **kw: Narrator(client=client, **kw))
    return tmp_path / "review.sqlite", str(tmp_path / "ledger.csv")


def _store(db, ledger):
    from ledgerlens.ingest import ledger_identity, load_csv
    from ledgerlens.review import ReviewStore

    return ReviewStore(db, ledger_identity(load_csv(ledger), ledger))


def _asked(client):
    return [call["messages"][0]["content"].split()[2] for call in client.calls]


def _refusing_the_save_after_request(monkeypatch, client, request, error):
    from ledgerlens.review import ReviewStore

    save = ReviewStore.save_narrative

    def refuse(self, entry_id, narrative, model=""):
        if len(client.calls) == request:
            raise error
        return save(self, entry_id, narrative, model=model)

    monkeypatch.setattr(ReviewStore, "save_narrative", refuse)


def test_narrate_stores_each_note_as_it_comes_back(tmp_path, capsys, monkeypatch, llm):
    """Each note is in the store before the next is requested, so nothing that goes wrong later
    in the batch can take an earlier note with it."""
    client = llm.client()
    db, ledger = _six_months_to_narrate(tmp_path, monkeypatch, capsys, client)
    store = _store(db, ledger)
    stored_when_asked = []
    create = client.messages.create

    def counting(**kwargs):
        stored_when_asked.append(len(store.narrative_ids()))
        return create(**kwargs)

    client.messages.create = counting

    assert main(["narrate", ledger, "--db", str(db), "--top", "4", "--no-model"]) == 0
    assert stored_when_asked == [0, 1, 2, 3]
    assert store.narrative_ids() == set(_asked(client))


# What a store's refusal of a write looks like to the driver (#30 caught the same in the
# dashboard): a lock held past SQLite's wait, a file replaced by one that is not a database,
# a constraint, a value too big.
STORE_REFUSALS = [
    pytest.param(sqlite3.OperationalError("database is locked"), id="OperationalError"),
    pytest.param(sqlite3.DatabaseError("file is not a database"), id="DatabaseError"),
    pytest.param(sqlite3.IntegrityError("NOT NULL constraint failed: narratives.generated_at"),
                 id="IntegrityError"),
    pytest.param(sqlite3.DataError("string or blob too big"), id="DataError"),
]


@pytest.mark.parametrize("error", STORE_REFUSALS)
def test_narrate_stops_at_a_refused_save_and_requests_nothing_more(tmp_path, capsys, monkeypatch,
                                                                   llm, error):
    """A store that refused one write will most likely refuse the next, and each request is
    paid for: the batch stops at the refused note, and the notes stored before it stay."""
    client = llm.client()
    db, ledger = _six_months_to_narrate(tmp_path, monkeypatch, capsys, client)
    _refusing_the_save_after_request(monkeypatch, client, 2, error)

    assert main(["narrate", ledger, "--db", str(db), "--top", "4", "--no-model"]) == 1

    first, second = _asked(client)
    out = capsys.readouterr().out
    assert "Narrated 1/4 entries with claude-opus-5 (1 failed)\n2 request(s): " in out
    assert (f"  FAILED {second}: the note came back, but the review database refused to store "
            f"it ({type(error).__name__}: {error})\n") in out
    assert out.endswith(
        f"Stopped at {second}: the review database refused its note, and the 2 queued entries "
        "after it were not requested. Once the database takes writes, run the command again "
        f"(entries already narrated are skipped unless --force).\n\n1 narrative(s) saved to {db}\n")
    assert _store(db, ledger).narrative_ids() == {first}


def test_narrate_stops_when_the_review_database_turns_read_only(tmp_path, capsys, monkeypatch,
                                                                llm):
    """The same, from SQLite itself: the file became read-only while the second note was being
    written. Before, every note was requested first and the first save was a traceback."""
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root writes to a read-only file")
    client = llm.client()
    db, ledger = _six_months_to_narrate(tmp_path, monkeypatch, capsys, client)
    create = client.messages.create

    def read_only_from_the_second(**kwargs):
        if client.calls:
            db.chmod(0o444)
        return create(**kwargs)

    client.messages.create = read_only_from_the_second
    try:
        assert main(["narrate", ledger, "--db", str(db), "--top", "3", "--no-model"]) == 1
    finally:
        db.chmod(0o644)

    first, second = _asked(client)
    out = capsys.readouterr().out
    assert (f"  FAILED {second}: the note came back, but the review database refused to store "
            "it (OperationalError: attempt to write a readonly database)\n") in out
    assert (f"Stopped at {second}: the review database refused its note, and the 1 queued entry "
            "after it was not requested. ") in out
    assert _store(db, ledger).narrative_ids() == {first}


def test_narrate_says_nothing_was_left_when_the_last_note_is_refused(tmp_path, capsys,
                                                                     monkeypatch, llm):
    client = llm.client()
    db, ledger = _six_months_to_narrate(tmp_path, monkeypatch, capsys, client)
    _refusing_the_save_after_request(monkeypatch, client, 2,
                                     sqlite3.OperationalError("database is locked"))

    assert main(["narrate", ledger, "--db", str(db), "--top", "2", "--no-model"]) == 1

    _, second = _asked(client)
    assert (f"\nStopped at {second}: the review database refused its note. Once the database "
            "takes writes, run the command again") in capsys.readouterr().out


# Not the store refusing a write: the driver's faults for a value it cannot bind (sqlite3.Errors
# too, so CALLER_FAULTS are re-raised first), a fault in our own code, and text sqlite3 cannot
# encode (a UnicodeEncodeError, not a sqlite3.Error at all).
NOT_THE_STORES = [
    pytest.param(sqlite3.ProgrammingError("Error binding parameter 2: type 'dict' is not supported"),
                 id="ProgrammingError"),
    pytest.param(sqlite3.InterfaceError("Error binding parameter 1 - probably unsupported type."),
                 id="InterfaceError"),
    pytest.param(TypeError("a fault in our own code"), id="TypeError"),
    pytest.param(ValueError("a fault in our own code"), id="ValueError"),
    pytest.param(UnicodeEncodeError("utf-8", "x", 0, 1, "surrogates not allowed"),
                 id="UnicodeEncodeError"),
]


@pytest.mark.parametrize("error", NOT_THE_STORES)
def test_narrate_leaves_a_fault_that_is_not_the_store_s_a_traceback(
        tmp_path, capsys, monkeypatch, llm, error):
    """Our own fault, not the store refusing a write: a traceback, as in the dashboard, never
    worded as a refused save, and the notes stored before it are kept."""
    client = llm.client()
    db, ledger = _six_months_to_narrate(tmp_path, monkeypatch, capsys, client)
    _refusing_the_save_after_request(monkeypatch, client, 2, error)

    with pytest.raises(type(error)) as raised:
        main(["narrate", ledger, "--db", str(db), "--top", "4", "--no-model"])

    assert raised.value is error
    assert "refused" not in capsys.readouterr().out
    first, _ = _asked(client)
    assert _store(db, ledger).narrative_ids() == {first}


def test_narrate_reports_a_refused_key_once_and_stores_nothing(
        tmp_path, capsys, monkeypatch, llm):
    """The batch the CLI runs hands each note to keep; a refused key on the first request is
    still one error line, not a FAILED line for every queued entry."""

    class AuthenticationError(Exception):
        pass

    client = llm.client([AuthenticationError("401 invalid x-api-key")])
    db, ledger = _six_months_to_narrate(tmp_path, monkeypatch, capsys, client)

    assert main(["narrate", ledger, "--db", str(db), "--top", "4", "--no-model"]) == 1

    assert capsys.readouterr().out.endswith(
        "error: authentication failed on the first request: 401 invalid x-api-key\n")
    assert len(client.calls) == 1
    assert _store(db, ledger).narrative_ids() == set()


def test_narrate_prints_each_entry_id_on_one_line(tmp_path, capsys, monkeypatch):
    """Entry ids are ledger text: a line break in one must not forge a line of the CLI's own."""
    from ledgerlens import cli
    from ledgerlens.narrate import NarrationResult

    forged = "JE-1\nerror: forged"
    result = NarrationResult(narratives={}, failures={forged: "the store refused it"},
                             model="claude-opus-5", entries_requested=3)
    # Assigned after construction, so the test also runs on code without these fields.
    result.stopped_at, result.not_requested = forged, 2

    class Batch:
        def __init__(self, **kwargs):
            pass

        def narrate(self, *args, **kwargs):
            return result

    monkeypatch.chdir(tmp_path)
    main(["generate", "--start", "2024-01-01", "--end", "2024-06-30",
          "--out-dir", str(tmp_path)])
    capsys.readouterr()
    monkeypatch.setattr(cli, "Narrator", Batch)

    main(["narrate", str(tmp_path / "ledger.csv"), "--db", str(tmp_path / "review.sqlite"),
          "--no-model"])

    out = capsys.readouterr().out
    assert "\n  FAILED JE-1 error: forged: the store refused it\n" in out
    assert "\nStopped at JE-1 error: forged: the review database refused its note" in out
    assert not any(line.startswith("error: forged") for line in out.splitlines())


def test_report_attaches_an_existing_review_db_only(tmp_path, capsys):
    from ledgerlens.ingest import ledger_identity, load_csv
    from ledgerlens.review import Decision, ReviewStore

    main(["generate", "--start", "2024-01-01", "--end", "2024-06-30",
          "--out-dir", str(tmp_path)])
    capsys.readouterr()
    missing = tmp_path / "absent.sqlite"
    main(["report", str(tmp_path / "ledger.csv"), "--no-model", "--db", str(missing),
          "--out", str(tmp_path / "a.xlsx")])
    assert "without review columns" in capsys.readouterr().out
    assert not missing.exists()  # a report must not create a review database

    db, csv = tmp_path / "review.sqlite", str(tmp_path / "ledger.csv")
    ident = ledger_identity(load_csv(csv), csv)
    ReviewStore(db, ident).record(Decision("JE-2024-000001", "dismiss", "ana"))
    other = ReviewStore(db, "csv:" + "b" * 64)  # another ledger's decisions, same file
    for entry in ("JE-2024-000001", "JE-2024-000002"):
        other.record(Decision(entry, "escalate", "bo"))
    code = main(["report", str(tmp_path / "ledger.csv"), "--no-model", "--db", str(db),
                 "--out", str(tmp_path / "b.xlsx")])
    assert code == 0
    # The workpaper's review section is this ledger's, and the other ledger is only counted.
    import openpyxl

    sheet = openpyxl.load_workbook(tmp_path / "b.xlsx")["Summary"]
    summary = {row[0].value: row[1].value for row in sheet.iter_rows() if row[0].value}
    assert summary["Review rows for ledger"] == ident
    assert summary["Decisions recorded"] == 1
    assert summary["  dismiss"] == 1 and "  escalate" not in summary
    assert summary["Other ledgers in this database (not shown)"] == (
        "1 ledger(s): 0 narrated, 2 decided entries")


def test_report_writes_the_workpaper_when_the_ledger_and_the_store_hold_a_control_character(
        tmp_path, capsys):
    """A vertical tab (Word's line break, pasted into a note) in a ledger cell, a decision's note
    or a note's summary made `report` raise openpyxl's IllegalCharacterError, and the review
    store is append-only: the text could not be edited out, and `report --db` stopped until a
    later decision or a rewritten note took its place in the workpaper. The characters are
    built with chr(), never typed as escapes."""
    import openpyxl
    import pandas as pd

    from ledgerlens import jets
    from ledgerlens.ingest import ledger_identity, load_csv
    from ledgerlens.report import UNWRITABLE_NOTE
    from ledgerlens.review import Decision, ReviewStore

    vt, us = chr(11), chr(31)
    main(["generate", "--start", "2024-01-01", "--end", "2024-03-31", "--out-dir", str(tmp_path)])
    capsys.readouterr()
    csv = tmp_path / "ledger.csv"
    lines = pd.read_csv(csv, dtype=str, keep_default_na=False)
    manual = lines.loc[lines["source"] == "Manual", "entry_id"].iloc[0]
    lines.loc[lines["entry_id"] == manual, "created_by"] = "ana" + vt + "x"
    lines.to_csv(csv, index=False)
    ledger = load_csv(csv)
    db = tmp_path / "review.sqlite"
    store = ReviewStore(db, ledger_identity(ledger, str(csv)))
    store.record(Decision(manual, "dismiss", "ana", "checked" + vt + "fine"))
    store.save_narrative(manual, {"summary": "Keyed" + us + "late", "why_flagged": "w",
                                  "evidence_to_request": ["x"], "suggested_control": "c",
                                  "confidence": "low"}, model="claude-test")
    xlsx = tmp_path / "wp.xlsx"
    assert main(["report", str(csv), "--no-model", "--db", str(db), "--top", "5000",
                 "--out", str(xlsx)]) == 0
    assert "Workpaper written" in capsys.readouterr().out

    book = openpyxl.load_workbook(xlsx)
    rows = list(book["Exceptions"].iter_rows(values_only=True))
    col = rows[0].index
    row = next(r for r in rows[1:] if r[col("entry_id")] == manual)
    assert (row[col("created_by")], row[col("note")], row[col("narrative")]) == (
        "ana[U+000B]x", "checked[U+000B]fine", "Keyed[U+001F]late")
    assert "ana[U+000B]x" in row[col("reasons")] and vt not in row[col("reasons")]
    flags = jets.run_all(ledger)
    reasons = flags.loc[flags["entry_id"] == manual, "reason"]
    n, quoting = int(reasons.str.count(vt).sum()), int(reasons.str.contains(vt).sum())
    assert n >= 1  # JET-12 quotes the user of a manual entry off the approver list
    summary = {r[0]: r[1] for r in book["Summary"].iter_rows(values_only=True) if r[0]}
    # The user, the reasons, the note and the narrative on Exceptions; each quoting reason on
    # All flags.
    assert summary["Characters a cell cannot hold"] == (
        f"{3 + 2 * n} in {4 + quoting} cell(s), each shown as its code point (see Methodology)")
    methodology = " ".join(str(c.value) for r in book["Methodology"].iter_rows() for c in r if c.value)
    assert " ".join(UNWRITABLE_NOTE.split()) in " ".join(methodology.split())


def test_eval_narratives_select_writes_a_skeleton_and_will_not_clobber_it(tmp_path, capsys):
    main(["generate", "--start", "2024-01-01", "--end", "2024-06-30",
          "--out-dir", str(tmp_path)])
    capsys.readouterr()
    ledger, labels = str(tmp_path / "ledger.csv"), str(tmp_path / "labels.csv")
    cases = tmp_path / "cases.json"

    assert main(["eval-narratives", ledger, "--select", "--cases", str(cases)]) == 2  # no labels
    assert main(["eval-narratives", ledger, "--select", "--labels", labels,
                 "--cases", str(cases)]) == 0
    payload = json.loads(cases.read_text())
    assert payload["cases"] and all("must_mention" in c for c in payload["cases"])
    assert main(["eval-narratives", ledger, "--select", "--labels", labels,
                 "--cases", str(cases)]) == 2  # exists, no --overwrite


def test_eval_narratives_defaults_to_a_dated_runs_dir_and_regrades_the_newest(
        tmp_path, capsys, monkeypatch, llm):
    from ledgerlens import cli
    from ledgerlens.ingest import load_csv
    from ledgerlens.narrate import DEFAULT_MODEL, Narrator

    monkeypatch.chdir(tmp_path)
    main(["generate", "--start", "2024-01-01", "--end", "2024-06-30",
          "--out-dir", str(tmp_path)])
    ledger, labels = str(tmp_path / "ledger.csv"), str(tmp_path / "labels.csv")
    # The default runs directory is for the default ledger only. Declaring this
    # six-month ledger to be it keeps the test off the 10,000-line one (the pin
    # test covers the real constant, CSV round trip included).
    monkeypatch.setattr(cli.narrative_eval, "DEFAULT_LEDGER_SHA256",
                        cli.narrative_eval.ledger_digest(load_csv(ledger)))
    cases, report = tmp_path / "cases.json", tmp_path / "report.md"
    main(["eval-narratives", ledger, "--select", "--labels", labels, "--cases", str(cases)])
    capsys.readouterr()
    client = llm.client()
    monkeypatch.setattr(cli, "Narrator", lambda **kw: Narrator(client=client, **kw))
    argv = ["eval-narratives", ledger, "--cases", str(cases), "--out", str(report), "--limit", "2"]

    # Nothing to re-grade yet is an error that names the flag, not a fresh paid run,
    # whether the directory is defaulted or mistyped; and a re-grade cannot start over.
    assert main(argv + ["--regrade"]) == 2
    assert "runs-dir" in capsys.readouterr().out
    assert main(argv + ["--regrade", "--runs-dir", str(tmp_path / "typo")]) == 2
    assert "nothing to re-grade" in capsys.readouterr().out
    with pytest.raises(SystemExit) as refused:
        main(argv + ["--regrade", "--no-resume"])
    assert refused.value.code == 2
    assert client.calls == []

    assert main(argv) == 0
    runs = sorted((tmp_path / "evals" / "narratives" / "runs").iterdir())
    assert len(runs) == 1 and runs[0].name.endswith(f"-{DEFAULT_MODEL}")
    assert len((runs[0] / "results.jsonl").read_text().splitlines()) == 2
    assert "evals/narratives/runs/" in report.read_text()

    # A re-grade finds that directory without being told, and calls nothing.
    assert main(argv + ["--regrade"]) == 0
    assert len(client.calls) == 2
    assert "re-graded" in report.read_text()

    # Only the expected refusals become exit 2; anything else is a bug and surfaces.
    def boom(*args, **kwargs):
        raise ValueError("boom")
    monkeypatch.setattr(cli.narrative_eval, "run_eval", boom)
    with pytest.raises(ValueError, match="boom"):
        main(argv + ["--regrade"])


def test_eval_narratives_keeps_other_ledgers_out_of_the_committed_paths(tmp_path, capsys,
                                                                       monkeypatch, llm):
    """Rule 1 at the point of writing: another ledger needs its own --runs-dir and --cases."""
    from ledgerlens import cli
    from ledgerlens.ingest import load_csv
    from ledgerlens.narrate import Narrator

    monkeypatch.chdir(tmp_path)
    main(["generate", "--start", "2024-01-01", "--end", "2024-06-30",
          "--out-dir", str(tmp_path)])
    ledger, labels = str(tmp_path / "ledger.csv"), str(tmp_path / "labels.csv")
    capsys.readouterr()

    assert main(["eval-narratives", ledger, "--select", "--labels", labels]) == 2  # default --cases
    assert "default synthetic ledger" in capsys.readouterr().out
    assert not (tmp_path / "evals").exists()
    cases = tmp_path / "cases.json"
    assert main(["eval-narratives", ledger, "--select", "--labels", labels,
                 "--cases", str(cases)]) == 0
    capsys.readouterr()

    client = llm.client()
    monkeypatch.setattr(cli, "Narrator", lambda **kw: Narrator(client=client, **kw))
    argv = ["eval-narratives", ledger, "--cases", str(cases), "--out", str(tmp_path / "r.md"),
            "--limit", "2"]
    assert main(argv) == 2  # default --runs-dir would be the committed directory
    out = capsys.readouterr().out
    assert "default synthetic ledger" in out and "runs" in out
    assert client.calls == [] and not (tmp_path / "evals").exists()
    # Nor does spelling a committed path out, an empty one, or the report's default.
    for spelled in (["--runs-dir", "evals/narratives/runs/2026-10-01-claude-x"],
                    ["--runs-dir", "./evals/narratives/runs/x"], ["--runs-dir", "docs"]):
        assert main(argv + spelled) == 2, spelled
        assert "committed" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(argv + ["--runs-dir", ""])
    capsys.readouterr()
    no_out = [a for a in argv if a not in ("--out", str(tmp_path / "r.md"))]
    assert main(no_out + ["--runs-dir", str(tmp_path / "runs")]) == 2  # docs/narrative-eval.md
    assert "the report" in capsys.readouterr().out
    assert main(["eval-narratives", ledger, "--select", "--labels", labels,
                 "--cases", "./evals/narratives/cases.json", "--overwrite"]) == 2
    capsys.readouterr()
    assert client.calls == []
    assert not (tmp_path / "evals").exists() and not (tmp_path / "docs").exists()

    assert main(argv + ["--runs-dir", str(tmp_path / "runs")]) == 0
    out = capsys.readouterr().out
    assert "not the default synthetic ledger" in out
    rows = [json.loads(line) for line in (tmp_path / "runs" / "results.jsonl").read_text().splitlines()]
    digest = cli.narrative_eval.ledger_digest(load_csv(ledger))
    assert digest != cli.narrative_eval.DEFAULT_LEDGER_SHA256
    assert len(rows) == 2 and all(r["ledger_sha256"] == digest for r in rows)
    assert "not the default synthetic ledger" in (tmp_path / "r.md").read_text()


def test_eval_narratives_names_a_missing_or_damaged_case_file(tmp_path, capsys):
    """Run from a directory that is not the checkout, the default case path is missing: a
    message and exit 2, not a traceback; a file that is not a case set likewise."""
    main(["generate", "--start", "2024-01-01", "--end", "2024-06-30",
          "--out-dir", str(tmp_path)])
    capsys.readouterr()
    common = ["eval-narratives", str(tmp_path / "ledger.csv"),
              "--runs-dir", str(tmp_path / "runs"), "--out", str(tmp_path / "report.md")]
    assert main(common + ["--cases", str(tmp_path / "missing.json")]) == 2
    assert "case file not found" in capsys.readouterr().out
    (tmp_path / "damaged.json").write_text("{not json")
    assert main(common + ["--cases", str(tmp_path / "damaged.json")]) == 2
    assert "damaged.json" in capsys.readouterr().out

    # Every case the loader refuses is a message too, whatever the reason.
    good = {"entry_id": "JE-2024-000001", "archetype": "a", "tests_fired": "JET-01",
            "why_chosen": "w"}
    refused = {
        "a pattern that is not a regex": {"cases": [{**good, "must_mention": ["1,?322("]}]},
        "a misspelt key": {"cases": [{**good, "overides": {}}]},
        "a missing field": {"cases": [{"entry_id": "JE-2024-000001"}]},
        "no case list": {"about": "x"},
        "a list, not an object": [good],
        "overrides that are not an object": {"cases": [{**good, "overrides": 5}]},
        "overrides that are null": {"cases": [{**good, "overrides": None}]},
        "a pattern list that is a string": {"cases": [{**good, "must_mention": "1,322"}]},
    }
    for why, payload in refused.items():
        (tmp_path / "refused.json").write_text(json.dumps(payload))
        assert main(common + ["--cases", str(tmp_path / "refused.json")]) == 2, why
        out = capsys.readouterr().out
        assert out.startswith("error:") and "refused.json" in out, why
    assert main(common + ["--cases", str(tmp_path)]) == 2  # a directory
    assert capsys.readouterr().out.startswith("error:")


def test_eval_narratives_checks_override_lines_before_narrating_anything(
        tmp_path, capsys, monkeypatch, llm):
    """An override on a line the entry lacks is a stale case set, not a traceback mid-run."""
    from ledgerlens import cli
    from ledgerlens.ingest import load_csv
    from ledgerlens.narrate import Narrator

    monkeypatch.chdir(tmp_path)
    main(["generate", "--start", "2024-01-01", "--end", "2024-06-30", "--out-dir", str(tmp_path)])
    ledger, labels = str(tmp_path / "ledger.csv"), str(tmp_path / "labels.csv")
    cases = tmp_path / "cases.json"
    main(["eval-narratives", ledger, "--select", "--labels", labels, "--cases", str(cases)])
    payload = json.loads(cases.read_text())
    last = payload["cases"][-1]
    beyond = int(load_csv(ledger).query("entry_id == @last['entry_id']")["line_no"].max()) + 1
    last["overrides"] = {"lines": {str(beyond): {"description": "an extra line"}}}
    cases.write_text(json.dumps(payload))
    client = llm.client()
    monkeypatch.setattr(cli, "Narrator", lambda **kw: Narrator(client=client, **kw))
    capsys.readouterr()

    assert main(["eval-narratives", ledger, "--cases", str(cases), "--out", str(tmp_path / "r.md"),
                 "--runs-dir", str(tmp_path / "runs")]) == 2
    out = capsys.readouterr().out
    assert f"{last['entry_id']}: no line {beyond} to override" in out
    assert client.calls == [] and not (tmp_path / "runs" / "results.jsonl").exists()


def test_eval_narratives_rejects_a_limit_below_one(capsys):
    """--limit 0 must not mean "every case", which is a paid run."""
    with pytest.raises(SystemExit) as refused:
        main(["eval-narratives", "x.csv", "--limit", "0"])
    assert refused.value.code == 2
    assert "at least 1" in capsys.readouterr().err


def test_eval_narratives_grades_the_cases_and_writes_the_report(tmp_path, capsys, monkeypatch,
                                                                 llm):
    from ledgerlens import cli
    from ledgerlens.narrate import Narrator

    monkeypatch.chdir(tmp_path)
    main(["generate", "--start", "2024-01-01", "--end", "2024-06-30",
          "--out-dir", str(tmp_path)])
    ledger, labels = str(tmp_path / "ledger.csv"), str(tmp_path / "labels.csv")
    cases = tmp_path / "cases.json"
    main(["eval-narratives", ledger, "--select", "--labels", labels, "--cases", str(cases)])
    capsys.readouterr()
    client = llm.client()
    monkeypatch.setattr(cli, "Narrator", lambda **kw: Narrator(client=client, **kw))

    report, runs = tmp_path / "report.md", tmp_path / "runs"
    argv = ["eval-narratives", ledger, "--cases", str(cases), "--out", str(report),
            "--runs-dir", str(runs), "--limit", "3"]
    code = main(argv)
    out = capsys.readouterr().out
    assert code == 0, out
    assert "Graded 3/3" in out
    assert report.read_text().startswith("# Narrative eval")
    rows = [json.loads(line) for line in (runs / "results.jsonl").read_text().splitlines()]
    assert len(rows) == 3
    assert len(client.calls) == 3

    # Every row and the report say which case file graded them; the report also
    # carries the grader's history and the constant-answer confidence baseline.
    digest = hashlib.sha256(cases.read_bytes()).hexdigest()
    assert all(r["cases_sha256"] == digest for r in rows)
    text = report.read_text()
    assert digest in text and "## Grader notes" in text and "Confidence baseline" in text

    # Editing a band after the run: a plain re-grade is refused, an explicit one is disclosed.
    payload = json.loads(cases.read_text())
    payload["cases"][0]["expected_confidence"] = ["low"]
    cases.write_text(json.dumps(payload))
    assert main(argv + ["--regrade"]) == 2
    assert "allow-cases-change" in capsys.readouterr().out
    assert main(argv + ["--regrade", "--allow-cases-change"]) == 0
    assert len(client.calls) == 3  # neither re-grade called the API
    text = report.read_text()
    assert "Provenance note" in text and digest in text
    assert hashlib.sha256(cases.read_bytes()).hexdigest() in text

    # Starting over into a directory that holds rows is refused, not overwritten.
    assert main(argv + ["--no-resume"]) == 2
    assert "never deleted" in capsys.readouterr().out
    assert len(client.calls) == 3


def test_narrate_and_report_refuse_a_database_they_cannot_open_without_a_traceback(
        tmp_path, capsys, monkeypatch):
    import sqlite3

    from ledgerlens.review import ReviewStore

    monkeypatch.chdir(tmp_path)
    main(["generate", "--start", "2024-01-01", "--end", "2024-03-31", "--out-dir", str(tmp_path)])
    ledger, out = str(tmp_path / "ledger.csv"), str(tmp_path / "w.xlsx")
    future = tmp_path / "future.sqlite"
    ReviewStore(future, "csv:" + "a" * 64)
    with sqlite3.connect(str(future)) as raw:
        raw.execute("PRAGMA user_version = 99")
    capsys.readouterr()

    assert main(["report", ledger, "--no-model", "--db", str(future), "--out", out]) == 2
    assert "newer LedgerLens" in capsys.readouterr().out
    # narrate opens the store before it builds an API client, so this needs no key.
    assert main(["narrate", ledger, "--no-model", "--db", str(future)]) == 2
    assert "newer LedgerLens" in capsys.readouterr().out
    assert main(["adopt-legacy", ledger, "--db", str(future)]) == 2
    assert "newer LedgerLens" in capsys.readouterr().out

    notes = tmp_path / "notes.sqlite"
    notes.write_text("not a database\n")
    assert main(["report", ledger, "--no-model", "--db", str(notes), "--out", out]) == 2
    assert "not a SQLite database" in capsys.readouterr().out
    assert notes.read_text() == "not a database\n"


def test_narrate_and_adopt_legacy_refuse_a_database_path_that_cannot_be_used(
        tmp_path, capsys, monkeypatch):
    """Both show a RuntimeError from the store's open as one `error:` line, and the open let
    two cases through as raw errors, a traceback here: a folder that cannot be made (its own
    parent is a file), which `narrate` met, and an empty file that is read-only, which both
    did (`adopt-legacy` refuses a path that does not exist before it opens anything)."""
    monkeypatch.chdir(tmp_path)
    main(["generate", "--start", "2024-01-01", "--end", "2024-03-31", "--out-dir", str(tmp_path)])
    ledger = str(tmp_path / "ledger.csv")
    blocker = tmp_path / "a-file"
    blocker.write_text("x")
    under_a_file = str(blocker / "review.sqlite")
    # narrate opens the store before it builds an API client, so none of this needs a key.
    cases = [(["narrate", ledger, "--no-model", "--db", under_a_file], "cannot be made"),
             (["adopt-legacy", ledger, "--db", under_a_file], "no review database at")]
    if not (hasattr(os, "geteuid") and os.geteuid() == 0):  # root writes to a read-only file
        empty = tmp_path / "empty.sqlite"
        empty.write_bytes(b"")
        empty.chmod(0o444)
        refused = "attempt to write a readonly database"
        cases += [(["narrate", ledger, "--no-model", "--db", str(empty)], refused),
                  (["adopt-legacy", ledger, "--db", str(empty)], refused)]
    capsys.readouterr()

    for command, reason in cases:
        assert main(command) == 2
        out = capsys.readouterr().out
        assert out.count("error: ") == 1 and reason in out, out


def test_narrate_files_each_ledger_under_its_own_identity(tmp_path, capsys, monkeypatch, llm):
    """Two ledgers that share entry ids share one database and never each other's notes."""
    from ledgerlens import cli
    from ledgerlens.ingest import ledger_identity, load_csv
    from ledgerlens.narrate import Narrator
    from ledgerlens.review import ReviewStore

    monkeypatch.chdir(tmp_path)
    client = llm.client()
    monkeypatch.setattr(cli, "Narrator", lambda **kw: Narrator(client=client, **kw))
    db = tmp_path / "review.sqlite"
    ledgers = []
    for end in ("2024-03-31", "2024-06-30"):
        out = tmp_path / end
        main(["generate", "--start", "2024-01-01", "--end", end, "--out-dir", str(out)])
        ledgers.append(str(out / "ledger.csv"))
    capsys.readouterr()
    for ledger in ledgers:
        assert main(["narrate", ledger, "--db", str(db), "--top", "4", "--no-model"]) == 0
        out = capsys.readouterr().out
        assert "Skipped" not in out  # the second ledger's run starts from nothing of its own
    identities = [ledger_identity(load_csv(path), path) for path in ledgers]
    assert identities[0] != identities[1]
    for ident in identities:
        assert len(ReviewStore(db, ident).narrative_ids()) == 4
    assert ReviewStore(db, identities[0]).ledgers()["ledger_id"].tolist() == sorted(identities)
    assert len(client.calls) == 8


def test_adopt_legacy_says_so_when_the_file_refuses_the_copy(tmp_path, capsys, monkeypatch):
    """A read-only file that holds rows to adopt opens (the open writes nothing to a current
    file) and then refuses the copy: an OperationalError, a traceback. One `error:` line,
    and nothing adopted. A statement of ours the driver would not run is still a fault."""
    from ledgerlens import cli
    from ledgerlens.ingest import ledger_identity, load_csv
    from ledgerlens.review import ReviewStore

    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root writes to a read-only file")
    monkeypatch.chdir(tmp_path)
    main(["generate", "--start", "2024-01-01", "--end", "2024-03-31", "--out-dir", str(tmp_path)])
    ledger, db = str(tmp_path / "ledger.csv"), tmp_path / "review.sqlite"
    identity = ledger_identity(load_csv(ledger), ledger)
    ReviewStore(db, identity)
    with sqlite3.connect(str(db)) as raw:  # a note from before ledgers were keyed
        raw.execute("INSERT INTO narratives (entry_id, summary, generated_at, ledger_id) VALUES "
                    "('JE-2024-000001', 'old', '2026-09-23T00:00:00+00:00', 'legacy')")
    raw.close()
    db.chmod(0o444)
    capsys.readouterr()

    assert main(["adopt-legacy", ledger, "--db", str(db)]) == 2

    assert capsys.readouterr().out == (
        f"error: {db} refused the copy, so nothing was adopted "
        "(OperationalError: attempt to write a readonly database)\n")
    db.chmod(0o644)
    assert ReviewStore(db, identity).narrative_ids() == set()

    def faulty(self, entry_ids=None):
        raise sqlite3.ProgrammingError("You can only execute one statement at a time.")

    monkeypatch.setattr(cli.ReviewStore, "adopt_legacy", faulty)
    with pytest.raises(sqlite3.ProgrammingError):
        main(["adopt-legacy", ledger, "--db", str(db)])


def test_adopt_legacy_s_refusal_is_one_line_whatever_refused_the_copy(tmp_path, capsys, monkeypatch):
    """The line quotes a path as typed and SQLite's own text, so both go through one_line.
    And a refusal is the store's whatever its kind: a lock another program holds, through
    SQLite itself, or an integrity error."""
    from contextlib import closing

    from ledgerlens import cli
    from ledgerlens.ingest import ledger_identity, load_csv
    from ledgerlens.review import ReviewStore
    from ledgerlens.summary import one_line

    monkeypatch.chdir(tmp_path)
    main(["generate", "--start", "2024-01-01", "--end", "2024-03-31", "--out-dir", str(tmp_path)])
    ledger, db = str(tmp_path / "ledger.csv"), tmp_path / "two\nlines.sqlite"
    identity = ledger_identity(load_csv(ledger), ledger)
    ReviewStore(db, identity)
    with sqlite3.connect(str(db)) as raw:  # a note from before ledgers were keyed
        raw.execute("INSERT INTO narratives (entry_id, summary, generated_at, ledger_id) VALUES "
                    "('JE-2024-000001', 'old', '2026-09-23T00:00:00+00:00', 'legacy')")
    raw.close()
    capsys.readouterr()
    shown = one_line(str(db))
    assert "\n" in str(db) and "\n" not in shown

    # The lock is real; only SQLite's five-second wait for it is shortened.
    connect = sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: connect(*a, **{"timeout": 0.05, **k}))
    with closing(sqlite3.connect(str(db), isolation_level=None)) as holder:
        holder.execute("BEGIN IMMEDIATE")  # a writer mid-transaction: readers get in, the copy does not
        assert main(["adopt-legacy", ledger, "--db", str(db)]) == 2
        holder.execute("ROLLBACK")
    assert capsys.readouterr().out == (
        f"error: {shown} refused the copy, so nothing was adopted "
        "(OperationalError: database is locked)\n")
    monkeypatch.setattr(sqlite3, "connect", connect)

    def refused(self, entry_ids=None):
        raise sqlite3.IntegrityError("UNIQUE constraint failed:\n narratives.id")

    monkeypatch.setattr(cli.ReviewStore, "adopt_legacy", refused)
    assert main(["adopt-legacy", ledger, "--db", str(db)]) == 2
    assert capsys.readouterr().out == (
        f"error: {shown} refused the copy, so nothing was adopted "
        "(IntegrityError: UNIQUE constraint failed: narratives.id)\n")
    assert ReviewStore(db, identity).narrative_ids() == set()


def test_narrate_refuses_to_ignore_legacy_rows_unless_told_to(tmp_path, capsys, monkeypatch, llm):
    """Rows from before ledgers were keyed are adopted or set aside on purpose, never bought again."""
    import sqlite3

    from ledgerlens import cli
    from ledgerlens.ingest import ledger_identity, load_csv
    from ledgerlens.narrate import Narrator
    from ledgerlens.review import ReviewStore

    monkeypatch.chdir(tmp_path)
    main(["generate", "--start", "2024-01-01", "--end", "2024-03-31", "--out-dir", str(tmp_path)])
    ledger, db = str(tmp_path / "ledger.csv"), tmp_path / "review.sqlite"
    ReviewStore(db, ledger_identity(load_csv(ledger), ledger))
    with sqlite3.connect(str(db)) as raw:  # a note from before ledgers were keyed
        raw.execute("INSERT INTO narratives (entry_id, summary, generated_at, ledger_id) VALUES "
                    "('JE-2024-000001', 'old', '2026-09-23T00:00:00+00:00', 'legacy')")
    client = llm.client()
    monkeypatch.setattr(cli, "Narrator", lambda **kw: Narrator(client=client, **kw))
    capsys.readouterr()

    # The refusal comes before anything is narrated: asked for four notes, it buys none.
    assert main(["narrate", ledger, "--db", str(db), "--top", "4", "--no-model"]) == 2
    out = capsys.readouterr().out
    assert "adopt-legacy" in out and client.calls == []
    assert ReviewStore(db, ledger_identity(load_csv(ledger), ledger)).narrative_ids() == set()
    fresh = tmp_path / "fresh.sqlite"
    ReviewStore(fresh, ledger_identity(load_csv(ledger), ledger))
    assert main(["adopt-legacy", ledger, "--db", str(fresh)]) == 0  # no legacy rows at all
    assert "Nothing to adopt" in capsys.readouterr().out
    assert main(["adopt-legacy", ledger, "--db", str(tmp_path / "absent.sqlite")]) == 2
    assert main(["adopt-legacy", ledger, "--db", str(db)]) == 0
    assert "Adopted 1 narrative(s) and 0 decision(s)" in capsys.readouterr().out
    assert main(["adopt-legacy", ledger, "--db", str(db)]) == 2
    assert "already holds" in capsys.readouterr().out
    assert main(["narrate", ledger, "--db", str(db), "--top", "0", "--no-model"]) == 0
    assert "Skipped 1" in capsys.readouterr().out

    # Rows for entries this ledger does not have are refused; the ledger may
    # then start from scratch when told so.
    other = tmp_path / "other.sqlite"
    ReviewStore(other, ledger_identity(load_csv(ledger), ledger))
    with sqlite3.connect(str(other)) as raw:
        raw.execute("INSERT INTO narratives (entry_id, summary, generated_at, ledger_id) VALUES "
                    "('JE-9999-000001', 'stray', '2026-09-23T00:00:00+00:00', 'legacy')")
    assert main(["adopt-legacy", ledger, "--db", str(other)]) == 2
    assert "not in this ledger" in capsys.readouterr().out
    assert main(["narrate", ledger, "--db", str(other), "--top", "1", "--no-model",
                 "--ignore-legacy"]) == 0
    assert len(client.calls) == 1  # told to start from scratch, it narrates
    assert len(ReviewStore(other, ledger_identity(load_csv(ledger), ledger)).narrative_ids()) == 1


@pytest.mark.parametrize("payload", ['{"ledger_id": "qbo 123"}', ""])
def test_a_malformed_identity_sidecar_stops_every_command_with_a_message(
        tmp_path, capsys, monkeypatch, payload):
    """A sidecar that names no ledger is never guessed around, and never a traceback."""
    from ledgerlens.review import ReviewStore

    monkeypatch.chdir(tmp_path)
    main(["generate", "--start", "2024-01-01", "--end", "2024-03-31", "--out-dir", str(tmp_path)])
    ledger, db = str(tmp_path / "ledger.csv"), tmp_path / "review.sqlite"
    ReviewStore(db, "csv:" + "a" * 64)
    (tmp_path / "ledger.identity.json").write_text(payload)
    capsys.readouterr()
    for argv in (["narrate", ledger, "--no-model", "--top", "0", "--db", str(db)],
                 ["report", ledger, "--no-model", "--db", str(db), "--out", str(tmp_path / "w.xlsx")],
                 ["adopt-legacy", ledger, "--db", str(db)]):
        assert main(argv) == 2, argv[0]
        out = capsys.readouterr().out
        assert "error:" in out and "ledger.identity.json" in out, argv[0]


# --- QuickBooks Online: pull-qbo and qbo-auth (offline) ---------------------------

QBO_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "qbo"
QBO_ENV = {"QBO_CLIENT_ID": "CLIENT-ID", "QBO_CLIENT_SECRET": "CLIENT-SECRET",
           "QBO_ENVIRONMENT": "sandbox"}
QBO_PERIOD = ["--start", "2026-07-01", "--end", "2026-09-30"]  # the recorded sandbox quarter


@pytest.fixture
def qbo_env(tmp_path, monkeypatch):
    """A clean QuickBooks environment: no .env in the working directory, no QBO_* leaking in
    from the shell, and a token directory outside any git checkout."""
    from ledgerlens.connectors.tokens import repository_root

    if repository_root(tmp_path) is not None:
        pytest.skip(f"{tmp_path} is inside a git repository")
    monkeypatch.chdir(tmp_path)
    for name in ("QBO_CLIENT_ID", "QBO_CLIENT_SECRET", "QBO_ENVIRONMENT", "QBO_REALM_ID",
                 "QBO_REDIRECT_URI", "QBO_TIMEZONE", "LEDGERLENS_TOKEN_DIR"):
        monkeypatch.delenv(name, raising=False)
    tokens = tmp_path / "tokens"
    monkeypatch.setenv("LEDGERLENS_TOKEN_DIR", str(tokens))
    return SimpleNamespace(root=tmp_path, tokens=tokens, set=lambda **kv: [
        monkeypatch.setenv(k, v) for k, v in {**QBO_ENV, **kv}.items()])


def test_pull_qbo_from_fixtures_writes_a_ledger_every_command_reads(qbo_env, capsys):
    out = qbo_env.root / "data" / "qbo-ledger.csv"
    code = main(["pull-qbo", *QBO_PERIOD, "--fixtures", str(QBO_FIXTURES / "pull"), "--out", str(out)])
    printed = capsys.readouterr().out
    assert code == 0, printed
    assert "Wrote 297 lines / 116 entries" in printed
    assert "Identity qbo:sandbox-fixtures written to" in printed
    assert "small population" not in printed and "not used" not in printed  # 116 entries
    sidecar = out.with_suffix(".identity.json")
    assert json.loads(sidecar.read_text())["ledger_id"] == "qbo:sandbox-fixtures"
    assert main(["test", str(out)]) == 0
    # the sandbox's round $25,000 opening-balance journal entry: a round amount (JET-01) keyed
    # by hand by a user not on the generator's approver list (JET-12)
    top = capsys.readouterr().out.split("Top 10 by risk score:")[1]
    assert re.search(r"QBO-JournalEntry-8 .*JET-01.*JET-12.*\$25,000\.00", top)
    assert main(["report", str(out), "--no-model", "--out", str(qbo_env.root / "wp.xlsx")]) == 0


def test_a_pull_below_the_small_population_line_says_the_tiers_need_more(qbo_env, capsys, monkeypatch):
    from ledgerlens.connectors import qbo

    monkeypatch.setattr(qbo, "SMALL_LEDGER", 117)  # the recorded quarter holds 116 entries
    assert main(["pull-qbo", *QBO_PERIOD, "--fixtures", str(QBO_FIXTURES / "pull"),
                 "--out", str(qbo_env.root / "data" / "q.csv")]) == 0
    assert "Warning: 116 entries is a small population" in capsys.readouterr().out


@pytest.mark.parametrize("argv, env, expected", [
    (["--start", "2025-12-31", "--end", "2025-10-01"], {}, "is after --end"),
    ([], None, "missing QBO_CLIENT_ID, QBO_CLIENT_SECRET"),
    ([], {"QBO_ENVIRONMENT": "production", "QBO_REALM_ID": "1"}, "--allow-production"),
    (["--record", "rec"], {"QBO_ENVIRONMENT": "production", "QBO_REALM_ID": "1"}, "only sandbox data"),
    ([], {}, "no realm id"),
    ([], {"QBO_REALM_ID": "4620816365"}, "no tokens for sandbox company 4620816365.*qbo-auth"),
    (["--out", "data/ledger.txt"], {}, "must be a .csv file"),
    (["--realm-id", "_x"], {}, "not letters, digits"),
    ([], {"QBO_REALM_ID": "12 34"}, "not letters, digits"),
])
def test_pull_qbo_refuses_what_it_cannot_do_with_a_message(qbo_env, capsys, argv, env, expected):
    if env is not None:
        qbo_env.set(**env)
    args = ["pull-qbo", "--start", "2025-10-01", "--end", "2025-12-31", *argv]
    if "--start" in argv:
        args = ["pull-qbo", *argv]
    assert main(args) == 2
    assert re.search(expected, capsys.readouterr().out)
    assert not (qbo_env.root / "data" / "qbo-ledger.csv").exists()


def _stored_tokens(qbo_env, realm="4620816365"):
    from ledgerlens.connectors.tokens import Tokens, TokenStore

    store = TokenStore.for_realm("sandbox", realm, qbo_env.tokens)
    store.save(Tokens.issued("STORED-ACCESS", "STORED-REFRESH", 3600, 86400, realm, "sandbox"))
    return store


def test_a_live_pull_uses_the_stored_tokens_and_records_sanitized_fixtures(qbo_env, capsys, monkeypatch):
    """The live path end to end, with the network replaced by the pull fixtures: the realm
    comes from the only token file, and --record writes fixtures that replay the same pull."""
    from ledgerlens.connectors import qbo

    qbo_env.set()
    _stored_tokens(qbo_env)
    live = qbo.RecordedTransport(QBO_FIXTURES / "pull")
    monkeypatch.setattr(qbo, "default_transport", lambda: live)
    recorded = qbo_env.root / "recorded"
    code = main(["pull-qbo", *QBO_PERIOD, "--record", str(recorded)])
    printed = capsys.readouterr().out
    assert code == 0, printed
    assert "Identity qbo:4620816365" in printed and "Recorded 3 sanitized fixture(s)" in printed
    assert "STORED-ACCESS" not in "".join(p.read_text() for p in recorded.glob("*.json"))
    first = (qbo_env.root / "data" / "qbo-ledger.csv").read_text()
    (qbo_env.root / "data" / "qbo-ledger.csv").unlink()
    assert main(["pull-qbo", *QBO_PERIOD, "--realm-id", "4620816365", "--fixtures", str(recorded)]) == 0
    assert (qbo_env.root / "data" / "qbo-ledger.csv").read_text() == first
    assert "not used" not in capsys.readouterr().out
    assert main(["pull-qbo", *QBO_PERIOD, "--record", str(recorded)]) == 2
    assert "already holds fixtures" in capsys.readouterr().out


def _free_port() -> int:
    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_qbo_auth_signs_in_and_stores_the_tokens_privately(qbo_env, capsys, monkeypatch):
    import stat
    import threading
    import urllib.parse
    import urllib.request
    import webbrowser

    from ledgerlens.connectors import qbo

    port = _free_port()
    qbo_env.set(QBO_REDIRECT_URI=f"http://localhost:{port}/callback")
    monkeypatch.setattr(qbo, "default_transport",
                        lambda: qbo.RecordedTransport(QBO_FIXTURES / "auth"))
    visited = []

    def browser(url):  # the user signs in; Intuit redirects back with a code
        state = dict(urllib.parse.parse_qsl(url.split("?", 1)[1]))["state"]
        back = f"http://127.0.0.1:{port}/callback?" + urllib.parse.urlencode(
            {"code": "ONE-TIME-CODE", "state": state, "realmId": "4620816365"})
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        thread = threading.Thread(target=lambda: visited.append(direct.open(back, timeout=5).status))
        thread.start()
        threads.append(thread)
        return True

    threads = []
    monkeypatch.setattr(webbrowser, "open", browser)
    code = main(["qbo-auth", "--timeout", "10"])
    for thread in threads:
        thread.join(5)
    printed = capsys.readouterr().out
    assert code == 0, printed
    token_file = qbo_env.tokens / "qbo-sandbox-4620816365.json"
    assert stat.S_IMODE(token_file.stat().st_mode) == 0o600
    assert json.loads(token_file.read_text())["access_token"] == "TEST-ACCESS"
    assert "Add to .env: QBO_REALM_ID=4620816365" in printed
    for secret in ("TEST-ACCESS", "TEST-REFRESH", "ONE-TIME-CODE", "CLIENT-SECRET"):
        assert secret not in printed
    assert visited == [200]


def test_qbo_auth_times_out_without_writing_anything(qbo_env, capsys):
    qbo_env.set(QBO_REDIRECT_URI=f"http://localhost:{_free_port()}/callback")
    assert main(["qbo-auth", "--timeout", "0.3", "--no-browser"]) == 1
    assert "no sign-in arrived" in capsys.readouterr().out
    assert list(qbo_env.tokens.iterdir()) == []  # the private directory is made first; no tokens


def test_a_qbo_sidecar_keys_adopt_legacy_narrate_and_the_report(tmp_path, capsys, monkeypatch, llm):
    """A QuickBooks pull's ledger is filed under qbo:<realm> on every surface that writes or
    reads review rows, whatever the CSV's digest (a re-pull changes the digest, not the key)."""
    import sqlite3

    import openpyxl

    from ledgerlens import cli
    from ledgerlens.narrate import Narrator
    from ledgerlens.review import ReviewStore

    monkeypatch.chdir(tmp_path)
    main(["generate", "--start", "2024-01-01", "--end", "2024-03-31", "--out-dir", str(tmp_path)])
    ledger, db = str(tmp_path / "ledger.csv"), tmp_path / "review.sqlite"
    (tmp_path / "ledger.identity.json").write_text('{"ledger_id": "qbo:4620816365"}')
    ReviewStore(db, "qbo:4620816365")
    with sqlite3.connect(str(db)) as raw:
        raw.execute("INSERT INTO narratives (entry_id, summary, generated_at, ledger_id) VALUES "
                    "('JE-2024-000001', 'old', '2026-09-23T00:00:00+00:00', 'legacy')")
    capsys.readouterr()

    assert main(["adopt-legacy", ledger, "--db", str(db)]) == 0
    assert "into qbo:4620816365" in capsys.readouterr().out

    client = llm.client()
    monkeypatch.setattr(cli, "Narrator", lambda **kw: Narrator(client=client, **kw))
    assert main(["narrate", ledger, "--db", str(db), "--top", "2", "--no-model"]) == 0
    assert "rows keyed by qbo:4620816365" in capsys.readouterr().out
    store = ReviewStore(db, "qbo:4620816365")
    assert len(store.narrative_ids()) >= 2 and "JE-2024-000001" in store.narrative_ids()
    assert set(store.ledgers()["ledger_id"]) == {"legacy", "qbo:4620816365"}

    out = tmp_path / "wp.xlsx"
    assert main(["report", ledger, "--no-model", "--db", str(db), "--out", str(out)]) == 0
    cells = {str(c.value) for ws in openpyxl.load_workbook(out) for row in ws.iter_rows()
             for c in row if c.value is not None}
    assert "qbo:4620816365" in cells


def test_nothing_is_spent_when_the_tokens_could_not_be_saved(qbo_env, capsys, monkeypatch):
    """A code is single-use and a refresh rotates the token: a token directory the store
    would refuse is refused before the browser opens or any request is sent."""
    import webbrowser

    from ledgerlens.connectors import qbo

    qbo_env.set(QBO_REDIRECT_URI=f"http://localhost:{_free_port()}/callback")
    store = _stored_tokens(qbo_env)
    qbo_env.tokens.chmod(0o755)
    sent = []
    monkeypatch.setattr(qbo, "default_transport",
                        lambda: SimpleNamespace(request=lambda *a, **k: sent.append(a)))
    monkeypatch.setattr(webbrowser, "open", lambda url: sent.append(url))
    assert main(["qbo-auth", "--timeout", "0.3"]) == 2
    assert "mode is 755" in capsys.readouterr().out
    assert main(["pull-qbo", "--start", "2025-10-01", "--end", "2025-12-31"]) == 2
    assert "mode is 755" in capsys.readouterr().out
    assert sent == [] and store.load().refresh_token == "STORED-REFRESH"
    qbo_env.tokens.chmod(0o700)
    (qbo_env.root / "rec").write_text("a file")
    assert main(["pull-qbo", "--start", "2025-10-01", "--end", "2025-12-31",
                 "--record", str(qbo_env.root / "rec")]) == 2
    assert "is a file" in capsys.readouterr().out and sent == []


def _replay_to(out, *extra):
    return main(["pull-qbo", *QBO_PERIOD, "--fixtures", str(QBO_FIXTURES / "pull"), "--out", str(out), *extra])


def test_the_synthetic_ledger_and_its_identity_are_refused_however_spelled(qbo_env, capsys, monkeypatch):
    (qbo_env.root / ".git").mkdir()  # the working directory is a checkout, as in real use
    data = qbo_env.root / "data"
    data.mkdir()
    synthetic = data / "ledger.csv"
    synthetic.write_text("the synthetic ledger\\n")
    spellings = ["data/ledger.csv", "./data/../data/ledger.csv"]
    if (qbo_env.root / "DATA" / "LEDGER.CSV").exists():  # a case-insensitive disk, as on macOS
        spellings.append("data/LEDGER.csv")
    for spelled in spellings:
        assert _replay_to(spelled) == 2, spelled
        assert "synthetic ledger" in capsys.readouterr().out
    (qbo_env.root / "src").mkdir()
    monkeypatch.chdir(qbo_env.root / "src")
    assert _replay_to("../data/ledger.csv") == 2  # from another directory of the checkout
    monkeypatch.chdir(qbo_env.root)
    assert _replay_to("data/ledger.txt") == 2  # would take over data/ledger.identity.json
    assert synthetic.read_text() == "the synthetic ledger\\n"
    assert not (data / "ledger.identity.json").exists()


def test_pulled_books_stay_in_the_checkouts_ignored_data_directory(qbo_env, capsys):
    repo = qbo_env.root / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "tests").mkdir()
    assert _replay_to(repo / "tests" / "q.csv") == 2
    assert "not in its data/ directory" in capsys.readouterr().out
    assert _replay_to(repo / "q.csv") == 2
    assert _replay_to(repo / "data" / "q.csv") == 0
    assert (repo / "data" / "q.identity.json").exists()
    assert _replay_to(qbo_env.root / "elsewhere" / "q.csv") == 0  # outside any checkout


def test_a_replay_converts_times_with_qbo_timezone_like_the_recorded_pull(qbo_env, monkeypatch):
    import pandas as pd

    monkeypatch.setenv("QBO_TIMEZONE", "America/New_York")
    assert _replay_to(qbo_env.root / "data" / "q.csv") == 0
    ledger = pd.read_csv(qbo_env.root / "data" / "q.csv")
    # the recording's -07:00 (entity) and -0700 (report), three hours later in New York
    times = set(ledger.loc[ledger["entry_id"] == "QBO-JournalEntry-6", "entered_at"])
    assert times == {"2026-08-31 15:11:06"}
    times = set(ledger.loc[ledger["entry_id"] == "QBO-Check-57", "entered_at"])
    assert times == {"2026-09-02 18:14:27"}
    monkeypatch.setenv("QBO_TIMEZONE", "Mars/Olympus")
    assert _replay_to(qbo_env.root / "data" / "q.csv") == 2


def test_a_recording_that_ends_in_an_error_is_still_scrubbed_and_checked(qbo_env, capsys, monkeypatch):
    """A name the report reveals last must leave the earlier fixtures even when the pull then
    fails (here: a report without a credit column, as a multicurrency company's would be)."""
    import shutil

    from ledgerlens.connectors import qbo

    live_dir = qbo_env.root / "live"
    shutil.copytree(QBO_FIXTURES / "pull", live_dir)
    je = live_dir / "020-post-query-journalentry-p1.json"
    je.write_text(je.read_text().replace('"PrivateNote": "Opening Balance"',
                                         '"PrivateNote": "Opening balance approved by Jane Dev"'))
    gl = live_dir / "030-get-reports-generalledger.json"
    gl.write_text(gl.read_text().replace('"qbo-user-1"', '"Jane Dev"')
                  .replace('"Value": "credit_amt"', '"Value": "credit_x"')
                  .replace('"ColTitle": "Credit"', '"ColTitle": "Credit X"'))
    qbo_env.set()
    _stored_tokens(qbo_env)
    monkeypatch.setattr(qbo, "default_transport", lambda: qbo.RecordedTransport(live_dir))
    recorded = qbo_env.root / "recorded"
    assert main(["pull-qbo", *QBO_PERIOD, "--record", str(recorded)]) == 1
    printed = capsys.readouterr().out
    assert "multicurrency" in printed and "not a complete pull" in printed
    text = "".join(p.read_text() for p in recorded.glob("*.json"))
    assert "Jane Dev" not in text and "approved by qbo-user-" in text


def test_pulled_books_never_land_in_a_new_directory_of_the_checkout(qbo_env, capsys):
    repo = qbo_env.root / "repo"
    (repo / ".git").mkdir(parents=True)
    for place in (repo / "tests" / "new" / "q.csv", repo / "q2" / "q.csv"):
        assert _replay_to(place) == 2, place
        assert "not in its data/ directory" in capsys.readouterr().out
        assert not place.parent.exists()
    assert _replay_to(qbo_env.root / "data" / "ledger.CSV") == 2  # a suffix in another case
    assert "must be a .csv file" in capsys.readouterr().out


def test_qbo_auth_refuses_a_token_directory_inside_a_checkout_before_the_browser(qbo_env, capsys, monkeypatch):
    import webbrowser

    repo = qbo_env.root / "repo"
    (repo / ".git").mkdir(parents=True)
    qbo_env.set(QBO_REDIRECT_URI=f"http://localhost:{_free_port()}/callback")
    monkeypatch.setenv("LEDGERLENS_TOKEN_DIR", str(repo / "tok"))
    opened = []
    monkeypatch.setattr(webbrowser, "open", opened.append)
    assert main(["qbo-auth", "--timeout", "0.3"]) == 2
    assert "inside the git repository" in capsys.readouterr().out
    assert opened == [] and not (repo / "tok").exists()


def test_a_pull_without_tokens_creates_no_token_directory(qbo_env, capsys):
    qbo_env.set(QBO_REALM_ID="4620816365")
    assert main(["pull-qbo", "--start", "2025-10-01", "--end", "2025-12-31"]) == 2
    assert "run `ledgerlens qbo-auth` first" in capsys.readouterr().out
    assert not qbo_env.tokens.exists()


# --- labels are checked against the ledger before any number is printed ------


@pytest.fixture(scope="module")
def two_ledgers(tmp_path_factory):
    """Two generated ledgers of different lengths: neither one's labels describe the other."""
    root = tmp_path_factory.mktemp("pairs")
    main(["generate", "--start", "2024-01-01", "--end", "2024-03-31", "--out-dir", str(root / "a")])
    main(["generate", "--start", "2024-01-01", "--end", "2024-02-29", "--out-dir", str(root / "b")])
    return root


@pytest.mark.parametrize("command", [
    ["test"], ["score"], ["report", "--no-model"],
])
def test_labels_from_another_ledger_are_refused_before_anything_is_scored(
        two_ledgers, tmp_path, capsys, command):
    out = tmp_path / ("wp.xlsx" if command[0] == "report" else "scored.csv")
    capsys.readouterr()
    code = main([*command, str(two_ledgers / "a" / "ledger.csv"),
                 "--labels", str(two_ledgers / "b" / "labels.csv"), "--out", str(out)])
    printed = capsys.readouterr().out
    assert code == 2, printed
    assert printed.startswith("refused: ") and "have no label" in printed
    assert "Precision" not in printed and "precision" not in printed
    assert not out.exists()
    # the ledger's own labels still pass
    assert main([*command, str(two_ledgers / "a" / "ledger.csv"),
                 "--labels", str(two_ledgers / "a" / "labels.csv"), "--out", str(out)]) == 0


def test_an_unreadable_label_file_is_a_message_not_a_traceback(two_ledgers, tmp_path, capsys):
    ledger = str(two_ledgers / "a" / "ledger.csv")
    capsys.readouterr()
    assert main(["test", ledger, "--labels", str(tmp_path / "missing.csv")]) == 2
    assert capsys.readouterr().out.startswith("error: cannot read labels from")
    columnless = tmp_path / "columnless.csv"
    columnless.write_text("entry_id,anomaly_type\nJE-2024-000001,\n")
    assert main(["test", ledger, "--labels", str(columnless)]) == 2
    assert "missing column 'is_anomaly'" in capsys.readouterr().out
    empty = tmp_path / "empty.csv"
    empty.write_text("")
    assert main(["test", ledger, "--labels", str(empty)]) == 2
    assert capsys.readouterr().out.startswith("error: cannot read labels from")
    guessed = tmp_path / "guessed.csv"
    guessed.write_text("entry_id,is_anomaly,anomaly_type\nJE-2024-000001,,\n")
    assert main(["test", ledger, "--labels", str(guessed)]) == 2
    assert "is_anomaly must be true/false or 1/0" in capsys.readouterr().out


def test_labels_that_mark_no_anomaly_are_scored_by_every_command(two_ledgers, tmp_path, capsys):
    """`score` raised KeyError('mean_model_score') on them while `test` and `summary` ran."""
    ledger, labels = _pair(two_ledgers)
    none = tmp_path / "none.csv"
    none.write_text(re.sub(r"(?m)^([^,\n]+),True,[^\n]*$", r"\1,False,", Path(labels).read_text()))
    assert "True" not in none.read_text()
    for command in (["test"], ["score"], ["summary"]):
        capsys.readouterr()
        assert main([*command, ledger, "--labels", str(none)]) == 0, command
    page = capsys.readouterr().out
    assert "undefined (the labels mark no anomaly)" in page
    assert "Recall by archetype: the labels mark no anomaly" in page
    assert main(["summary", ledger, "--labels", str(none), "--format", "markdown"]) == 0
    markdown = capsys.readouterr().out
    assert "there is no recall by archetype" in markdown and "| Archetype |" not in markdown


# --- summary -----------------------------------------------------------------


def _pair(two_ledgers, name="a"):
    return str(two_ledgers / name / "ledger.csv"), str(two_ledgers / name / "labels.csv")


def test_summary_prints_one_page_whose_numbers_are_the_test_commands(two_ledgers, capsys):
    ledger, labels = _pair(two_ledgers)
    capsys.readouterr()
    assert main(["test", ledger, "--labels", labels]) == 0
    tested = capsys.readouterr().out
    assert main(["summary", ledger, "--labels", labels]) == 0
    page = capsys.readouterr().out
    for label in ("Precision", "Recall", "F1"):
        value = re.search(rf"^{label}\s+(\d\.\d{{3}})$", tested, re.M).group(1)
        assert re.search(rf"^  {label}\s+{re.escape(value)}$", page, re.M), label
    flagged = re.search(r"on ([\d,]+) entrie\(s\)", tested).group(1)
    assert f"  {flagged} of " in page
    for heading in ("Rule tier", "Model tier", "never blended with the rule tier",
                    "Tier agreement", "not a measure of quality",
                    "Detection against the labels (rule tier only)", "Top 10 by rule score", "Notes"):
        assert heading in page
    assert "a question, not a finding" in page and "eight of eleven" in page
    assert page.index("eight of eleven") < page.index("Precision")


@pytest.mark.parametrize("extra", [[], ["--db", "no-such-review.sqlite"]])
def test_summary_json_is_one_document_and_nothing_else_is_printed(
        two_ledgers, tmp_path, monkeypatch, capsys, extra):
    monkeypatch.chdir(tmp_path)
    ledger, labels = _pair(two_ledgers)
    capsys.readouterr()
    assert main(["summary", ledger, "--labels", labels, "--format", "json", "--top", "3", *extra]) == 0
    payload = json.loads(capsys.readouterr().out)  # anything else on stdout would not parse
    assert payload["ledger"] == ledger and len(payload["top_exceptions"]) == 3
    assert payload["detection"]["metrics"]["population"] == payload["entries"]
    assert ("review" in payload) == bool(extra)
    assert not (tmp_path / "no-such-review.sqlite").exists()  # a summary never creates one
    if extra:
        assert payload["review"]["exists"] is False
        assert any("does not exist" in note for note in payload["notes"])


def test_summary_writes_the_rendering_to_out_and_says_so_in_one_line(two_ledgers, tmp_path, capsys):
    ledger, labels = _pair(two_ledgers)
    target = tmp_path / "new" / "dir" / "summary.md"
    capsys.readouterr()
    assert main(["summary", ledger, "--labels", labels, "--format", "markdown",
                 "--out", str(target)]) == 0
    assert capsys.readouterr().out == f"Summary (markdown) written to {target}\n"
    written = target.read_text(encoding="utf-8")
    assert written.startswith("## LedgerLens summary, ") and written.endswith("\n")
    assert "> A flag is a question, not a finding." in written
    assert "### Detection against the labels (rule tier only)" in written
    assert "@" not in written


def test_a_summary_is_only_written_where_git_cannot_pick_it_up(two_ledgers, tmp_path, capsys):
    from ledgerlens.connectors.tokens import repository_root

    if repository_root(tmp_path) is not None:
        pytest.skip(f"{tmp_path} is inside a git repository")
    ledger, _ = _pair(two_ledgers)
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "linked-out").symlink_to(repo / "docs")
    refused = [repo / "summary.md", repo / "docs" / "summary.md", repo / "out",
               repo / "linked-out" / "summary.md", repo / "new" / "out" / "summary.md",
               repo / "out" / ".." / "summary.md"]
    for target in refused:
        capsys.readouterr()
        assert main(["summary", ledger, "--out", str(target)]) == 2, target
        printed = capsys.readouterr().out
        assert printed.startswith("refused: ") and "not under its out/ directory" in printed
    assert sorted(p.name for p in repo.iterdir()) == [".git", "docs", "linked-out"]  # nothing made
    assert list((repo / "docs").iterdir()) == []

    # an out/ that is itself a link to a tracked directory is that directory
    (repo / "out").symlink_to(repo / "docs")
    assert main(["summary", ledger, "--out", str(repo / "out" / "summary.md")]) == 2
    (repo / "out").unlink()

    assert main(["summary", ledger, "--out", str(repo / "out" / "weekly" / "summary.json"),
                 "--format", "json"]) == 0
    assert json.loads((repo / "out" / "weekly" / "summary.json").read_text())["entries"] > 0
    assert main(["summary", ledger, "--out", str(tmp_path / "elsewhere" / "s.txt")]) == 0  # no checkout


def test_summary_refuses_labels_for_another_ledger_and_writes_nothing(
        two_ledgers, tmp_path, capsys, monkeypatch):
    from ledgerlens import cli

    ledger, _ = _pair(two_ledgers, "a")
    _, other_labels = _pair(two_ledgers, "b")
    target = tmp_path / "s.md"
    scored = []
    real = cli.LedgerContext.load
    monkeypatch.setattr(cli.LedgerContext, "load", lambda self: scored.append(1) or real(self))
    capsys.readouterr()
    assert main(["summary", ledger, "--labels", other_labels, "--out", str(target)]) == 2
    printed = capsys.readouterr().out
    assert printed.startswith("refused: ") and "Precision" not in printed
    assert not target.exists()
    assert scored == []  # refused before either tier ran, as test, score and report refuse


@pytest.mark.parametrize("bad", [
    ["--top", "0"], ["--top", "-3"], ["--format", "xml"], ["--out", ""], ["--out", "  "],
])
def test_summary_rejects_arguments_that_name_nothing(two_ledgers, bad):
    ledger, _ = _pair(two_ledgers)
    with pytest.raises(SystemExit) as stopped:
        main(["summary", ledger, *bad])
    assert stopped.value.code == 2


@pytest.mark.filterwarnings("ignore:Could not infer format")
def test_summary_turns_what_it_cannot_read_into_a_message(two_ledgers, tmp_path, capsys):
    import shutil

    ledger, _ = _pair(two_ledgers)
    capsys.readouterr()
    assert main(["summary", str(tmp_path / "missing.csv")]) == 2
    assert capsys.readouterr().out.startswith("error: cannot summarise the ledger")

    not_a_ledger = tmp_path / "notes.csv"
    not_a_ledger.write_text("a,b\n1,2\n")
    assert main(["summary", str(not_a_ledger)]) == 2
    assert capsys.readouterr().out.startswith("error: cannot summarise the ledger")

    # the reason pandas gives quotes the cell it could not read: one line, no control bytes
    text = Path(ledger).read_text()
    first_date = re.search(r"\d{4}-\d{2}-\d{2}", text).group(0)
    (tmp_path / "bad-date.csv").write_text(text.replace(first_date, "\x1b[31mnot-a-date\x07", 1))
    assert main(["summary", str(tmp_path / "bad-date.csv")]) == 2
    printed = capsys.readouterr().out
    assert "not-a-date" in printed and "\x1b" not in printed and "\x07" not in printed
    assert printed.count("\n") == 1

    shutil.copy(ledger, tmp_path / "ledger.csv")
    (tmp_path / "ledger.identity.json").write_text('{"ledger_id": "qbo 123"}')
    assert main(["summary", str(tmp_path / "ledger.csv")]) == 2
    assert "ledger.identity.json" in capsys.readouterr().out

    damaged = tmp_path / "review.sqlite"
    damaged.write_bytes(b"not a database at all")
    assert main(["summary", ledger, "--db", str(damaged)]) == 2
    assert capsys.readouterr().out.startswith("error: ")
    assert damaged.read_bytes() == b"not a database at all"


def test_summary_of_a_quickbooks_pull_measures_nothing_and_says_why(qbo_env, capsys):
    out = qbo_env.root / "data" / "qbo-ledger.csv"
    assert main(["pull-qbo", *QBO_PERIOD, "--fixtures", str(QBO_FIXTURES / "pull"), "--out", str(out)]) == 0
    for fmt in ("text", "markdown", "json"):
        capsys.readouterr()
        assert main(["summary", str(out), "--format", fmt]) == 0
        page = capsys.readouterr().out
        assert "qbo:sandbox-fixtures" in page
        assert "Precision" not in page and "eight of eleven" not in page
        assert "Detection against" not in page and '"detection"' not in page
        assert "No labels were given, so detection quality was not measured" in " ".join(page.split())
        assert "not the generator's default ledger" in " ".join(page.split())
    payload = json.loads(page)
    assert payload["entries"] == 116 and payload["lines"] == 297
    assert payload["default_ledger"] is False and "detection" not in payload


def test_what_the_readme_says_the_tests_make_of_the_recorded_quarter(qbo_env, capsys):
    """The README's paragraph on a pull's flags quotes these figures. They move only with the
    recording or with a test's definition, and then the README has to move with them."""
    import inspect

    import pandas as pd

    from ledgerlens import jets

    out = qbo_env.root / "data" / "qbo-ledger.csv"
    assert _replay_to(out) == 0
    capsys.readouterr()
    assert main(["summary", str(out), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    fired = {test_id: count for test_id, count in payload["flags_by_test"].items() if count}
    assert fired == {"JET-01": 4, "JET-07": 3, "JET-08": 73, "JET-12": 3}
    assert (payload["flagged"], payload["entries"]) == (75, 116)
    assert payload["model_tier"]["flagged"] == 2  # the 2% budget of 116 entries, not a detection
    assert payload["model_tier"]["dropped_constant"] == ["user_freq"]  # the sandbox has one user

    from ledgerlens.ingest import load_csv

    lines = load_csv(out)
    by_jet08 = jets.run_all(lines).query("test_id == 'JET-08'")["entry_id"]
    assert by_jet08.nunique() == len(by_jet08) == 73  # 73 entries, not 73 flags on fewer
    assert int(pd.read_csv(out)["entered_at_estimated"].sum()) == 0  # no keying time was estimated
    per_entry = pd.read_csv(out).groupby("entry_id")
    # JET-12 fires only on manual entries: three flags over three journal entries is all of them
    assert int((per_entry["source"].first() == "Manual").sum()) == 3
    assert int((per_entry.size() > 2).sum()) == 25  # multi-line entries; the generator writes none
    # the definitions the paragraph explains those figures by
    assert (DEFAULT_CONTROLS.approval_limit, DEFAULT_CONTROLS.manual_entry_approvers) == (
        10_000.0, ("controller", "mchen"))
    assert inspect.signature(jets.jet_rare_account_pair).parameters["max_occurrences"].default == 3
    assert inspect.signature(jets.jet_dormant_account).parameters["dormant_days"].default == 120

    # what a controls file naming the sandbox's one user makes of JET-12
    from ledgerlens.controls import Controls, format_limit

    (only_user,) = set(lines["created_by"])
    quieted = len(jets.run_all(lines, only=["JET-12"], controls=Controls((only_user,), 10_000)))

    # and the sentences themselves, as the README prints them
    from ledgerlens.connectors.qbo import SMALL_LEDGER

    readme = " ".join((Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8").split())
    multi = int((per_entry.size() > 2).sum())
    words = ("zero", "one", "two", "three", "four", "five")
    for said in (
        f"({payload['entries']} entries in the recorded quarter)",
        f"pull warns below {SMALL_LEDGER} entries",
        f"{payload['flagged']} of the {payload['entries']} entries are flagged, {fired['JET-08']} of them by JET-08",
        f"All {words[fired['JET-12']]} journal entries fire JET-12",
        f"the synthetic company's {words[len(DEFAULT_CONTROLS.manual_entry_approvers)]} users",
        "JET-09 looks for an account quiet for more than 120 days",
        f"The model tier's {words[payload['model_tier']['flagged']]} flagged entries are its 2% budget of "
        f"{payload['entries']}, not a detection",
        f"more than two lines ({multi} of the {payload['entries']})",
        "an account pairing seen three times or fewer",
        f"the synthetic company's {format_limit(DEFAULT_CONTROLS.approval_limit)} approval limit",
        f"with a controls file naming `{only_user}`, the sandbox's one user, as an approver, "
        f"{'none' if quieted == 0 else words[quieted]} does",
    ):
        assert said in readme, said


def test_summary_out_is_judged_and_written_as_one_path_tilde_included(
        two_ledgers, tmp_path, monkeypatch, capsys):
    """A shell passes `--out=~/s.md` on as typed. The guard used to judge the home directory
    while the file went to a directory named "~" inside the checkout."""
    from ledgerlens.connectors.tokens import repository_root

    if repository_root(tmp_path) is not None:
        pytest.skip(f"{tmp_path} is inside a git repository")
    ledger, _ = _pair(two_ledgers)
    repo, home = tmp_path / "repo", tmp_path / "home"
    (repo / ".git").mkdir(parents=True)
    home.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setenv("HOME", str(home))
    capsys.readouterr()
    assert main(["summary", ledger, "--out=~/s.md"]) == 0
    printed = capsys.readouterr().out
    assert str(home / "s.md") in printed and "~" not in printed  # it says where the file is
    assert (home / "s.md").exists()
    # "./~/s2.md" is the directory called "~" here, as every shell reads it: refused inside
    # the checkout, and nothing lands in the home directory for it
    assert main(["summary", ledger, "--out=./~/s2.md"]) == 2
    assert capsys.readouterr().out.startswith("refused: ")
    assert not (home / "s2.md").exists()
    assert sorted(p.name for p in repo.iterdir()) == [".git"]  # no directory named "~"
    outside = tmp_path / "outside"
    (outside / "~").mkdir(parents=True)
    (home / "notes.md").write_text("keep\n")
    monkeypatch.chdir(outside)
    assert main(["summary", ledger, "--out", "./~/notes.md"]) == 0  # outside a checkout: as typed
    assert capsys.readouterr().out == "Summary (text) written to ~/notes.md\n"
    assert (outside / "~" / "notes.md").exists() and (home / "notes.md").read_text() == "keep\n"
    monkeypatch.chdir(repo)

    monkeypatch.setenv("HOME", str(repo))  # a home that is itself the checkout
    assert main(["summary", ledger, "--out=~/s.md"]) == 2
    assert capsys.readouterr().out.startswith("refused: ")
    assert sorted(p.name for p in repo.iterdir()) == [".git"]
    assert main(["summary", ledger, "--out=~/out/s.md"]) == 0
    assert (repo / "out" / "s.md").exists()
    assert main(["summary", ledger, "--out=~no-such-user-7731/s.md"]) == 2
    assert capsys.readouterr().out.splitlines()[-1].startswith("error: cannot write the summary to")


def test_summary_that_cannot_be_written_is_a_message_before_or_after_scoring(
        two_ledgers, tmp_path, monkeypatch, capsys):
    import os

    from ledgerlens import cli

    ledger, _ = _pair(two_ledgers)
    (tmp_path / "a-directory").mkdir()
    (tmp_path / "a-file").write_text("x")
    scored = []
    real = cli.LedgerContext.load
    monkeypatch.setattr(cli.LedgerContext, "load", lambda self: scored.append(1) or real(self))
    capsys.readouterr()
    loop = tmp_path / "loop.md"
    loop.symlink_to(loop)  # a link to itself: resolving it is a RuntimeError, not an OSError
    checkout = tmp_path / "checkout"
    (checkout / ".git").mkdir(parents=True)
    (checkout / "out").mkdir()
    before = [  # each caught by a stat the check or the guard needs, before any scoring
        (tmp_path / "a-directory", "it is a directory"),
        (checkout / "out", "it is a directory"),  # the out/ directory itself, not "not under out/"
        (loop, "error: cannot write the summary to"),
        (tmp_path / ("a" * 300 + ".md"), "error: cannot write the summary to"),  # a name too long
    ]
    if os.geteuid() != 0:  # root searches and writes anywhere
        sealed = tmp_path / "sealed"
        sealed.mkdir()
        sealed.chmod(0o000)
        before.append((sealed / "s.md", "error: cannot write the summary to"))  # a parent nobody may search
    try:
        for out, said in before:
            assert main(["summary", ledger, "--out", str(out)]) == 2, out
            printed = capsys.readouterr().out
            assert said in printed and printed.count("\n") == 1, (out, printed)
        assert scored == []
    finally:
        if os.geteuid() != 0:
            sealed.chmod(0o755)
    # and after scoring, when the write itself is what fails
    assert main(["summary", ledger, "--out", str(tmp_path / "a-file" / "s.md")]) == 2
    assert capsys.readouterr().out.startswith("error: cannot write the summary to")
    if os.geteuid() != 0:
        locked = tmp_path / "locked"
        locked.mkdir()
        locked.chmod(0o555)
        try:
            assert main(["summary", ledger, "--out", str(locked / "s.md")]) == 2
            assert capsys.readouterr().out.startswith("error: cannot write the summary to")
        finally:
            locked.chmod(0o755)
    assert scored  # those the guard could not see coming


def test_test_and_score_print_the_caveat_ahead_of_the_numbers_it_qualifies(two_ledgers, capsys):
    """`test`'s output is a public CI log on every push; both commands' every Monday."""
    from ledgerlens import evaluate

    ledger, labels = _pair(two_ledgers)
    capsys.readouterr()
    assert main(["test", ledger, "--labels", labels]) == 0
    printed = " ".join(capsys.readouterr().out.split())
    assert evaluate.DETECTION_CAVEAT in printed
    assert printed.index(evaluate.DETECTION_CAVEAT) < printed.index("Precision")
    assert main(["score", ledger, "--labels", labels]) == 0
    printed = " ".join(capsys.readouterr().out.split())
    # the segment table's "rules only" and "both" rows are the rule tier's precision and
    # recall, so its caveat leads, and "the same circularity" has something to point at
    assert evaluate.DETECTION_CAVEAT in printed and evaluate.MODEL_TIER_CAVEAT in printed
    assert (printed.index(evaluate.DETECTION_CAVEAT) < printed.index(evaluate.MODEL_TIER_CAVEAT)
            < printed.index("share_of_all_anomalies"))
    # without labels there is no measured number, and so no caveat to print
    assert main(["test", ledger]) == 0 and main(["score", ledger]) == 0
    unlabelled = capsys.readouterr().out
    assert "eight of eleven" not in unlabelled and "same circularity" not in unlabelled


def test_eval_narratives_judges_and_writes_one_path_tilde_included(tmp_path, monkeypatch, capsys):
    """`--cases=~/../evals/x.json` from the checkout's root was judged in the home directory and
    written into the checkout's evals/; `~/c.json` from inside evals/ was judged in the home
    directory and written to evals/~/c.json. Rule 1 says "however the path is spelled"."""
    from ledgerlens.connectors.tokens import repository_root

    if repository_root(tmp_path) is not None:
        pytest.skip(f"{tmp_path} is inside a git repository")
    repo, home = tmp_path / "repo", tmp_path / "home"
    (repo / ".git").mkdir(parents=True)
    (repo / "evals").mkdir()
    home.mkdir()
    main(["generate", "--start", "2024-01-01", "--end", "2024-03-31", "--out-dir", str(tmp_path / "books")])
    ledger, labels = str(tmp_path / "books" / "ledger.csv"), str(tmp_path / "books" / "labels.csv")
    monkeypatch.chdir(repo)
    monkeypatch.setenv("HOME", str(home))
    capsys.readouterr()
    select = ["eval-narratives", ledger, "--select", "--labels", labels, "--cases"]
    assert main(select + ["~/../evals/x.json"]) == 0  # the shell's reading: beside home, outside the checkout
    assert "Wrote" in capsys.readouterr().out
    assert (tmp_path / "evals" / "x.json").exists()
    assert list((repo / "evals").iterdir()) == [] and not (repo / "~").exists()
    monkeypatch.chdir(repo / "evals")
    assert main(select + ["./~/c.json"]) == 2  # a directory named "~" inside evals/
    assert capsys.readouterr().out.startswith("refused: ")
    assert list((repo / "evals").iterdir()) == []
    assert main(select + ["~/c.json"]) == 0  # the home directory, wherever the shell stands
    assert (home / "c.json").exists() and list((repo / "evals").iterdir()) == []
    assert main(select + ["~no-such-user-7731/c.json"]) == 2
    assert capsys.readouterr().out.splitlines()[-1].startswith("error: ")


def test_eval_narratives_select_turns_a_label_file_it_cannot_use_into_a_message(tmp_path, capsys):
    """A blank or odd is_anomaly cell was an uncaught ValueError here alone, and another ledger's
    labels were never checked (select_cases reads anomaly_type and entry_id only)."""
    main(["generate", "--start", "2024-01-01", "--end", "2024-03-31", "--out-dir", str(tmp_path)])
    ledger = str(tmp_path / "ledger.csv")
    odd = tmp_path / "odd.csv"
    odd.write_text((tmp_path / "labels.csv").read_text().replace("False", "maybe", 1))
    cases = tmp_path / "c.json"
    capsys.readouterr()
    assert main(["eval-narratives", ledger, "--select", "--labels", str(odd), "--cases", str(cases)]) == 2
    assert capsys.readouterr().out.startswith("error: cannot read labels from")
    other = tmp_path / "other"
    main(["generate", "--start", "2024-01-01", "--end", "2024-02-29", "--out-dir", str(other)])
    capsys.readouterr()
    assert main(["eval-narratives", ledger, "--select", "--labels", str(other / "labels.csv"),
                 "--cases", str(cases)]) == 2
    assert capsys.readouterr().out.startswith("refused: ")
    assert not cases.exists()


@pytest.mark.filterwarnings("ignore:Could not infer format")
def test_every_command_turns_a_ledger_it_cannot_read_into_one_line(two_ledgers, tmp_path, capsys):
    """test, score, benford, report, narrate, adopt-legacy and eval-narratives were tracebacks on
    a ledger summary reports in one line, the cell's escape bytes in the exception's text."""
    ledger, _ = _pair(two_ledgers)
    text = Path(ledger).read_text()
    first_date = re.search(r"\d{4}-\d{2}-\d{2}", text).group(0)
    bad = tmp_path / "bad-date.csv"
    bad.write_text(text.replace(first_date, "\x1b[31mnot-a-date\x07", 1))
    (tmp_path / "r.sqlite").write_bytes(b"")
    for argv in (
        ["test", str(bad)], ["score", str(bad)], ["benford", str(bad)],
        ["report", str(bad), "--out", str(tmp_path / "wp.xlsx")],
        ["narrate", str(bad), "--db", str(tmp_path / "r.sqlite")],
        ["adopt-legacy", str(bad), "--db", str(tmp_path / "r.sqlite")],
        ["eval-narratives", str(bad), "--cases", str(tmp_path / "c.json")],
        ["sample", str(bad), "--materiality", "50000"],
        ["test", str(tmp_path / "missing.csv")],
    ):
        capsys.readouterr()
        assert main(argv) == 2, argv
        printed = capsys.readouterr().out
        assert printed.startswith("error: cannot read the ledger") and printed.count("\n") == 1, argv
        assert "\x1b" not in printed and "\x07" not in printed, argv
    assert (tmp_path / "r.sqlite").read_bytes() == b""  # nothing was opened on the way


def test_test_and_score_print_ledger_text_as_one_clean_line(two_ledgers, tmp_path, capsys):
    """The top list and the model-only list quote an id and a description from the ledger: a
    cell's escape bytes and newlines reached the terminal with them."""
    import pandas as pd

    from ledgerlens import jets
    from ledgerlens.ingest import load_csv
    from ledgerlens.model import combine, score_ledger

    ledger, _ = _pair(two_ledgers)
    lines = load_csv(ledger)
    flags = jets.run_all(lines)
    combined = combine(jets.score_entries(lines, flags), score_ledger(lines)[0])
    top = combined[combined["risk_score"] > 0]["entry_id"].iloc[0]
    raw = pd.read_csv(ledger, dtype=str, keep_default_na=False)
    raw.loc[raw["entry_id"] == top, "entry_id"] = "JE\x1b]0;owned\x07\x1b[2J-1"
    raw["description"] = "Rent \x1b[2J\x07 accrual\nnext"
    hostile = tmp_path / "hostile.csv"
    raw.to_csv(hostile, index=False)
    capsys.readouterr()
    assert main(["test", str(hostile), "--top", "1000"]) == 0
    printed = capsys.readouterr().out
    assert "JE]0;owned[2J-1" in printed and "\x1b" not in printed and "\x07" not in printed
    assert main(["score", str(hostile), "--top", "1000"]) == 0
    printed = capsys.readouterr().out
    assert "Unusual to the model" in printed  # the list that prints descriptions was printed
    assert "Rent [2J accrual next" in printed and "\x1b" not in printed and "\x07" not in printed


def test_a_review_database_this_version_cannot_read_is_one_clean_error_line(
        two_ledgers, tmp_path, monkeypatch, capsys):
    """SQLite's message quotes names stored in the file, and the file is somebody else's."""
    from ledgerlens import cli

    ledger, _ = _pair(two_ledgers)

    def unreadable(*args, **kwargs):
        raise RuntimeError("malformed database schema (\x1b[31mopen a pull request\n# Heading)")

    monkeypatch.setattr(cli, "collect_summary", unreadable)
    capsys.readouterr()
    assert main(["summary", ledger, "--db", str(tmp_path / "x.sqlite")]) == 2
    printed = capsys.readouterr().out
    assert printed.startswith("error: ") and printed.count("\n") == 1 and "\x1b" not in printed
    assert "Heading" in printed  # still there to read; one line that cannot act


def test_a_ledger_the_model_cannot_be_fitted_on_is_said_in_those_words(two_ledgers, tmp_path, capsys):
    """One entry leaves every feature constant. sklearn's "0 feature(s) ... StandardScaler" read
    as a fault in the file; the line now says what cannot be done and why, and `test` still runs."""
    import pandas as pd

    ledger, _ = _pair(two_ledgers)
    raw = pd.read_csv(ledger, dtype=str, keep_default_na=False)
    one = tmp_path / "one.csv"
    raw[raw["entry_id"] == raw["entry_id"].iloc[0]].to_csv(one, index=False)
    capsys.readouterr()
    assert main(["summary", str(one)]) == 2
    printed = capsys.readouterr().out
    assert printed.startswith("error: cannot summarise the ledger") and "StandardScaler" not in printed
    assert "the model tier cannot be fitted on 1 entry: every one of the 16 features is constant" in printed
    assert main(["test", str(one)]) == 0


def test_a_cell_printed_in_a_table_is_one_line_too(two_ledgers, tmp_path, capsys):
    """`benford --by` printed a segment key (a ledger cell) raw, and the two archetype tables
    printed a label file's anomaly_type raw: escape bytes and newlines reached the terminal."""
    import pandas as pd

    ledger, labels = _pair(two_ledgers)
    raw = pd.read_csv(ledger, dtype=str, keep_default_na=False)
    raw["created_by"] = raw["created_by"].replace(raw["created_by"].iloc[0], "bob\x1b]0;owned\x07\nnext")
    hostile = tmp_path / "hostile.csv"
    raw.to_csv(hostile, index=False)
    capsys.readouterr()
    assert main(["benford", str(hostile), "--by", "created_by", "--min-n", "10"]) == 0
    printed = capsys.readouterr().out
    assert "bob]0;owned next" in printed and "\x1b" not in printed and "\x07" not in printed
    lab = pd.read_csv(labels, dtype=str, keep_default_na=False)
    lab.loc[lab["anomaly_type"] != "", "anomaly_type"] = "odd\x1b]0;owned\x07\ntype"
    odd = tmp_path / "odd-labels.csv"
    lab.to_csv(odd, index=False)
    for command in ("test", "score"):
        assert main([command, ledger, "--labels", str(odd)]) == 0, command
        printed = capsys.readouterr().out
        assert "odd]0;owned type" in printed and "\x1b" not in printed and "\x07" not in printed, command


def test_eval_narratives_select_turns_an_unwritable_case_file_into_a_message(tmp_path, capsys):
    """`summary --out` was one `error:` line for a parent that is a file; `--select --cases` was
    a traceback after the labels were read and both tiers scored."""
    main(["generate", "--start", "2024-01-01", "--end", "2024-03-31", "--out-dir", str(tmp_path / "books")])
    ledger, labels = str(tmp_path / "books" / "ledger.csv"), str(tmp_path / "books" / "labels.csv")
    (tmp_path / "afile").write_text("x")
    capsys.readouterr()
    assert main(["eval-narratives", ledger, "--select", "--labels", labels,
                 "--cases", str(tmp_path / "afile" / "c.json")]) == 2
    printed = capsys.readouterr().out
    assert printed.startswith("error: cannot write the case file to") and printed.count("\n") == 1


def test_score_report_and_narrate_say_when_the_model_cannot_be_fitted(two_ledgers, tmp_path, capsys):
    """`summary` said it in plain words; these three were still the traceback, and the last two
    can run the rule tier alone, which the line now says."""
    import pandas as pd

    ledger, _ = _pair(two_ledgers)
    raw = pd.read_csv(ledger, dtype=str, keep_default_na=False)
    one = tmp_path / "one.csv"
    raw[raw["entry_id"] == raw["entry_id"].iloc[0]].to_csv(one, index=False)
    one_labels = tmp_path / "one-labels.csv"
    one_labels.write_text(f"entry_id,is_anomaly,anomaly_type\n{raw['entry_id'].iloc[0]},False,\n")
    for argv in (["score", str(one)], ["report", str(one), "--out", str(tmp_path / "wp.xlsx")],
                 ["narrate", str(one), "--db", str(tmp_path / "r.sqlite")],
                 ["eval-narratives", str(one), "--select", "--labels", str(one_labels),
                  "--cases", str(tmp_path / "c.json")]):
        capsys.readouterr()
        assert main(argv) == 2, argv
        printed = capsys.readouterr().out
        assert printed.startswith("error: the model tier cannot be fitted on 1 entry"), argv
        assert printed.count("\n") == 1, argv
        assert ("--no-model" in printed) == (argv[0] in ("report", "narrate")), argv
    for leftover in ("wp.xlsx", "r.sqlite", "c.json"):
        assert not (tmp_path / leftover).exists(), leftover


def test_eval_narratives_turns_an_unwritable_report_into_a_message(tmp_path, capsys, monkeypatch, llm):
    """The rows are written first; a report whose parent is a file was a traceback after them,
    and the line says where the rows are so a --regrade can rebuild the report for free."""
    from ledgerlens import cli
    from ledgerlens.narrate import Narrator

    monkeypatch.chdir(tmp_path)
    main(["generate", "--start", "2024-01-01", "--end", "2024-06-30", "--out-dir", str(tmp_path)])
    ledger, labels = str(tmp_path / "ledger.csv"), str(tmp_path / "labels.csv")
    cases = tmp_path / "cases.json"
    main(["eval-narratives", ledger, "--select", "--labels", labels, "--cases", str(cases)])
    monkeypatch.setattr(cli, "Narrator", lambda **kw: Narrator(client=llm.client(), **kw))
    (tmp_path / "afile").write_text("x")
    capsys.readouterr()
    assert main(["eval-narratives", ledger, "--cases", str(cases), "--runs-dir", str(tmp_path / "runs"),
                 "--out", str(tmp_path / "afile" / "r.md"), "--limit", "1"]) == 2
    printed = capsys.readouterr().out
    assert printed.startswith("error: cannot write the report to") and printed.count("\n") == 1
    assert str(tmp_path / "runs") in printed and (tmp_path / "runs" / "results.jsonl").exists()


def test_every_command_refuses_a_blank_account_code_in_one_line(two_ledgers, tmp_path, capsys):
    """A blank account code on a posting line was a TypeError traceback (jets._entry_pairs)
    on test, score, report, summary, narrate and eval-narratives: the ledger loaded and the
    rules fell over it. It is now refused at the load, by column and data row."""
    import csv

    ledger, _ = _pair(two_ledgers)
    with open(ledger, newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    rows[2][rows[0].index("account_code")] = ""
    bad = tmp_path / "blank-account.csv"
    with bad.open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(rows)
    (tmp_path / "r.sqlite").write_bytes(b"")
    for argv in (
        ["test", str(bad)], ["score", str(bad)], ["benford", str(bad)],
        ["report", str(bad), "--out", str(tmp_path / "wp.xlsx")],
        ["summary", str(bad)],
        ["narrate", str(bad), "--db", str(tmp_path / "r.sqlite")],
        ["adopt-legacy", str(bad), "--db", str(tmp_path / "r.sqlite")],
        ["eval-narratives", str(bad), "--cases", str(tmp_path / "c.json")],
    ):
        capsys.readouterr()
        assert main(argv) == 2, argv
        printed = capsys.readouterr().out
        assert printed.startswith("error: cannot"), (argv, printed)
        assert printed.count("\n") == 1, (argv, printed)
        assert "account_code is blank on 1 row, the first is data row 2" in printed, (argv, printed)
    assert (tmp_path / "r.sqlite").read_bytes() == b""
    assert not (tmp_path / "wp.xlsx").exists() and not (tmp_path / "c.json").exists()


@pytest.mark.parametrize("only, named", [
    ("JET-99", "'JET-99'"), ("JET-01,", "''"), ("jet-01", "'jet-01'"), ("JET-01,JET-01x", "'JET-01x'"),
])
def test_test_only_names_an_id_it_does_not_know_in_one_line(two_ledgers, capsys, only, named):
    """--only JET-99 was a KeyError traceback from jets.run_all, after the ledger had loaded."""
    ledger, _ = _pair(two_ledgers)
    capsys.readouterr()
    assert main(["test", ledger, "--only", only]) == 2
    printed = capsys.readouterr().out
    assert printed.startswith("error: unknown test id") and printed.count("\n") == 1, printed
    assert named in printed and "JET-01" in printed and "JET-12" in printed


def test_test_only_takes_ids_with_spaces_around_the_commas(two_ledgers, capsys):
    ledger, _ = _pair(two_ledgers)
    capsys.readouterr()
    assert main(["test", ledger, "--only", "JET-02, JET-12"]) == 0
    assert "Ran 2 test(s)" in capsys.readouterr().out


def test_test_only_runs_a_repeated_id_once(two_ledgers, capsys):
    """A repeated id ran its test twice: every flag doubled, and so did each entry's score."""
    ledger, _ = _pair(two_ledgers)
    capsys.readouterr()
    assert main(["test", ledger, "--only", "JET-02"]) == 0
    once = capsys.readouterr().out
    assert main(["test", ledger, "--only", "JET-02,JET-02, JET-02"]) == 0
    assert capsys.readouterr().out == once and "Ran 1 test(s)" in once


# --- a company's own controls --------------------------------------------------


def test_every_command_that_runs_the_tests_refuses_a_controls_file_it_cannot_use_in_one_line(
        two_ledgers, tmp_path, capsys):
    """A controls file that is there but cannot be used is never replaced by the synthetic
    company's: each command that runs JET-06 and JET-12 says why in one line, before it
    writes or opens anything. Benford does not read the controls and is not stopped."""
    import shutil

    ledger = tmp_path / "books.csv"
    shutil.copy(_pair(two_ledgers)[0], ledger)
    controls_path(ledger).write_text(
        '{"version": 1, "manual_entry_approvers": ["controller"], "approval_limit": "10,000"}')
    (tmp_path / "r.sqlite").write_bytes(b"")
    said = (f"error: cannot use the controls file {controls_path(ledger)}: approval_limit must be a "
            "number of dollars, got '10,000' (write 10000, not \"10,000\")\n")
    for argv in (
        ["test", str(ledger)], ["score", str(ledger)],
        ["report", str(ledger), "--out", str(tmp_path / "wp.xlsx")],
        ["summary", str(ledger)], ["summary", str(ledger), "--format", "json"],
        ["narrate", str(ledger), "--db", str(tmp_path / "r.sqlite")],
        ["eval-narratives", str(ledger), "--cases", str(tmp_path / "c.json")],
        ["eval-narratives", str(ledger), "--select", "--labels", _pair(two_ledgers)[1],
         "--cases", str(tmp_path / "c.json")],
    ):
        capsys.readouterr()
        assert main(argv) == 2, argv
        assert capsys.readouterr().out == said, argv
    assert (tmp_path / "r.sqlite").read_bytes() == b""
    assert not (tmp_path / "wp.xlsx").exists() and not (tmp_path / "c.json").exists()
    assert main(["benford", str(ledger)]) == 0


def test_eval_narratives_runs_the_default_ledger_under_the_default_controls_only(
        raw_ledger, tmp_path, capsys):
    """The committed case set, runs and report were built from the default ledger under the
    synthetic company's controls, whose wording is in every prompt. Other controls on that
    ledger are refused in every mode before anything is scored; a file restating the defaults
    rebuilds every committed prompt byte for byte."""
    import shutil

    from ledgerlens import narrative_eval

    lines, labels = raw_ledger
    ledger = tmp_path / "ledger.csv"
    lines.to_csv(ledger, index=False)
    labels.to_csv(tmp_path / "labels.csv", index=False)
    controls_path(ledger).write_text(json.dumps(
        {"version": 1, "manual_entry_approvers": ["controller", "mchen", "dsilva"], "approval_limit": 10000}))
    runs, report, cases = tmp_path / "runs", tmp_path / "r.md", str(narrative_eval.CASES_FILE.resolve())
    for argv in (
        ["eval-narratives", str(ledger), "--cases", cases, "--runs-dir", str(runs), "--out", str(report)],
        ["eval-narratives", str(ledger), "--cases", cases, "--runs-dir", str(runs), "--out", str(report),
         "--regrade"],
        ["eval-narratives", str(ledger), "--select", "--labels", str(tmp_path / "labels.csv"),
         "--cases", str(tmp_path / "c.json")],
    ):
        capsys.readouterr()
        assert main(argv) == 2, argv
        printed = capsys.readouterr().out
        assert printed.startswith(f"refused: {controls_path(ledger)} sets controls other than the "
                                  "synthetic company's on the default synthetic ledger"), printed
        assert printed.count("\n") == 1
        assert "built under approvers controller, mchen (JET-12); approval limit $10,000" in printed
    assert not runs.exists() and not report.exists() and not (tmp_path / "c.json").exists()

    # the defaults restated (another order, a float): the committed rows re-grade from them
    controls_path(ledger).write_text(json.dumps(
        {"version": 1, "manual_entry_approvers": ["mchen", "controller"], "approval_limit": 10000.0}))
    committed = sorted(narrative_eval.RUNS_ROOT.resolve().glob("*/results.jsonl"))
    assert committed
    shutil.copytree(committed[-1].parent, runs)
    capsys.readouterr()
    assert main(["eval-narratives", str(ledger), "--cases", cases, "--runs-dir", str(runs),
                 "--out", str(report), "--regrade"]) == 0
    printed = capsys.readouterr().out
    assert printed.startswith(f"Controls from {controls_path(ledger)}: approvers controller, mchen")
    assert "Graded 17/17 cases" in printed and report.exists()


def test_a_controls_file_naming_the_companys_user_quiets_jet12_on_the_recorded_quarter(qbo_env, capsys):
    """All three journal entries of the recorded quarter fired JET-12 because the approver list
    was the synthetic company's. A pull says so; the company's own list is read by every command."""
    out = qbo_env.root / "data" / "qbo-ledger.csv"
    assert _replay_to(out) == 0
    assert (f"Controls: none at {controls_path(out)}, so JET-12 and JET-06 test this company against "
            "the synthetic company's") in capsys.readouterr().out
    assert main(["test", str(out), "--only", "JET-12"]) == 0
    assert "Raised 3 flag(s) on 3 entrie(s)" in capsys.readouterr().out

    controls_path(out).write_text(json.dumps(
        {"version": 1, "manual_entry_approvers": ["qbo-user-1"], "approval_limit": 10000}))
    assert main(["test", str(out), "--only", "JET-12"]) == 0
    printed = capsys.readouterr().out
    assert printed.startswith(f"Controls from {controls_path(out)}: approvers qbo-user-1 (JET-12); "
                              "approval limit $10,000 (JET-06)\n")
    assert "Raised 0 flag(s) on 0 entrie(s)" in printed
    assert main(["summary", str(out), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)  # still one JSON document
    assert payload["flags_by_test"]["JET-12"] == 0 and payload["flags_by_test"]["JET-01"] == 4
    assert _replay_to(out) == 0  # a re-pull keeps the company's controls and says nothing of them
    assert "Controls: none" not in capsys.readouterr().out


def test_generate_says_when_a_controls_file_already_sits_beside_the_new_ledger(tmp_path, capsys):
    argv = ["generate", "--start", "2024-01-01", "--end", "2024-01-31", "--out-dir", str(tmp_path)]
    assert main(argv) == 0
    assert "controls" not in capsys.readouterr().out
    controls_path(tmp_path / "ledger.csv").write_text("{}")
    assert main(argv) == 0
    assert (f"Note: {controls_path(tmp_path / 'ledger.csv')} sits beside the new ledger, so every "
            "command tests it against those controls") in capsys.readouterr().out
    controls_path(tmp_path / "ledger.csv").unlink()
    os.symlink(tmp_path / "gone.json", controls_path(tmp_path / "ledger.csv"))  # refused, so said
    assert main(argv) == 0
    assert "Note: " in capsys.readouterr().out


def test_score_puts_each_archetype_against_the_models_budget(tmp_path, capsys):
    """Normal entries relabelled as held out stand in for the real ones: no test scores a
    held-out recipe before the measurement."""
    import pandas as pd

    from ledgerlens import evaluate

    main(["generate", "--start", "2024-01-01", "--end", "2024-06-30", "--out-dir", str(tmp_path)])
    ledger = str(tmp_path / "ledger.csv")
    assert main(["score", ledger, "--out", str(tmp_path / "combined.csv")]) == 0
    combined = pd.read_csv(tmp_path / "combined.csv", keep_default_na=False)
    labels = pd.read_csv(tmp_path / "labels.csv", keep_default_na=False)
    normal = combined.loc[~combined["entry_id"].isin(labels.loc[labels["is_anomaly"], "entry_id"])
                          & ~combined["rule_flag"]]  # stand-ins for held-out entries: no rule fired
    picked = list(normal.loc[normal["model_flag"], "entry_id"][:5]) + list(
        normal.loc[~normal["model_flag"], "entry_id"][:3])  # five in the budget, three not
    labels.loc[labels["entry_id"].isin(picked), ["is_anomaly", "anomaly_type"]] = [True, "token_amount"]
    labels.to_csv(tmp_path / "relabelled.csv", index=False)
    capsys.readouterr()
    assert main(["score", ledger, "--labels", str(tmp_path / "relabelled.csv")]) == 0
    out = capsys.readouterr().out
    table = out.split("--- each archetype against the model's budget ---\n", 1)[1]
    assert table.splitlines()[0].split() == [
        "anomaly_type", "n", "rule_caught", "model_in_budget", "chance", "model_recall"]
    assert table.splitlines()[1].split()[:4] == ["token_amount", "8", "0", "5"]  # held out first
    budget, population = int(combined["model_flag"].sum()), len(combined)
    chance = 8 * budget / population
    assert ("Held-out archetypes, which no test describes: 5 of 8 in the budget "
            f"({budget:,} of {population:,} entries), against {chance:.2f} by chance "
            f"({5 / chance:.1f}x).") in out
    assert out.index(evaluate.MODEL_TIER_CAVEAT[:40]) < out.index("--- each archetype against")


def test_report_score_and_narrate_flag_a_pull_by_its_companys_controls(qbo_env, capsys, monkeypatch, llm):
    """The rule tier's flags reach the workpaper, the tier comparison and the narration prompt,
    and each has to have been raised against the company's controls."""
    import pandas as pd

    from ledgerlens import cli
    from ledgerlens.narrate import Narrator

    out = qbo_env.root / "data" / "qbo-ledger.csv"
    assert _replay_to(out) == 0
    controls_path(out).write_text(json.dumps(
        {"version": 1, "manual_entry_approvers": ["qbo-user-1"], "approval_limit": 10000}))
    workpaper, combined = qbo_env.root / "wp.xlsx", qbo_env.root / "combined.csv"
    assert main(["report", str(out), "--no-model", "--out", str(workpaper)]) == 0
    fired = set(pd.read_excel(workpaper, sheet_name="All flags")["test_id"])
    assert "JET-01" in fired and "JET-12" not in fired
    import openpyxl

    cells = {row[0].value: row[1].value for row in openpyxl.load_workbook(workpaper)["Summary"].iter_rows()
             if row[0].value}
    assert (cells["JET-12 approvers"], cells["Controls file"]) == ("qbo-user-1", str(controls_path(out)))
    assert main(["score", str(out), "--out", str(combined)]) == 0
    tests_fired = pd.read_csv(combined)["tests_fired"].fillna("")
    assert tests_fired.str.contains("JET-01").any() and not tests_fired.str.contains("JET-12").any()
    client = llm.client()
    monkeypatch.setattr(cli, "Narrator", lambda **kw: Narrator(client=client, **kw))
    assert main(["narrate", str(out), "--db", str(qbo_env.root / "r.sqlite"), "--top", "3",
                 "--no-model"]) == 0
    prompts = [call["messages"][0]["content"] for call in client.calls]
    assert len(prompts) == 3 and any("JET-01" in p for p in prompts)
    assert not any("JET-12" in p or "approved list" in p for p in prompts)


def test_a_ledger_named_from_the_home_directory_is_read_with_the_controls_beside_it(
        two_ledgers, tmp_path, monkeypatch, capsys):
    """pandas expands a leading "~" when it reads the ledger. The controls file beside it was
    looked for under a directory named "~", so a quoted path (as an iCloud path with spaces is
    typed) was tested against the synthetic company's controls, and `test` said nothing."""
    import shutil

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "books").mkdir()
    shutil.copy(_pair(two_ledgers)[0], tmp_path / "books" / "acme.csv")
    (tmp_path / "books" / "acme.controls.json").write_text(json.dumps(
        {"version": 1, "manual_entry_approvers": ["controller"], "approval_limit": 10000}))
    capsys.readouterr()
    assert main(["test", "~/books/acme.csv", "--only", "JET-12"]) == 0
    assert capsys.readouterr().out.startswith(
        f"Controls from {tmp_path / 'books' / 'acme.controls.json'}: approvers controller (JET-12)")
    assert main(["summary", "~/books/acme.csv", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["controls"]["manual_entry_approvers"] == ["controller"]


def test_pull_qbo_judges_and_writes_one_path_when_out_starts_with_a_tilde(qbo_env, monkeypatch, capsys):
    """The guard judged the literal "~/..." while pandas wrote the CSV to the home directory;
    the identity file went beside neither."""
    home = qbo_env.root / "home"
    (home / "data").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    assert _replay_to("~/data/qbo-ledger.csv") == 0
    printed = capsys.readouterr().out
    assert (home / "data" / "qbo-ledger.csv").exists()
    assert (home / "data" / "qbo-ledger.identity.json").exists()
    assert not (qbo_env.root / "~").exists()
    assert f"Controls: none at {home / 'data' / 'qbo-ledger.controls.json'}" in printed
    (home / ".git").mkdir()  # the home directory a checkout: only its data/ may hold books
    assert _replay_to("~/books/qbo-ledger.csv") == 2
    assert capsys.readouterr().out.startswith("refused: ") and not (home / "books").exists()



def test_every_command_that_used_a_controls_file_says_so_first_in_one_line(
        two_ledgers, tmp_path, capsys, monkeypatch, llm):
    """README: a command that used a file says so in one line before its output. The folder's
    name holds a newline: the line, and an error line naming the file, stay one line each."""
    import shutil

    from ledgerlens import cli
    from ledgerlens.narrate import Narrator
    from ledgerlens.summary import one_line

    folder = tmp_path / "a\nb"
    folder.mkdir()
    ledger = folder / "books.csv"
    shutil.copy(_pair(two_ledgers)[0], ledger)
    controls_path(ledger).write_text(json.dumps(
        {"version": 1, "manual_entry_approvers": ["controller", "mchen"], "approval_limit": 2500.5}))
    client = llm.client()
    monkeypatch.setattr(cli, "Narrator", lambda **kw: Narrator(client=client, **kw))
    said = (f"Controls from {one_line(controls_path(ledger))}: approvers controller, mchen (JET-12); "
            "approval limit $2,500.50 (JET-06)")
    for argv in (
        ["test", str(ledger)], ["score", str(ledger)],
        ["report", str(ledger), "--no-model", "--out", str(tmp_path / "wp.xlsx")],
        ["narrate", str(ledger), "--no-model", "--top", "0", "--db", str(tmp_path / "r.sqlite")],
        ["eval-narratives", str(ledger), "--select", "--labels", _pair(two_ledgers)[1],
         "--cases", str(tmp_path / "c.json")],
    ):
        capsys.readouterr()
        assert main(argv) == 0, argv
        assert capsys.readouterr().out.splitlines()[0] == said, argv
    assert client.calls == []
    controls_path(ledger).write_text("{}")
    capsys.readouterr()
    assert main(["test", str(ledger)]) == 2
    printed = capsys.readouterr().out
    assert printed.count("\n") == 1 and one_line(controls_path(ledger)) in printed



def test_pull_qbo_keeps_a_dot_slash_tilde_literal_as_the_shell_does(qbo_env, monkeypatch, capsys):
    """Path("./~/x.csv") is spelled "~/x.csv", which pandas sends home: the books went into a
    checkout under the home directory (its synthetic ledger overwritten) past the guard."""
    home = qbo_env.root / "home"
    (home / "proj" / ".git").mkdir(parents=True)
    (home / "proj" / "data").mkdir()
    (home / "proj" / "data" / "ledger.csv").write_text("synthetic")
    monkeypatch.setenv("HOME", str(home))
    assert _replay_to("./~/proj/books.csv") == 0
    capsys.readouterr()
    assert (qbo_env.root / "~" / "proj" / "books.csv").exists()
    assert (qbo_env.root / "~" / "proj" / "books.identity.json").exists()
    assert not (home / "proj" / "books.csv").exists() and not (home / "proj" / "books.identity.json").exists()
    assert _replay_to("./~/proj/data/ledger.csv") == 0
    assert (home / "proj" / "data" / "ledger.csv").read_text() == "synthetic"


# --- ledgerlens sample ---------------------------------------------------------------

def _sample(two_ledgers, capsys, *extra):
    capsys.readouterr()
    code = main(["sample", str(two_ledgers / "a" / "ledger.csv"), *extra])
    return code, capsys.readouterr().out


def test_sample_prints_a_memo_that_repeats_from_its_seed(two_ledgers, capsys):
    code, first = _sample(two_ledgers, capsys, "--method", "mus", "--materiality", "50000", "--seed", "7")
    assert code == 0
    assert first.startswith("LedgerLens selection memo, ")
    for part in ("Method       monetary unit sampling", "Seed         7 (given)",
                 "clearly trivial $2,500.00 (5%)", "Sampling interval", "Selected entries"):
        assert part in first, part
    assert _sample(two_ledgers, capsys, "--materiality", "50000", "--seed", "7") == (0, first)  # mus by default


def test_a_drawn_seed_is_stated_and_repeats_the_selection(two_ledgers, capsys):
    code, drawn = _sample(two_ledgers, capsys, "--materiality", "50000")
    assert code == 0
    seed = re.search(r"Seed {9}(\d+) \(drawn; run again with --seed (\d+) to repeat", drawn)
    assert seed and seed.group(1) == seed.group(2)
    _, again = _sample(two_ledgers, capsys, "--materiality", "50000", "--seed", seed.group(1))
    assert drawn.split("Selected entries")[1] == again.split("Selected entries")[1]


def test_sample_json_is_one_document(two_ledgers, capsys):
    code, out = _sample(two_ledgers, capsys, "--materiality", "50000", "--seed", "7",
                        "--format", "json")
    assert code == 0
    payload = json.loads(out)
    assert (payload["method"], payload["seed"], payload["seed_drawn"]) == ("mus", 7, False)
    assert payload["selected"] and payload["materiality"]["performance"] == 37500.0


def test_sample_stratified_examines_everything_at_performance_in_full(two_ledgers, capsys):
    code, out = _sample(two_ledgers, capsys, "--method", "stratified", "--materiality", "20000",
                        "--size", "10", "--seed", "3", "--format", "json")
    assert code == 0
    payload = json.loads(out)
    full = [r for r in payload["selected"] if r["band"] == "full"]
    assert all(r["amount"] >= 15000 for r in full)
    assert len(payload["selected"]) - len(full) == 10
    assert payload["parameters"]["examined_in_full"] == len(full)
    assert payload["parameters"]["strata"] == len(payload["parameters"]["bands"]) == 3  # the default


@pytest.mark.parametrize("extra, said", [
    (["--materiality", "0"], "error: materiality must be above 0"),
    (["--materiality", "50,000"], 'write 50000, not "50,000"'),
    (["--materiality", "50000", "--performance", "2"], "performance share must be above 0 and below 1"),
    (["--materiality", "50000", "--trivial", "0.9"], "must be below the performance share"),
    (["--materiality", "50000", "--size", "5"], "error: --size does not apply to --method mus"),
    (["--materiality", "50000", "--method", "stratified"], "error: --method stratified needs --size"),
    (["--materiality", "50000", "--method", "stratified", "--size", "5", "--confidence", "0.9"],
     "error: --confidence does not apply to --method stratified"),
    (["--materiality", "50000", "--method", "stratified", "--size", "999999"],
     "entries below performance materiality"),
    (["--materiality", "50000", "--method", "stratified", "--size", "5", "--strata", "21"],
     "strata must be a whole number from 1 to 20"),
    (["--materiality", "50000", "--seed", "-1"], "seed must be a whole number of 0 or more"),
    (["--materiality", "50000", "--confidence", "1"], "confidence must be above 0 and below 1"),
    (["--materiality", "50000", "--fiscal-year", "2023"], "no entry in fiscal year 2023 (it holds 2024)"),
    (["--materiality", "50000", "--fiscal-year", "x"], "error: fiscal year must be a whole number"),
    (["--materiality", "50000", "--method", "stratified", "--size", "0"], "error: size must be a whole number"),
    (["--materiality", "50000", "--method", "stratified", "--size", "x"], "error: size must be a whole number"),
    (["--materiality", "50000", "--method", "stratified", "--size", "5", "--strata", "0"],
     "error: strata must be a whole number from 1 to 20"),
    (["--materiality", "50000", "--seed", "1.5"], "error: seed must be a whole number of 0 or more"),
    # isdigit passes these and int() does not: they were a traceback
    (["--materiality", "50000", "--seed=+-5"], "error: seed must be a whole number of 0 or more"),
    (["--materiality", "50000", "--seed=" + chr(0xB2)], "error: seed must be a whole number of 0 or more"),
    (["--materiality", "50000", "--fiscal-year=++2024"], "error: fiscal year must be a whole number"),
    (["--materiality", "50000", "--method", "stratified", "--size=+-3"], "error: size must be a whole number"),
    (["--materiality", "50000", "--method", "stratified", "--size", "5", "--strata=" + chr(0x2460)],
     "error: strata must be a whole number from 1 to 20"),
])
def test_sample_refuses_what_it_cannot_use_in_one_line(two_ledgers, capsys, extra, said):
    code, out = _sample(two_ledgers, capsys, *extra)
    assert code == 2 and said in out
    assert out.startswith("error: ") and out.count("\n") == 1


def test_sample_needs_a_materiality(two_ledgers, capsys):
    with pytest.raises(SystemExit) as exited:
        main(["sample", str(two_ledgers / "a" / "ledger.csv")])
    assert exited.value.code == 2
    assert "--materiality" in capsys.readouterr().err


def test_sample_says_when_the_ledger_cannot_be_read(tmp_path, capsys):
    assert main(["sample", str(tmp_path / "missing.csv"), "--materiality", "50000"]) == 2
    out = capsys.readouterr().out
    assert out.startswith("error: cannot read the ledger") and out.count("\n") == 1


def test_a_memo_is_written_inside_a_checkout_only_under_out(two_ledgers, tmp_path, capsys):
    from ledgerlens.connectors.tokens import repository_root

    if repository_root(tmp_path) is not None:
        pytest.skip(f"{tmp_path} is inside a git repository")
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "docs").mkdir()
    for target in (repo / "memo.md", repo / "docs" / "memo.md"):
        code, out = _sample(two_ledgers, capsys, "--materiality", "50000", "--seed", "7",
                            "--out", str(target))
        assert code == 2 and out.startswith("refused: ")
        assert "a selection memo is never written where it could be committed" in out
    assert not (repo / "memo.md").exists() and list((repo / "docs").iterdir()) == []
    target = repo / "out" / "memo.md"
    code, out = _sample(two_ledgers, capsys, "--materiality", "50000", "--seed", "7",
                        "--format", "markdown", "--out", str(target))
    assert code == 0 and out == f"Selection memo (markdown) written to {target}\n"
    assert target.read_text(encoding="utf-8").startswith("## LedgerLens selection memo, ")


def test_sample_needs_the_year_named_for_a_ledger_of_several(tmp_path, capsys):
    main(["generate", "--start", "2024-12-01", "--end", "2025-01-31", "--out-dir", str(tmp_path)])
    ledger = str(tmp_path / "ledger.csv")
    capsys.readouterr()
    assert main(["sample", ledger, "--materiality", "50000"]) == 2
    out = capsys.readouterr().out
    assert out.startswith("error: cannot select from the ledger") and out.count("\n") == 1
    assert "spans fiscal years 2024, 2025" in out and "--fiscal-year" in out
    assert main(["sample", ledger, "--materiality", "50000", "--fiscal-year", "2025", "--seed", "1",
                 "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["population"]["fiscal_year"] == 2025 and payload["population"]["other_years"] > 0


def test_sample_files_a_ledger_under_its_identity(two_ledgers, tmp_path, capsys):
    ledger = tmp_path / "books.csv"
    ledger.write_bytes((two_ledgers / "a" / "ledger.csv").read_bytes())
    (tmp_path / "books.identity.json").write_text(json.dumps({"ledger_id": "qbo:9130357"}))
    capsys.readouterr()
    assert main(["sample", str(ledger), "--materiality", "50000", "--seed", "1"]) == 0
    assert "Identity     qbo:9130357" in capsys.readouterr().out


# --- the materiality band beside the risk score: test, summary, report ---------------------

def _two_year_ledger(tmp_path):
    main(["generate", "--start", "2024-12-01", "--end", "2025-01-31", "--out-dir", str(tmp_path)])
    return str(tmp_path / "ledger.csv")


def test_test_prints_the_figures_and_each_top_entry_s_band(two_ledgers, capsys):
    from ledgerlens.materiality import BAND_NOTE, FISCAL_YEAR_NOTE

    ledger, _ = _pair(two_ledgers)
    capsys.readouterr()
    assert main(["test", ledger, "--materiality", "50000"]) == 0
    out = capsys.readouterr().out
    assert ("Materiality $50,000.00 overall; performance $37,500.00 (75%); clearly trivial "
            "$2,500.00 (5%); fiscal year 2024\n") in out
    counts = re.search(r"Flagged entries by materiality band: (.*)", out).group(1)
    assert counts.startswith("material ") and counts.endswith(", other year 0")
    flagged = int(re.search(r"flag\(s\) on ([\d,]+) entrie", out).group(1).replace(",", ""))
    assert sum(int(n) for n in re.findall(r" (\d+)(?:,|$)", counts)) == flagged
    top = out.split("by risk score:")[1].split("\n\n")[0].strip().splitlines()
    assert top and all(re.search(r"\$[\d,]+\.\d\d  (material|above performance|below performance|"
                                 r"clearly trivial)$", line) for line in top)
    page = " ".join(out.split())
    assert " ".join(BAND_NOTE.split()) in page and " ".join(FISCAL_YEAR_NOTE.split()) in page
    assert main(["test", ledger]) == 0
    plain = capsys.readouterr().out
    assert "Materiality" not in plain and "band" not in plain and "fiscal year" not in plain


def test_test_writes_the_band_to_its_csv_only_when_a_materiality_was_given(two_ledgers, tmp_path, capsys):
    import pandas as pd

    ledger, _ = _pair(two_ledgers)
    out = tmp_path / "scored.csv"
    assert main(["test", ledger, "--out", str(out), "--materiality", "50000"]) == 0
    banded = pd.read_csv(out)
    assert list(banded.columns).index("materiality_band") == list(banded.columns).index("risk_score") + 4
    assert set(banded["materiality_band"]) <= {"material", "above performance", "below performance",
                                               "clearly trivial", "no amount", "negative"}
    assert main(["test", ledger, "--out", str(out)]) == 0
    assert "materiality_band" not in pd.read_csv(out).columns


@pytest.mark.parametrize("command", [["test"], ["summary"], ["report", "--no-model"]])
@pytest.mark.parametrize("flag", [["--performance", "0.5"], ["--trivial", "0.01"], ["--fiscal-year", "2024"]])
def test_a_share_or_a_year_without_the_figure_is_refused_before_the_ledger_is_read(
        tmp_path, capsys, command, flag):
    assert main([command[0], str(tmp_path / "missing.csv"), *command[1:], *flag]) == 2
    assert capsys.readouterr().out == f"error: {flag[0]} needs --materiality, the figure it qualifies\n"


@pytest.mark.parametrize("command", [["test"], ["summary"], ["report", "--no-model"]])
def test_a_materiality_that_cannot_be_used_is_refused_before_the_ledger_is_read(tmp_path, capsys, command):
    assert main([command[0], str(tmp_path / "missing.csv"), *command[1:], "--materiality", "-5"]) == 2
    out = capsys.readouterr().out
    assert out.startswith("error: materiality must be above 0") and out.count("\n") == 1


@pytest.mark.parametrize("command", [["test"], ["summary", "--format", "json"], ["report", "--no-model"]])
def test_a_ledger_of_several_years_needs_the_year_the_figures_are_set_for(tmp_path, capsys, command):
    ledger = _two_year_ledger(tmp_path)
    extra = ["--out", str(tmp_path / "wp.xlsx")] if command[0] == "report" else []
    capsys.readouterr()
    assert main([command[0], ledger, *command[1:], *extra, "--materiality", "50000"]) == 2
    out = capsys.readouterr().out
    assert out.startswith("error: the ledger spans fiscal years 2024, 2025") and out.count("\n") == 1
    assert "--fiscal-year" in out
    assert main([command[0], ledger, *command[1:], *extra, "--materiality", "50000",
                 "--fiscal-year", "2025"]) == 0
    out = capsys.readouterr().out
    if command[0] == "summary":
        block = json.loads(out)["materiality"]
        assert block["fiscal_year"] == 2025 and sum(block["flagged_by_band"].values()) > 0
    elif command[0] == "test":
        assert "fiscal year 2025" in out


def test_summary_carries_the_figures_the_bands_and_each_entry_s_band(two_ledgers, capsys):
    from ledgerlens.materiality import BAND_NOTE, BANDS, FISCAL_YEAR_NOTE, OTHER_YEAR

    ledger, _ = _pair(two_ledgers)
    capsys.readouterr()
    assert main(["summary", ledger, "--materiality", "50000", "--performance", "0.6",
                 "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    block = payload["materiality"]
    assert list(block)[:2] == ["note", "fiscal_year_note"]
    assert (block["note"], block["fiscal_year_note"]) == (BAND_NOTE, FISCAL_YEAR_NOTE)
    assert (block["overall"], block["performance"], block["clearly_trivial"], block["fiscal_year"]) == (
        50000.0, 30000.0, 2500.0, 2024)
    assert list(block["flagged_by_band"]) == [*BANDS, OTHER_YEAR]
    assert sum(block["flagged_by_band"].values()) == payload["flagged"]
    assert payload["top_exceptions"] and all(e["materiality_band"] in BANDS for e in payload["top_exceptions"])
    assert main(["summary", ledger, "--format", "json"]) == 0
    plain = json.loads(capsys.readouterr().out)
    assert "materiality" not in plain and all("materiality_band" not in e for e in plain["top_exceptions"])


def test_report_puts_the_band_beside_the_amount_and_the_figures_on_the_summary_sheet(
        two_ledgers, tmp_path, capsys):
    import openpyxl

    from ledgerlens.materiality import BAND_NOTE, BANDS

    ledger, _ = _pair(two_ledgers)
    out = tmp_path / "wp.xlsx"
    assert main(["report", ledger, "--no-model", "--out", str(out), "--materiality", "50000"]) == 0
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == ["Summary", "Exceptions", "All flags", "Benford", "Methodology"]
    header = [c.value for c in wb["Exceptions"][1]]
    assert header.index("materiality_band") == header.index("entry_amount") + 1
    column = header.index("materiality_band")
    values = {row[column] for row in wb["Exceptions"].iter_rows(min_row=2, values_only=True)}
    assert values and values <= set(BANDS)
    cells = {str(c.value) for row in wb["Summary"].iter_rows() for c in row if c.value}
    assert {"Overall materiality", "$50,000.00", "Performance materiality", "$37,500.00 (75% of overall)",
            "Clearly trivial", "$2,500.00 (5% of overall)", "Fiscal year", "2024",
            "Flagged entries by band", "Read the band as", BAND_NOTE} <= cells
    text = " ".join(str(c.value) for row in wb["Methodology"].iter_rows() for c in row if c.value)
    assert "Materiality" in text and "never part of it" in text
    assert main(["report", ledger, "--no-model", "--out", str(out)]) == 0
    assert "materiality_band" not in [c.value for c in openpyxl.load_workbook(out)["Exceptions"][1]]


def test_two_stray_flags_are_refused_in_the_plural(tmp_path, capsys):
    assert main(["test", str(tmp_path / "missing.csv"), "--performance", "0.5", "--trivial", "0.01"]) == 2
    assert capsys.readouterr().out == "error: --performance, --trivial need --materiality, the figure they qualify\n"


def test_a_run_that_flags_nothing_still_prints_the_bands_without_a_second_blank_line(two_ledgers, capsys):
    ledger, _ = _pair(two_ledgers)
    capsys.readouterr()
    assert main(["test", ledger, "--only", "JET-09", "--materiality", "50000"]) == 0
    out = capsys.readouterr().out
    assert "Flagged entries by materiality band: material 0," in out and "\n\n\n" not in out


def test_summary_refuses_a_multi_year_ledger_before_either_tier_runs(tmp_path, capsys, monkeypatch):
    from ledgerlens import cli

    class NeverLoaded:
        def __init__(self, *args, **kwargs):
            pass

        def load(self):
            raise AssertionError("the tiers ran before the year was refused")

    monkeypatch.setattr(cli, "LedgerContext", NeverLoaded)
    ledger = _two_year_ledger(tmp_path)
    capsys.readouterr()
    assert main(["summary", ledger, "--materiality", "50000"]) == 2
    out = capsys.readouterr().out
    assert out.startswith("error: the ledger spans fiscal years 2024, 2025") and out.count("\n") == 1


def test_generate_realistic_writes_three_files_with_its_seed(tmp_path, monkeypatch, capsys):
    """Without --seed the realistic seed is passed; the spy generates with another one."""
    from conftest import DEV_SEEDS

    from ledgerlens import cli
    from ledgerlens.realistic import REALISTIC_SEED

    seen, real = {}, cli.generate_realistic_ledger

    def spy(**kwargs):
        seen.update(kwargs)
        # a development seed: the measured ledgers are built only for
        # tests/test_realistic_measurement.py (the session fixtures it uses and its run of
        # `generate`), each checked against its pins
        return real(**{**kwargs, "seed": DEV_SEEDS[1]})

    monkeypatch.setattr(cli, "generate_realistic_ledger", spy)
    assert main(["generate", "--realistic", "--start", "2024-01-01", "--end", "2024-02-29",
                 "--out-dir", str(tmp_path)]) == 0
    assert seen["seed"] == REALISTIC_SEED
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "realistic-activity.csv", "realistic-labels.csv", "realistic-ledger.csv"]
    out = capsys.readouterr().out
    assert "realistic entries added" in out and re.search(r"\d+\.\d\d lines per added entry", out)


def test_generate_realistic_with_a_seed_passes_it_on(tmp_path, monkeypatch):
    from ledgerlens import cli

    seen, real = {}, cli.generate_realistic_ledger

    def spy(**kwargs):
        seen.update(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(cli, "generate_realistic_ledger", spy)
    assert main(["generate", "--realistic", "--seed", "101", "--start", "2024-01-01",
                 "--end", "2024-01-31", "--out-dir", str(tmp_path)]) == 0
    assert seen["seed"] == 101


def test_realistic_and_held_out_together_are_refused(tmp_path, capsys):
    out_dir = tmp_path / "never"
    assert main(["generate", "--realistic", "--held-out", "--out-dir", str(out_dir)]) == 2
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1 and lines[0].startswith("error: ")
    assert not out_dir.exists()


def _realistic_files(tmp_path):
    assert main(["generate", "--realistic", "--seed", "101", "--start", "2024-01-01",
                 "--end", "2024-03-31", "--out-dir", str(tmp_path)]) == 0
    return (str(tmp_path / "realistic-ledger.csv"), str(tmp_path / "realistic-labels.csv"),
            str(tmp_path / "realistic-activity.csv"))


@pytest.mark.parametrize("command", ["test", "score"])
def test_test_and_score_print_the_activity_table_only_when_asked(tmp_path, capsys, command):
    ledger, labels, activity = _realistic_files(tmp_path)
    capsys.readouterr()
    assert main([command, ledger, "--labels", labels]) == 0
    plain = capsys.readouterr().out
    assert "Flags by activity type" not in plain
    assert main([command, ledger, "--labels", labels, "--activity", activity]) == 0
    with_table = capsys.readouterr().out
    head, sep, table = with_table.partition("\nFlags by activity type:")
    assert sep and head == plain  # everything before the heading is what it was without it
    for kind in ("ordinary", "payroll", "allocation"):
        assert re.search(rf"^\s*{kind}\s", table, re.M)
    assert re.search(r"\d+\.\d%", table)


def test_a_mismatched_activity_file_is_refused_in_one_line(tmp_path, capsys):
    ledger, _, activity = _realistic_files(tmp_path)
    short = tmp_path / "short.csv"
    rows = Path(activity).read_text().splitlines()
    short.write_text("\n".join(rows[:-1]) + "\n")
    capsys.readouterr()
    for command in ("test", "score"):
        assert main([command, ledger, "--activity", str(short)]) == 2
        out = capsys.readouterr().out.strip().splitlines()
        assert len(out) == 1 and out[0].startswith("refused: ") and "no activity" in out[0]


# --- the dashboard command: what it hands to Streamlit, which these tests do not need ---

class Server:
    """Stands in for the Streamlit process: what it was started with, and how it ended."""

    def __init__(self, ends=(0,)):
        self.ends, self.command, self.env = list(ends), None, None

    def __call__(self, command, env):
        self.command, self.env = command, env
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        assert not self.ends, "left before the server had ended"

    def wait(self):
        end = self.ends.pop(0)
        if isinstance(end, BaseException):
            raise end
        return end


@pytest.fixture
def server(monkeypatch, tmp_path):
    from ledgerlens import cli

    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    for name in ("ledger.csv", "labels.csv", "company.csv", "known.csv"):
        (tmp_path / "data" / name).write_text("x\n")
    for name in [name for name in os.environ if name.startswith("STREAMLIT_")]:
        monkeypatch.delenv(name)
    stand_in = Server()
    monkeypatch.setattr(cli.subprocess, "Popen", stand_in)
    monkeypatch.setattr(cli.metadata, "version", lambda name: "1.49.0")
    return stand_in


@pytest.mark.parametrize("argv, opened", [
    ([], ["data/ledger.csv", "data/labels.csv", "data/review.sqlite"]),
    # labels are never guessed for a ledger that was named, or a company's would be set aside unasked
    (["data/company.csv"], ["data/company.csv", "", "data/review.sqlite"]),
    (["data/company.csv", "--labels", "data/known.csv", "--db", "r.sqlite"], ["data/company.csv", "data/known.csv", "r.sqlite"]),
    (["--labels", "data/known.csv"], ["data/ledger.csv", "data/known.csv", "data/review.sqlite"])])
def test_dashboard_opens_the_packaged_page_on_the_paths_given(server, capsys, argv, opened):
    from ledgerlens import cli

    assert main(["dashboard", *argv]) == 0
    *streamlit, script, dashes = server.command[:-3]
    assert streamlit == [sys.executable, "-c", cli._STREAMLIT, "run"] and dashes == "--" and server.command[-3:] == opened
    script = Path(script)
    assert script.is_file() and script.parts[-3:] == ("ledgerlens", "dashboard", "app.py")
    assert opened[0] in capsys.readouterr().out


def test_dashboard_runs_no_file_of_the_folder_it_is_started_in(tmp_path):
    """`python -m` and `python -c` look for a module in the working folder first, and that is
    where a stranger's export was unpacked. A stand-in for Streamlit, so this runs without it."""
    from ledgerlens import cli

    package, folder = tmp_path / "site" / "streamlit" / "web", tmp_path / "folder"
    package.mkdir(parents=True)
    folder.mkdir()
    for init in (package.parent, package):
        (init / "__init__.py").write_text("")
    (package / "cli.py").write_text(
        "import calendar, sys\ndef main(prog_name): print(prog_name, sys.argv[1:], hasattr(calendar, 'monthrange'))\n")
    for name in ("calendar.py", "streamlit.py"):
        (folder / name).write_text("raise SystemExit('a file of the working folder ran')\n")
    run = subprocess.run([sys.executable, "-c", cli._STREAMLIT, "run", "x"], cwd=folder, text=True, capture_output=True,
                         env={**os.environ, "PYTHONPATH": str(tmp_path / "site")})
    assert (run.returncode, run.stdout) == (0, "streamlit ['run', 'x'] True\n"), run.stderr


def test_dashboard_answers_this_computer_only_unless_the_environment_says_otherwise(server, monkeypatch):
    settings = ("STREAMLIT_SERVER_ADDRESS", "STREAMLIT_BROWSER_GATHER_USAGE_STATS", "STREAMLIT_SERVER_SHOW_EMAIL_PROMPT")
    main(["dashboard"])
    assert [server.env[name] for name in settings] == ["localhost", "false", "false"]
    assert server.env["PATH"] == os.environ["PATH"]  # the rest of the environment goes with it
    server.ends = [0]
    monkeypatch.setenv("STREAMLIT_SERVER_ADDRESS", "192.0.2.7")
    main(["dashboard"])
    assert [server.env[name] for name in settings] == ["192.0.2.7", "false", "false"]


def test_dashboard_ends_as_the_server_does(server):
    server.ends = [KeyboardInterrupt(), 0]  # Ctrl+C reaches both: the command waits for the server to close
    assert main(["dashboard"]) == 0
    server.ends = [1]  # a port in use, say
    assert main(["dashboard"]) == 1


@pytest.mark.parametrize("argv, said", [
    (["data/none.csv"], "error: there is no ledger at data/none.csv\n"),
    (["data"], "error: there is no ledger at data\n"),
    (["--labels", "data/none.csv"], "error: there is no labels file at data/none.csv\n")])
def test_dashboard_starts_nothing_on_a_file_that_is_not_there(server, capsys, argv, said):
    assert main(["dashboard", *argv]) == 2
    assert capsys.readouterr().out == said and server.command is None


@pytest.mark.parametrize("installed", [None, "1.48.1", "0.89.0"])
def test_dashboard_says_what_is_missing(server, monkeypatch, capsys, installed):
    """No Streamlit, or one from before the version pyproject.toml asks for: beside an install
    made without the app extra, pip leaves an old one as it is."""
    from ledgerlens import cli

    def version(name):
        if installed is None:
            raise cli.metadata.PackageNotFoundError(name)
        return installed

    monkeypatch.setattr(cli.metadata, "version", version)
    assert main(["dashboard"]) == 2
    assert "pip install" in capsys.readouterr().out and server.command is None
    Path("data/ledger.csv").unlink()
    assert main(["dashboard"]) == 2
    assert "`ledgerlens generate`" in capsys.readouterr().out
