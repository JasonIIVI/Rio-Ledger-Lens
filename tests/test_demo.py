"""The live demo (demo/app.py): what a stranger with the link can reach, and what they cannot."""

import json
import os
import re
import sqlite3
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

import pytest

from ledgerlens import narrate
from ledgerlens.narrate import DEFAULT_MODEL

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo" / "app.py"


@pytest.fixture(scope="module", autouse=True)
def _its_files_go_with_the_tests(tmp_path_factory):
    """The demo keeps its folder for as long as its server runs, which here is these tests."""
    before, tempfile.tempdir = tempfile.tempdir, str(tmp_path_factory.mktemp("demo"))
    yield
    tempfile.tempdir = before


@pytest.fixture(autouse=True)
def _a_server_with_a_key(monkeypatch, tmp_path):
    """The worst case: a key in the environment and one in a .env where the server starts."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("ANTHROPIC_WORKSPACE_ID=from-dotenv\n")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-key")
    monkeypatch.delenv("ANTHROPIC_WORKSPACE_ID", raising=False)
    monkeypatch.setattr(narrate, "Narrator", lambda *a, **k: pytest.fail("the demo asked Claude for a note"))


def visit(reviewer="ana"):
    at = AppTest.from_file(str(DEMO), default_timeout=300)
    at.session_state["reviewer"] = reviewer
    at.run()
    assert not at.exception, at.exception
    return at


def decide(at, choice, note):
    at.radio[0].set_value(choice)
    at.text_area[0].set_value(note)
    next(b for b in at.button if b.label == "Record decision").click()
    at.run()
    assert not at.exception, at.exception


def decided(at):
    return next(m.value for m in at.metric if m.label == "Decided")


def test_the_demo_says_what_it_is_and_offers_no_path_and_no_note_to_buy():
    at = visit()
    assert not [i for i in at.info if "Starting" in i.value]  # said until the page is ready, and gone
    assert "Synthetic data" in at.info[0].value and "type nothing private" in at.info[0].value
    assert [box.label for box in at.sidebar.text_input] == ["Reviewer", "Materiality (optional)"]
    assert [b.label for b in at.button] == ["Record decision"]
    assert "ANTHROPIC_API_KEY" not in " ".join(c.value for c in at.caption)
    assert "ANTHROPIC_WORKSPACE_ID" not in os.environ  # its .env was not read


def test_a_path_put_in_the_session_opens_nothing(tmp_path):
    """The path boxes' keys mean nothing here, so a client that sends them reaches no file."""
    at = AppTest.from_file(str(DEMO), default_timeout=300)
    for key in ("ledger_path", "labels_path", "db_path"):
        at.session_state[key] = str(tmp_path / "elsewhere")
    at.run()
    assert not at.exception and next(m.value for m in at.metric if m.label == "Entries") == "5,085"
    assert not (tmp_path / "elsewhere").exists()


def test_two_visitors_never_see_each_others_decisions():
    first, second = visit("ana"), visit("ben")
    decide(first, "escalate", "ask for the invoice")
    assert decided(first) == "1"
    second.run()
    assert decided(second) == "0" and decided(visit("ana")) == "0"
    decide(second, "dismiss", "seen it")
    first.run()
    assert decided(first) == "1"
    for at, other in ((first, "seen it"), (second, "ask for the invoice")):
        shown = " ".join(frame.value.to_string() for frame in at.dataframe)
        assert other not in shown
    assert first.session_state["demo_db"] != second.session_state["demo_db"]


def test_a_click_leaves_the_import_path_as_it_was():
    """One server runs the script for every click of every visitor, for weeks."""
    at = visit()
    before = list(sys.path)
    at.run()
    assert sys.path == before and str(ROOT / "src") in before


def test_the_notes_are_the_default_models_with_the_day_they_were_written():
    at = visit()
    with closing(sqlite3.connect(at.session_state["demo_db"])) as conn:
        stored = conn.execute("SELECT entry_id, summary, model, generated_at FROM narratives").fetchall()
    rows = [json.loads(line) for path in (ROOT / "evals/narratives/runs").glob("*/results.jsonl")
            for line in path.read_text(encoding="utf-8").splitlines()]
    cases = json.loads((ROOT / "evals/narratives/cases.json").read_text(encoding="utf-8"))["cases"]
    altered = {case["entry_id"] for case in cases if case.get("overrides")}
    assert {r["model"] for r in rows} > {DEFAULT_MODEL}  # a run on another model is committed too
    assert altered and sorted(stored) == sorted(
        (r["entry_id"], r["narrative"]["summary"], r["model"], r["graded_at"])
        for r in rows if r["entry_id"] not in altered and r["model"] == DEFAULT_MODEL)
    # the first thing a visitor sees is an entry with its note
    assert any(re.search(r"Written by claude.* at 2026-09-2\d", c.value) for c in at.caption)


def test_a_visit_from_the_day_before_is_cleared_and_todays_is_not():
    today = visit()
    folder = Path(today.session_state["demo_db"]).parent
    old = folder / "old.sqlite"
    old.write_bytes(b"")
    os.utime(old, (time.time() - 90_000, time.time() - 90_000))
    visit()
    assert not old.exists() and Path(today.session_state["demo_db"]).exists()


def test_a_file_that_goes_while_the_old_ones_are_cleared_stops_no_visit(monkeypatch):
    """Another visit's journal, or an old file that another new visit cleared first."""
    folder = Path(visit().session_state["demo_db"]).parent
    listed = Path.iterdir
    monkeypatch.setattr(Path, "iterdir", lambda self: iter([*listed(self), *([folder / "gone.sqlite-journal"] if self == folder else [])]))
    visit()


def test_the_host_installs_what_the_package_and_the_dashboard_need():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    needed = re.findall(r'(?m)^  "([^"]+)",$', re.search(r"(?ms)^dependencies = \[\n(.*?)^\]", pyproject).group(1))
    needed += re.findall(r'"([^"]+)"', re.search(r"(?m)^app = \[(.*)\]", pyproject).group(1))
    asked = (ROOT / "demo" / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert [line for line in asked if not line.startswith("#")] == needed
