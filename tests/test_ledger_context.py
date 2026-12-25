"""The read-only query layer, on every supported Python (no MCP import)."""

import json
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from ledgerlens.benford import SMALL_SAMPLE_NOTE, benford_test
from ledgerlens.generate import generate_ledger
from ledgerlens.ingest import ledger_identity, prepare
from ledgerlens.ledger_context import (
    ENV_LEDGER,
    ENV_REVIEW_DB,
    LedgerContext,
    LedgerNotLoaded,
    records,
)
from ledgerlens.review import Decision, ReviewStore
from ledgerlens.schema import REQUIRED_COLUMNS


@pytest.fixture(scope="module")
def context(small_ledger):
    ledger, _ = small_ledger
    return LedgerContext(ledger).load()


def test_summary_is_json_safe_and_counts_the_population(context):
    summary = context.summary()
    json.dumps(summary)
    assert summary["entries"] == context.combined["entry_id"].nunique()
    assert summary["flagged"] > 0
    assert sum(summary["flags_by_test"].values()) == summary["flags_raised"]
    assert "Isolation Forest" in summary["model"]
    assert "a question, not a finding" in summary["caveat"]


def test_top_exceptions_are_ordered_and_limited(context):
    top = context.top_exceptions(limit=5)
    json.dumps(top)
    assert top["count"] == 5
    assert top["matching"] == int((context.combined["risk_score"] > 0).sum())
    scores = [e["risk_score"] for e in top["entries"]]
    assert scores == sorted(scores, reverse=True)
    assert all(e["reasons"] for e in top["entries"])


def test_top_exceptions_filters_by_year_period_and_agreement(context):
    c = context.combined
    year = int(c["fiscal_year"].iloc[0])
    top = context.top_exceptions(limit=50, fiscal_year=year, period_from=1, period_to=2)
    assert all(e["fiscal_year"] == year and 1 <= e["period"] <= 2 for e in top["entries"])
    expected = int(((c["risk_score"] > 0) & (c["fiscal_year"] == year)
                    & c["period"].between(1, 2)).sum())
    assert top["matching"] == expected

    rules_only = context.top_exceptions(limit=100, agreement="rules only")
    assert all(e["agreement"] == "rules only" for e in rules_only["entries"])


def test_explain_entry_has_lines_flags_scores_and_no_review_without_a_store(context):
    entry_id = context.top_exceptions(limit=1)["entries"][0]["entry_id"]
    detail = context.explain_entry(entry_id)
    json.dumps(detail)
    assert detail["entry"]["entry_id"] == entry_id
    assert len(detail["lines"]) >= 2
    assert detail["flags"] and all(f["reason"] for f in detail["flags"])
    assert detail["narrative"] is None
    assert detail["decisions"] == []


def test_explain_unknown_entry_raises_keyerror(context):
    with pytest.raises(KeyError, match="JE-0000-000000"):
        context.explain_entry("JE-0000-000000")


def test_review_data_is_read_but_a_database_is_never_created(small_ledger, tmp_path):
    ledger, _ = small_ledger
    db = tmp_path / "review.sqlite"
    context = LedgerContext(ledger, review_db=db).load()

    status = context.review_status()
    assert status["exists"] is False
    assert status["outstanding"] == status["flagged"]
    assert status["ledger_id"] == context.ledger_id == ledger_identity(ledger)
    assert status["other_ledgers"] == {}
    assert not db.exists()

    entry_id = context.top_exceptions(limit=1)["entries"][0]["entry_id"]
    store = ReviewStore(db, context.ledger_id)
    seen = store.save_narrative(entry_id, {"summary": "s", "why_flagged": "w",
                                           "evidence_to_request": ["e"],
                                           "suggested_control": "c", "confidence": "low"}, model="m")
    store.record(Decision(entry_id, "dismiss", "ana", "routine", narrative_id=seen))

    status = context.review_status()
    assert status["exists"] is True
    assert status["decided"] == 1
    assert status["by_decision"] == {"dismiss": 1}
    assert status["narratives"] == 1
    assert status["outstanding"] == status["flagged"] - 1

    detail = context.explain_entry(entry_id)
    assert detail["decisions"][0]["decision"] == "dismiss"
    assert detail["decisions"][0]["narrative_id"] == seen
    assert detail["narrative"]["summary"] == "s"
    assert detail["narrative"]["id"] == seen
    assert [v["id"] for v in detail["narrative_history"]] == [seen]
    top = context.top_exceptions(limit=1)["entries"][0]
    assert top["decision"] == "dismiss"
    assert top["narrative_summary"] == "s"
    assert top["narrative_superseded"] is False

    # A rewrite after the decision: the latest note is shown, every version is
    # reachable, and the rows say the decision was made against an earlier one.
    newer = store.save_narrative(entry_id, {"summary": "s2", "why_flagged": "w",
                                            "evidence_to_request": ["e"],
                                            "suggested_control": "c", "confidence": "low"}, model="m2")
    detail = context.explain_entry(entry_id)
    assert detail["narrative"]["id"] == newer
    assert [v["id"] for v in detail["narrative_history"]] == [seen, newer]
    assert detail["narrative_history"][0]["summary"] == "s"
    assert detail["narrative_history"][0]["evidence_to_request"] == ["e"]  # a list, as on narrative
    assert detail["decisions"][0]["narrative_id"] == seen
    # The row shows the note the decision was made against, as the workpaper
    # does; the rewrite is reachable through explain_entry and flagged here.
    top = context.top_exceptions(limit=1)["entries"][0]
    assert top["narrative_summary"] == "s"
    assert top["narrative_id"] == seen
    assert top["narrative_model"] == "m"  # what wrote the note shown, not the rewrite
    assert top["narrative_generated_at"] == detail["narrative_history"][0]["generated_at"]
    assert top["narrative_superseded"] is True
    assert top["narrative_seen_by_reviewer"] == "yes"

    # Decided with no note, narrated afterwards: the later note is shown but
    # not passed off as what the reviewer decided on - the same answer the
    # workpaper gives, because both read ReviewStore.review_state.
    second = context.top_exceptions(limit=2)["entries"][1]["entry_id"]
    with sqlite3.connect(str(db)) as raw:
        raw.execute("INSERT INTO decisions (entry_id, decision, reviewer, note, decided_at, "
                    "ledger_id) VALUES (?, 'accept', 'ben', 'checked', "
                    "'2026-01-01T00:00:00+00:00', ?)", (second, context.ledger_id))
    after = store.save_narrative(second, {"summary": "later", "why_flagged": "w",
                                          "evidence_to_request": ["e"],
                                          "suggested_control": "c", "confidence": "low"}, model="m")
    rows = context.top_exceptions(limit=2)["entries"]
    json.dumps(rows)
    row = next(r for r in rows if r["entry_id"] == second)
    assert row["decision"] == "accept"
    assert row["narrative_id"] == after
    assert row["narrative_superseded"] is False
    assert row["narrative_seen_by_reviewer"] == "no"
    untouched = context.search_entries(limit=200)["entries"]
    blank = next(r for r in untouched if r["entry_id"] not in (entry_id, second))
    assert blank["decision"] is None and blank["narrative_id"] is None
    assert blank["narrative_model"] is None and blank["narrative_generated_at"] is None
    assert blank["narrative_superseded"] is False and blank["narrative_seen_by_reviewer"] == ""


def test_the_review_database_is_opened_read_only(small_ledger, tmp_path):
    ledger, _ = small_ledger
    db = tmp_path / "review.sqlite"
    ReviewStore(db, ledger_identity(ledger)).record(Decision("JE-2024-000001", "dismiss", "ana"))
    context = LedgerContext(ledger, review_db=db).load()

    store = context._store()
    assert store.is_read_only
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        store.record(Decision("JE-2024-000002", "accept", "ana"))
    assert ReviewStore(db, ledger_identity(ledger)).decided_ids() == {"JE-2024-000001"}

    # An empty file is reported, not given a schema.
    empty = tmp_path / "empty.sqlite"
    empty.touch()
    with pytest.raises(RuntimeError, match="ledgerlens narrate"):
        LedgerContext(ledger, review_db=empty).load().review_status()
    assert empty.stat().st_size == 0


def test_search_entries_filters(context):
    code = context.lines["account_code"].iloc[0]
    touched = set(context.lines.loc[context.lines["account_code"] == code, "entry_id"])
    result = context.search_entries(account_code=code, limit=5)
    assert result["matching"] == len(touched)
    assert all(e["entry_id"] in touched for e in result["entries"])

    user = context.combined["created_by"].iloc[0]
    result = context.search_entries(created_by=user, min_amount=1000, limit=3)
    assert all(e["created_by"] == user and e["entry_amount"] >= 1000 for e in result["entries"])
    assert result["count"] <= 3


def test_benford_for_the_population_and_per_segment(context):
    population = context.benford()
    json.dumps(population)
    assert population["scope"] == "population"
    assert {"mad", "conformity", "chi_square", "observed_prop"} <= set(population)

    segments = context.benford(by="account_code", min_n=50)
    json.dumps(segments)
    assert all(s["n"] >= 50 for s in segments["segments"])
    with pytest.raises(KeyError):
        context.benford(by="not_a_column")
    # Enough amounts: the band is given, and nothing says otherwise.
    assert population["n"] >= 300 and population["sufficient_sample"]
    assert "small_sample" not in population and population["conformity"] != "insufficient data"


@pytest.mark.filterwarnings("ignore::ledgerlens.generate.ArchetypeSkipped")  # ten days lack some
def test_benford_gives_no_band_below_300_amounts_and_says_why():
    """A client was shown the band for any n: the 297 amounts of a sandbox pull read
    "nonconformity", with only ``sufficient_sample: false`` beside it to say otherwise."""
    lines, _ = generate_ledger(start=date(2024, 1, 1), end=date(2024, 1, 10))
    context = LedgerContext(prepare(lines)).load()
    population = context.benford()
    json.dumps(population)
    assert population["n"] == 180 and population["conformity"] == "insufficient data"
    assert list(population)[0] == "small_sample"  # ahead of the figures it qualifies
    assert population["small_sample"] == SMALL_SAMPLE_NOTE
    segments = context.benford(by="source", min_n=50)
    json.dumps(segments)
    assert list(segments)[0] == "small_sample" and segments["small_sample"] == SMALL_SAMPLE_NOTE
    assert segments["segments"]
    assert {s["conformity"] for s in segments["segments"]} == {"insufficient data"}
    assert "small_sample" not in context.benford(by="source")  # no segment kept, nothing short


def test_benford_names_a_short_segment_among_sufficient_ones_and_only_then(ledger):
    """On the default ledger at min_n 50, account 6200 (299 amounts) is the one short segment:
    the note comes first and that row alone has no band. With every kept segment at 300
    amounts or more there is no note, and the results keep the keys and order they had."""
    context = LedgerContext(ledger).load()
    mixed = context.benford(by="account_code", min_n=50)
    assert list(mixed) == ["small_sample", "scope", "min_n", "segments", "caveat"]
    short = [(s["label"], s["n"], s["conformity"]) for s in mixed["segments"] if not s["sufficient_sample"]]
    assert short == [("6200", 299, "insufficient data")]
    assert all(s["conformity"] != "insufficient data" for s in mixed["segments"] if s["sufficient_sample"])
    for by in ("account_code", "created_by", "source"):
        assert list(context.benford(by=by)) == ["scope", "min_n", "segments", "caveat"], by
    population = context.benford()
    assert list(population) == list(benford_test(ledger["abs_amount"])) + ["scope", "caveat"]


def test_from_env_reads_the_paths(monkeypatch):
    monkeypatch.setenv(ENV_LEDGER, "x.csv")
    monkeypatch.setenv(ENV_REVIEW_DB, "y.sqlite")
    context = LedgerContext.from_env()
    assert context._ledger == "x.csv"
    assert context.review_db == Path("y.sqlite")
    assert context.loaded is False


#: Each question, asked so that its answer shows which frame it read: (ask, the attribute to
#: replace, a replacement, what the answer must then say).
def _questions(context):
    entry_id = context.top_exceptions(limit=1)["entries"][0]["entry_id"]
    no_flags = context.flags.iloc[0:0]
    unflagged = context.combined.assign(risk_score=0.0)
    one_line = context.lines.head(1)
    return {
        "summary": (lambda c: c.summary(), "flags", no_flags, lambda a: a["flags_raised"] == 0),
        "top_exceptions": (lambda c: c.top_exceptions(limit=3), "combined", unflagged,
                           lambda a: a["matching"] == 0 and a["entries"] == []),
        "explain_entry": (lambda c: c.explain_entry(entry_id), "flags", no_flags, lambda a: a["flags"] == []),
        "search_entries": (lambda c: c.search_entries(limit=3), "combined", context.combined.head(2),
                           lambda a: a["matching"] == 2),
        "benford": (lambda c: c.benford(), "lines", one_line, lambda a: a["n"] <= 1),
        "review_status": (lambda c: c.review_status(), "combined", unflagged, lambda a: a["flagged"] == 0),
    }


QUESTIONS = ("summary", "top_exceptions", "explain_entry", "search_entries", "benford", "review_status")


def test_state_is_the_attributes_as_they_stand_and_loads_on_first_use(small_ledger):
    """``state`` is where every question starts: the six attributes as they are at that
    moment, none of them missing. A context never loaded is loaded by it, and nothing is
    kept between calls: an attribute replaced after the load is in the next state."""
    ledger, _ = small_ledger
    context = LedgerContext(ledger)
    assert context.loaded is False and context.lines is None
    state = context.state()
    assert context.loaded is True
    assert (state.lines is context.lines and state.flags is context.flags
            and state.combined is context.combined and state.controls is context.controls
            and state.model_report is context.model_report and state.ledger_id == context.ledger_id)
    fewer = context.flags.iloc[0:0]
    context.flags = fewer
    assert context.state().flags is fewer and state.flags is not fewer


@pytest.mark.parametrize("question", QUESTIONS)
def test_every_question_answers_from_a_frame_replaced_after_the_load(small_ledger, question):
    """The tests of the summary and the workpaper replace a loaded context's flags and
    entries and ask again; a question that answered from what it held at the load would
    describe a ledger the caller no longer has."""
    ledger, _ = small_ledger
    context = LedgerContext(ledger).load()
    ask, attribute, replacement, shows = _questions(context)[question]
    assert not shows(ask(context)), question  # the answer differs before the replacement
    setattr(context, attribute, replacement)
    assert shows(ask(context)), question


@pytest.mark.parametrize("question", QUESTIONS)
def test_no_question_is_answered_from_a_state_with_a_piece_missing(small_ledger, question):
    """load() sets all six or raises, so a piece missing afterwards is a fault of whoever
    took it away. Every question says so, whichever pieces it reads, with an error that is
    no RuntimeError, ValueError or OSError: those are what the command line and the MCP
    server word as a ledger or a review database that cannot be used."""
    ledger, _ = small_ledger
    whole = LedgerContext(ledger).load()
    ask = _questions(whole)[question][0]
    for gone in ("lines", "flags", "controls", "model_report", "ledger_id"):
        broken = LedgerContext(ledger).load()
        setattr(broken, gone, None)
        with pytest.raises(LedgerNotLoaded, match="one of them is missing") as caught:
            ask(broken)
        assert not isinstance(caught.value, (RuntimeError, ValueError, OSError)), (question, gone)
    reloaded = LedgerContext(ledger).load()
    reloaded.combined = None  # a context with no entries is one not loaded yet: load() runs again
    assert ask(reloaded) is not None and reloaded.combined is not None


def test_load_sets_the_entries_last_so_a_question_never_meets_half_a_load(small_ledger, monkeypatch):
    """``loaded`` reads ``combined``, and the MCP SDK runs tools in worker threads: a question
    that arrives while another thread is still loading must find either nothing loaded or
    everything. So ``combined`` is assigned last, after the model's report."""
    from ledgerlens import ledger_context

    ledger, _ = small_ledger
    seen = {}
    real = ledger_context.combine

    def spy(*args, **kwargs):
        seen["before"] = (context.lines, context.flags, context.model_report, context.combined)
        return real(*args, **kwargs)

    monkeypatch.setattr(ledger_context, "combine", spy)
    context = LedgerContext(ledger)

    class Watched(type(context)):
        def __setattr__(self, name, value):
            if name == "combined" and value is not None:  # the first time: that is when `loaded` flips
                seen.setdefault("at_combined", (
                    self.lines is not None, self.flags is not None, self.model_report is not None,
                    self.controls is not None, self.ledger_id is not None))
            super().__setattr__(name, value)

    context.__class__ = Watched
    context.load()
    assert seen["before"] == (None, None, None, None)  # nothing is set until all of it is computed
    assert seen["at_combined"] == (True, True, True, True, True)


def test_records_are_plain_json(context):
    rows = records(context.combined.head(2), ("entry_id", "posting_date", "entry_amount"))
    assert isinstance(rows[0]["posting_date"], str)
    assert isinstance(rows[0]["entry_amount"], float)


def test_the_context_binds_the_store_to_the_ledger_it_serves(ledger, small_ledger, tmp_path):
    db = tmp_path / "review.sqlite"
    small, _ = small_ledger
    big = LedgerContext(ledger, review_db=db).load()
    little = LedgerContext(small, review_db=db).load()
    assert big.ledger_id == ledger_identity(ledger) and little.ledger_id == ledger_identity(small)
    assert big.ledger_id != little.ledger_id
    shared = "JE-2024-000001"  # both generators start numbering here
    ReviewStore(db, big.ledger_id).record(Decision(shared, "dismiss", "ana"))
    assert big.review_status()["decided"] == 1
    status = little.review_status()
    assert status["decided"] == 0 and status["ledger_id"] == little.ledger_id
    assert status["other_ledgers"] == {big.ledger_id: {"narratives": 0, "decisions": 1}}
    assert LedgerContext(small, review_db=db, ledger_id="qbo:1").load().ledger_id == "qbo:1"


def test_a_qbo_sidecar_beside_the_csv_names_the_ledger_the_server_reads(small_ledger, tmp_path):
    small, _ = small_ledger
    csv = tmp_path / "qbo-ledger.csv"
    small[list(REQUIRED_COLUMNS)].to_csv(csv, index=False)
    (tmp_path / "qbo-ledger.identity.json").write_text('{"ledger_id": "qbo:4620816365"}')
    db = tmp_path / "review.sqlite"
    ReviewStore(db, "qbo:4620816365").record(Decision("JE-2024-000001", "dismiss", "ana"))
    context = LedgerContext(str(csv), review_db=db).load()
    assert context.ledger_id == "qbo:4620816365"
    assert context.review_status()["decided"] == 1


def test_summary_lists_every_test_and_every_tier_relation_zeros_included(small_ledger):
    """Two runs can only be compared if "did not fire" is told apart from "was not run"."""
    from ledgerlens import jets
    from ledgerlens.ledger_context import AGREEMENTS

    ledger, _ = small_ledger
    context = LedgerContext(ledger).load()
    context.flags = context.flags[context.flags["test_id"] == "JET-01"]
    context.combined = context.combined.assign(agreement="neither")
    summary = context.summary()
    assert list(summary["flags_by_test"]) == list(jets.REGISTRY)  # all twelve, registry order
    assert summary["flags_by_test"]["JET-01"] == len(context.flags) > 0
    assert sum(summary["flags_by_test"].values()) == summary["flags_raised"]
    assert list(summary["tier_agreement"]) == list(AGREEMENTS)
    assert summary["tier_agreement"] == {"both": 0, "rules only": 0, "model only": 0,
                                         "neither": summary["entries"]}
    json.dumps(summary)


def test_the_breakdowns_add_up_even_for_a_key_neither_list_names(small_ledger):
    """The fixed lists give the order; nothing counted in a total is left out of its breakdown."""
    import pandas as pd

    from ledgerlens import jets
    from ledgerlens.ledger_context import AGREEMENTS

    ledger, _ = small_ledger
    context = LedgerContext(ledger).load()
    extra = context.flags.head(2).assign(test_id="JET-99")
    context.flags = pd.concat([context.flags, extra], ignore_index=True)
    context.combined = context.combined.assign(
        agreement=context.combined["agreement"].replace({"neither": "neither tier"}))
    summary = context.summary()
    assert list(summary["flags_by_test"]) == [*jets.REGISTRY, "JET-99"]
    assert summary["flags_by_test"]["JET-99"] == 2
    assert sum(summary["flags_by_test"].values()) == summary["flags_raised"]
    assert list(summary["tier_agreement"]) == [*AGREEMENTS, "neither tier"]
    assert summary["tier_agreement"]["neither"] == 0
    assert sum(summary["tier_agreement"].values()) == summary["entries"]


def test_a_ledger_read_by_path_is_tested_against_the_controls_beside_it(small_ledger, tmp_path):
    """The MCP server reads its ledger by path: the controls file beside it applies there too,
    and one that cannot be used is an error, never the synthetic company's in its place."""
    from ledgerlens import jets
    from ledgerlens.controls import DEFAULT_CONTROLS, Controls, ControlsError, controls_path

    small, _ = small_ledger
    csv = tmp_path / "books.csv"
    small[list(REQUIRED_COLUMNS)].to_csv(csv, index=False)
    assert LedgerContext(csv).load().controls is DEFAULT_CONTROLS
    flagged = set(jets.run_all(small, only=["JET-12"])["entry_id"])
    users = sorted(set(small.loc[small["entry_id"].isin(flagged), "created_by"]))
    assert users
    controls_path(csv).write_text(json.dumps(
        {"version": 1, "manual_entry_approvers": ["controller", "mchen", *users], "approval_limit": 10000}))
    context = LedgerContext(csv).load()
    assert context.controls == Controls(("controller", "mchen", *users), 10_000)
    assert context.summary()["flags_by_test"]["JET-12"] == 0
    named = LedgerContext(small, controls=Controls(("controller", "mchen", *users), 10_000)).load()
    assert named.summary()["flags_by_test"]["JET-12"] == 0  # a frame takes them from its caller
    assert LedgerContext(small).load().summary()["flags_by_test"]["JET-12"] == len(flagged)
    controls_path(csv).write_text("{}")
    with pytest.raises(ControlsError, match="missing key"):
        LedgerContext(csv).load()


def test_the_summary_says_which_controls_the_tests_ran_against(context):
    assert context.summary()["controls"] == {"source": None, "default": True,
                                             "manual_entry_approvers": ["controller", "mchen"],
                                             "approval_limit": 10_000.0}


def test_a_load_that_failed_leaves_no_identity_or_controls_behind(small_ledger, tmp_path):
    """The MCP server keeps one context: a first call refused over a bad controls file had set
    the ledger's identity already, so a ledger replaced before the next call was served, and
    its review rows read, under the old one."""
    from ledgerlens.controls import controls_path
    from ledgerlens.ingest import load_csv

    small, _ = small_ledger
    csv = tmp_path / "books.csv"
    small[list(REQUIRED_COLUMNS)].to_csv(csv, index=False)
    controls_path(csv).write_text("{}")
    context = LedgerContext(csv)
    with pytest.raises(ValueError):
        context.load()
    assert context.ledger_id is None and context.controls is None
    small[list(REQUIRED_COLUMNS)].iloc[:-2].to_csv(csv, index=False)  # another ledger now
    controls_path(csv).unlink()
    context.load()
    assert context.ledger_id == ledger_identity(load_csv(csv), csv)



def test_a_model_that_cannot_be_fitted_leaves_no_identity_or_controls_behind(small_ledger, tmp_path):
    small, _ = small_ledger
    csv = tmp_path / "one.csv"
    small[small["entry_id"] == small["entry_id"].iloc[0]][list(REQUIRED_COLUMNS)].to_csv(csv, index=False)
    context = LedgerContext(csv)
    with pytest.raises(ValueError, match="cannot be fitted"):
        context.load()
    assert context.ledger_id is None and context.controls is None
