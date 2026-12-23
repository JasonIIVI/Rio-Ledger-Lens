"""The verification skill's script deletes a folder and stops a process. These tests hold it to
the folder it made and the server it started.

They open no browser, start no dashboard and need neither Streamlit nor Playwright: the run
that does is `verify.py prove`, which is made by hand.
"""

import importlib.util
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1] / ".cursor" / "skills" / "verify-before-done"


@pytest.fixture
def verify(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("verify_skill", SKILL / "scripts" / "verify.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("LEDGERLENS_VERIFY_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("LEDGERLENS_VERIFY_EVIDENCE", str(tmp_path / "evidence"))
    return module


@pytest.fixture
def sleeper():
    """Start a process whose command line and working directory a test chooses; each is stopped
    at the end whatever the test did."""
    started = []

    def start(cwd, *argv):
        process = subprocess.Popen(
            [sys.executable, "-c", "import time; print('up', flush=True); time.sleep(60)", *argv],
            cwd=str(cwd), stdout=subprocess.PIPE, start_new_session=True)
        assert process.stdout.readline() == b"up\n"
        started.append(process)
        return process

    yield start
    for process in started:
        process.kill()
        process.wait()
        process.stdout.close()


def running(process):
    return process.poll() is None


# --- what cleanup may delete --------------------------------------------------


def test_cleanup_leaves_a_folder_the_script_did_not_make(verify, tmp_path):
    """The first version deleted whatever LEDGERLENS_VERIFY_HOME named when no run was recorded
    there, checking only that it was outside the checkout: a home folder would have gone."""
    home = tmp_path / "home"
    home.mkdir()
    (home / "taxes.txt").write_text("mine")
    with pytest.raises(verify.VerifyError, match="did not make"):
        verify.cmd_cleanup()
    assert (home / "taxes.txt").read_text() == "mine"


def test_cleanup_deletes_the_folder_the_script_made_and_nothing_beside_it(verify, tmp_path):
    (tmp_path / "beside.txt").write_text("mine")
    home = verify.home_dir()
    verify.claim_home(home, verify.repo_root())
    (home / "data").mkdir()
    (home / "data" / "ledger.csv").write_text("synthetic")
    verify.cmd_cleanup()
    assert not home.exists()
    assert (tmp_path / "beside.txt").read_text() == "mine"


def test_cleanup_with_no_folder_has_nothing_to_do(verify, capsys):
    verify.cmd_cleanup()
    assert capsys.readouterr().out == "nothing to stop\n"


def test_a_marker_does_not_make_a_protected_folder_deletable(verify, monkeypatch, tmp_path):
    """The home folder, a folder that holds it, the checkout, one inside it, one that holds it,
    the root, and a link: refused with the marker in place, so no single check is the only one."""
    user, repo = tmp_path / "users" / "someone", tmp_path / "work" / "repo"
    user.mkdir(parents=True)
    (repo / "data").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(user))
    for folder in (user, user.parent, repo, repo / "data", repo.parent):
        (folder / verify.MARKER).write_text(verify.MARKER_TEXT)
        with pytest.raises(verify.VerifyError, match="refusing"):
            verify.remove_home(folder, repo)
        assert folder.is_dir()
    assert "root" in verify.protected(Path("/"), repo)
    made = tmp_path / "made"
    verify.claim_home(made, repo)
    link = tmp_path / "link"
    link.symlink_to(made)
    with pytest.raises(verify.VerifyError, match="link"):
        verify.remove_home(link, repo)
    assert made.is_dir()


def test_a_file_named_like_the_marker_is_not_the_marker(verify, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (home / verify.MARKER).write_text("something else")
    with pytest.raises(verify.VerifyError, match="did not make"):
        verify.cmd_cleanup()
    assert home.is_dir()


# --- what launch may use ------------------------------------------------------


def test_launch_takes_a_new_or_an_empty_folder_and_no_other(verify, tmp_path):
    repo = verify.repo_root()
    empty = tmp_path / "empty"
    empty.mkdir()
    for folder in (tmp_path / "new" / "deeper", empty):
        verify.claim_home(folder, repo)
        assert (folder / verify.MARKER).read_text() == verify.MARKER_TEXT
        with pytest.raises(verify.VerifyError, match="Run cleanup"):
            verify.claim_home(folder, repo)
    used = tmp_path / "used"
    used.mkdir()
    (used / "notes.txt").write_text("mine")
    with pytest.raises(verify.VerifyError, match="did not make"):
        verify.claim_home(used, repo)
    assert [p.name for p in used.iterdir()] == ["notes.txt"]


def test_launch_refuses_an_evidence_folder_that_already_holds_proof(verify, tmp_path):
    """The verdict asks whether each proof file exists, so one left by an earlier run would
    stand in for one this run never wrote."""
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    (evidence / "tab-tiers.png").write_bytes(b"old")
    with pytest.raises(verify.VerifyError, match="earlier run"):
        verify.cmd_launch()
    assert not verify.home_dir().exists()


def test_a_launch_that_fails_leaves_no_folder_behind(verify, monkeypatch):
    def fail(evidence):
        assert verify.made_here(verify.home_dir())
        raise verify.VerifyError("generate failed")

    monkeypatch.setattr(verify, "start", fail)
    with pytest.raises(verify.VerifyError, match="generate failed"):
        verify.cmd_launch()
    assert not verify.home_dir().exists()


def test_launch_leaves_no_folder_when_the_proof_has_nowhere_to_go(verify, monkeypatch, tmp_path):
    (tmp_path / "file").write_text("in the way")
    monkeypatch.setenv("LEDGERLENS_VERIFY_EVIDENCE", str(tmp_path / "file" / "evidence"))
    with pytest.raises(verify.VerifyError, match="cannot be made"):
        verify.cmd_launch()
    assert not verify.home_dir().exists()


def test_the_package_under_test_is_named_by_the_file_the_server_imports(verify, monkeypatch, tmp_path):
    """An editable install points at one checkout. From a worktree of another branch, a run
    would have proved that checkout's code and said so nowhere."""
    monkeypatch.setenv("PYTHONPATH", str(verify.repo_root() / "src"))
    assert verify.inside(verify.package_file(tmp_path), verify.repo_root() / "src")
    other = tmp_path / "other" / "ledgerlens"
    other.mkdir(parents=True)
    (other / "__init__.py").write_text("")
    monkeypatch.setenv("PYTHONPATH", str(other.parent))
    assert verify.package_file(tmp_path).resolve() == (other / "__init__.py").resolve()


def test_generate_is_asked_for_the_ordinary_ledger_and_nothing_else(verify, monkeypatch, tmp_path):
    """Rules 10 and 11: no --held-out, no --realistic and no --seed."""
    asked = []

    def run(command, **_):
        asked.append(command)
        return subprocess.CompletedProcess(command, 0, "Wrote ledger.csv", "")

    monkeypatch.setattr(verify.subprocess, "run", run)
    (tmp_path / "evidence").mkdir()
    verify.run_logged_generate(tmp_path / "data", tmp_path / "evidence", tmp_path)
    assert asked == [[sys.executable, "-m", "ledgerlens.cli", "generate", "--out-dir", str(tmp_path / "data")]]


def test_a_refused_launch_does_not_clean_up_someone_elses_run(verify, monkeypatch):
    """prove always ended in cleanup, so started beside a running instance it was refused, and
    then stopped that instance and deleted its folder."""
    home = verify.home_dir()
    verify.claim_home(home, verify.repo_root())
    with pytest.raises(SystemExit):
        verify.cmd_prove()
    assert (home / verify.MARKER).is_file()


# --- which process cleanup may stop -------------------------------------------


def state_for(verify, process):
    home = verify.home_dir()
    (home / "state.json").write_text(json.dumps({
        "home": str(home), "repo": str(verify.repo_root()), "pid": process.pid, "evidence": ""}))


def test_cleanup_stops_the_server_it_started(verify, sleeper):
    home = verify.home_dir()
    verify.claim_home(home, verify.repo_root())
    server = sleeper(home, "streamlit", "run", "app.py")
    assert verify.process_cwd(server.pid).resolve() == home.resolve()
    assert verify.server_state(server.pid, home) == "ours"
    state_for(verify, server)
    began = time.monotonic()
    verify.cmd_cleanup()
    assert not verify.pid_alive(server.pid) and not home.exists()
    assert time.monotonic() - began < 5  # a stopped child is reaped, not waited out as if alive


def test_cleanup_leaves_another_dashboard_and_a_reused_pid_running(verify, sleeper, tmp_path):
    """The recorded pid may since have gone to some other process. It is not stopped, and the
    folder still goes: the server that used it has ended."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    for argv in (("streamlit", "run", "app.py"), ("some", "editor")):
        home = verify.home_dir()
        verify.claim_home(home, verify.repo_root())
        other = sleeper(elsewhere, *argv)
        assert verify.server_state(other.pid, home) == "gone"
        state_for(verify, other)
        verify.cmd_cleanup()
        assert running(other) and not home.exists()


def test_cleanup_touches_nothing_when_it_cannot_tell_whose_process_it_is(verify, sleeper, monkeypatch):
    home = verify.home_dir()
    verify.claim_home(home, verify.repo_root())
    server = sleeper(home, "streamlit", "run", "app.py")
    state_for(verify, server)
    monkeypatch.setattr(verify, "process_cwd", lambda pid: None)
    with pytest.raises(verify.VerifyError, match="cannot tell"):
        verify.cmd_cleanup()
    assert running(server) and home.is_dir()


def test_a_state_file_in_a_folder_the_script_did_not_make_is_not_followed(verify, sleeper):
    home = verify.home_dir()
    home.mkdir()
    server = sleeper(home, "streamlit", "run", "app.py")
    state_for(verify, server)
    with pytest.raises(verify.VerifyError, match="did not make"):
        verify.cmd_cleanup()
    assert running(server) and home.is_dir()


def test_a_state_file_naming_another_folder_is_not_followed(verify, tmp_path):
    home, other = verify.home_dir(), tmp_path / "other"
    for folder in (home, other):
        verify.claim_home(folder, verify.repo_root())
    (home / "state.json").write_text(json.dumps({"home": str(other), "pid": 0, "evidence": ""}))
    with pytest.raises(verify.VerifyError, match="names another folder"):
        verify.cmd_cleanup()
    assert home.is_dir() and other.is_dir()


# --- which address the server answers on --------------------------------------


def test_a_loopback_listener_is_seen_as_one_on_this_system(verify):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        assert verify.listeners(port) == set()  # bound and not yet listening
        listener.listen()
        assert verify.listeners(port) == {"127.0.0.1"}
        assert verify.bound_to_loopback(port)
    assert not verify.bound_to_loopback(port)


def test_a_listener_on_every_address_is_not_loopback(verify, monkeypatch):
    """Read from each tool's own text, so nothing here listens on the network."""
    assert verify.lsof_listeners("p91\nf5\nn*:8600\nn127.0.0.1:8600\n", 8600) == {"*", "127.0.0.1"}
    assert verify.lsof_listeners("p91\nf5\nn[::1]:8600\nn127.0.0.1:86001\n", 8600) == {"[::1]"}
    header = "  sl  local_address rem_address   st\n"
    table = (header + "   0: 0100007F:2198 00000000:0000 0A\n   1: 00000000:2198 00000000:0000 0A\n"
             "   2: 0100007F:2198 0100007F:C001 01\n   3: 0100007F:2199 00000000:0000 0A\n")
    assert verify.proc_listeners(table, 0x2198) == {"127.0.0.1", "00000000"}
    monkeypatch.setattr(verify, "listeners", lambda port: {"*", "127.0.0.1"})
    assert not verify.bound_to_loopback(8600)


# --- where the proof goes -----------------------------------------------------


def test_the_proof_goes_where_this_system_can_keep_it(verify, monkeypatch, tmp_path):
    monkeypatch.delenv("LEDGERLENS_VERIFY_EVIDENCE")
    monkeypatch.setattr(verify, "CURSOR_ARTIFACTS", tmp_path / "absent")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    assert verify.evidence_dir().parent == tmp_path / "cache" / "ledgerlens-verify"
    (tmp_path / "artifacts").mkdir()
    monkeypatch.setattr(verify, "CURSOR_ARTIFACTS", tmp_path / "artifacts")
    assert verify.evidence_dir().parent == tmp_path / "artifacts" / "verify-before-done"


def test_the_skill_names_the_extra_that_installs_its_browser_driver():
    pyproject = (SKILL.parents[2] / "pyproject.toml").read_text(encoding="utf-8")
    assert '\nverify = ["playwright>=' in pyproject
    for page in ("SKILL.md", "features/README.md"):
        assert 'pip install -e ".[dev,app,verify]"' in (SKILL / page).read_text(encoding="utf-8")
    assert os.access(SKILL / "scripts" / "verify.py", os.R_OK)
