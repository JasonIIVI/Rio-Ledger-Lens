#!/usr/bin/env python3
"""Drive LedgerLens the way a reviewer would, and keep the proof.

The dashboard's default paths are relative (``data/ledger.csv``). This script
starts Streamlit with its working directory set to a disposable home, so those
defaults are a synthetic ledger generated here and never a file in the git
checkout. Cleanup deletes that home. Proof is written under the evidence
directory, which is outside the home and outside the checkout, so cleanup
cannot eat it.

Rules 10 and 11: this script never passes ``--held-out``, ``--realistic`` or
``--seed``. The ordinary generator default is the only ledger it builds.
Narration and QuickBooks are not driven: both need a credential, and this
script does not read or invent one.

Run with the repo's virtualenv so ``ledgerlens`` and Streamlit import:

    .venv/bin/python .cursor/skills/verify-before-done/scripts/verify.py prove
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REVIEWER = "verify.reviewer"
NOTE = "Synthetic ledger only. Escalate for the verification run."
ENTRY_ID = re.compile(r"JE-\d{4}-\d{6}")
# What a passing prove leaves behind. checklist.txt is added after this list is checked.
PROOF = (
    "generate.log",
    "streamlit.log",
    "doctor.txt",
    "test.log",
    "review-opened.png",
    "review-decision-filled.png",
    "review-decision-recorded.png",
    "review-after.aria.txt",
    "flag-reasons.txt",
    "entry-lines.txt",
    "decision-row.txt",
    "tab-tiers.png",
    "tab-benford.png",
    "tab-quality.png",
)
TABS = {
    "tiers": ("Tier comparison", "The rule tier and the model tier", "tab-tiers.png"),
    "benford": ("Benford", "Conformity", "tab-benford.png"),
    "quality": ("Detection quality", "Recall by archetype", "tab-quality.png"),
}


class VerifyError(Exception):
    """A check the skill promised did not hold. The message is the whole reason."""


def repo_root() -> Path:
    # scripts/ -> verify-before-done/ -> skills/ -> .cursor/ -> repo
    return Path(__file__).resolve().parents[4]


def home_dir() -> Path:
    raw = os.environ.get("LEDGERLENS_VERIFY_HOME", "/tmp/ledgerlens-verify")
    return Path(raw).expanduser()


def evidence_dir() -> Path:
    raw = os.environ.get("LEDGERLENS_VERIFY_EVIDENCE")
    if raw:
        return Path(raw).expanduser()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return Path("/opt/cursor/artifacts/verify-before-done") / stamp


def state_path() -> Path:
    return home_dir() / "state.json"


def load_state() -> dict:
    path = state_path()
    if not path.is_file():
        raise VerifyError(f"no verification instance at {path}. Run launch first.")
    return json.loads(path.read_text(encoding="utf-8"))


def save_state(state: dict) -> None:
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def refuse_checkout_paths(home: Path, evidence: Path, repo: Path) -> None:
    # A run that writes the ledger, the review database or the screenshots into
    # the checkout would put synthetic books where a commit could pick them up.
    if inside(home, repo) or inside(repo, home):
        raise VerifyError(
            f"verification home {home} must sit outside the checkout {repo}"
        )
    if inside(evidence, repo):
        raise VerifyError(
            f"evidence directory {evidence} must sit outside the checkout {repo}"
        )
    if inside(evidence, home) or evidence.resolve() == home.resolve():
        raise VerifyError(
            f"evidence directory {evidence} is inside the home cleanup deletes"
        )


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def cmdline(pid: int) -> str:
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return ""
    return raw.replace(b"\x00", b" ").decode(errors="replace")


def our_server(pid: int, home: Path | None = None) -> bool:
    """The process is the Streamlit this home started, not any other dashboard.

    The command line names ``streamlit`` and ``app.py`` but not the home. The
    home is the process working directory, which is what makes the dashboard's
    relative ``data/`` paths point at the disposable ledger.
    """
    text = cmdline(pid)
    if "streamlit" not in text or "app.py" not in text:
        return False
    expected = (home or home_dir()).resolve()
    try:
        cwd = Path(os.readlink(f"/proc/{pid}/cwd")).resolve()
    except OSError:
        return False
    return cwd == expected


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def bound_to_loopback(port: int) -> bool:
    needle = f"0100007F:{port:04X}"
    try:
        lines = Path("/proc/net/tcp").read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    for line in lines:
        parts = line.split()
        if len(parts) > 1 and parts[1].upper() == needle:
            return True
    return False


def run_cli(args: list[str], log_name: str, cwd: Path) -> str:
    evidence = Path(load_state()["evidence"]) if state_path().is_file() else evidence_dir()
    evidence.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [sys.executable, "-m", "ledgerlens.cli", *args],
        cwd=str(cwd),
        check=False,
        capture_output=True,
        text=True,
    )
    text = (
        f"$ {sys.executable} -m ledgerlens.cli {' '.join(args)}\n"
        f"cwd: {cwd}\n"
        f"exit: {proc.returncode}\n"
        f"--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}"
    )
    (evidence / log_name).write_text(text, encoding="utf-8")
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout)[-2000:]
        raise VerifyError(f"ledgerlens {' '.join(args)} exited {proc.returncode}\n{tail}")
    return text


def wait_health(url: str, proc: subprocess.Popen, log_path: Path) -> None:
    health = url.rstrip("/") + "/_stcore/health"
    deadline = time.time() + 60
    last = ""
    while time.time() < deadline:
        if proc.poll() is not None:
            tail = log_path.read_text(encoding="utf-8")[-4000:] if log_path.is_file() else ""
            raise VerifyError(f"streamlit exited {proc.returncode} before it was healthy\n{tail}")
        try:
            with urllib.request.urlopen(health, timeout=2) as resp:
                body = resp.read().decode("utf-8", "replace")
                if resp.status == 200 and "ok" in body.lower():
                    return
                last = body
        except (OSError, urllib.error.URLError) as exc:
            last = str(exc)
        time.sleep(0.4)
    raise VerifyError(f"streamlit health check did not pass at {health}: {last}")


def launch_browser(playwright):
    # Chrome is already on this kind of machine. Playwright's own Chromium is
    # the fallback when it is not, after `python -m playwright install chromium`.
    errors = []
    attempts = (
        {"channel": "chrome", "headless": True, "args": ["--no-sandbox", "--disable-dev-shm-usage"]},
        {"headless": True, "args": ["--no-sandbox", "--disable-dev-shm-usage"]},
    )
    for kwargs in attempts:
        try:
            return playwright.chromium.launch(**kwargs)
        except Exception as exc:  # Playwright's launch errors are not one class
            name = kwargs.get("channel", "bundled-chromium")
            errors.append(f"{name}: {exc}")
    raise VerifyError(
        "could not open a browser.\n"
        + "\n".join(errors)
        + "\nInstall one with: python -m playwright install chromium"
    )


def page_text(page) -> str:
    try:
        return page.inner_text("body")
    except Exception as exc:
        return f"(could not read the page: {exc})"


def dump_failure(page, evidence: Path) -> None:
    evidence.mkdir(parents=True, exist_ok=True)
    try:
        page.screenshot(path=str(evidence / "failure.png"), full_page=True)
    except Exception:
        pass
    (evidence / "failure.txt").write_text(page_text(page)[:20000], encoding="utf-8")


def open_page(url: str):
    from playwright.sync_api import sync_playwright

    playwright = sync_playwright().start()
    browser = launch_browser(playwright)
    page = browser.new_page(viewport={"width": 1440, "height": 1000})
    page.set_default_timeout(180_000)
    page.goto(url, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_selector('[data-testid="stApp"]', timeout=60_000)
    return playwright, browser, page


def close_browser(playwright, browser) -> None:
    browser.close()
    playwright.stop()


def wait_queue(page, evidence: Path) -> None:
    # Ready means the reviewer can read a flag and the decision controls are
    # in the DOM. Streamlit draws the page in pieces: the flag heading arrives
    # before the narrative button, and a check in that gap misses the button.
    # The first run fits the model, so this wait is the long one.
    try:
        page.get_by_text("Why it was flagged").wait_for(timeout=300_000)
        narrative_button(page).wait_for(timeout=60_000)
    except Exception:
        dump_failure(page, evidence)
        text = page_text(page)[:2000]
        raise VerifyError(
            "the dashboard did not reach the exception queue. "
            f"A screenshot is at {evidence / 'failure.png'}.\n{text}"
        ) from None
    blocked = (
        "No ledger found",
        "This ledger cannot be loaded",
        "The controls file beside this ledger cannot be used",
        "Traceback",
    )
    text = page_text(page)
    for marker in blocked:
        if marker in text:
            dump_failure(page, evidence)
            raise VerifyError(f"the dashboard stopped: {marker}")


def narrative_button(page):
    # "Write narrative" before a note exists, "Rewrite narrative" after one does.
    return page.get_by_role("button", name=re.compile(r"(Write|Rewrite) narrative"))


def require_key_not_used(page) -> str:
    # The button is the only way this page calls the API. Leaving it unclicked
    # is the whole of the guarantee: a key in the environment must not be spent.
    button = narrative_button(page)
    try:
        button.wait_for(timeout=60_000)
    except Exception:
        raise VerifyError("the narrative button is not on the page") from None
    enabled = button.is_enabled()
    caption = "Set ANTHROPIC_API_KEY" in page_text(page)
    if enabled and caption:
        raise VerifyError(
            "the narrative button is enabled and the missing-key caption is showing"
        )
    if not enabled and not caption:
        raise VerifyError(
            "the narrative button is disabled but the page does not say the key is unset"
        )
    return "enabled, not clicked" if enabled else "disabled, key unset, not clicked"


def section_between(text: str, start: str, end: str) -> str:
    begin = text.find(start)
    if begin < 0:
        raise VerifyError(f"the page does not contain {start!r}")
    stop = text.find(end, begin + len(start))
    if stop < 0:
        raise VerifyError(f"the page has {start!r} but not {end!r} after it")
    return text[begin:stop]


def entry_lines(ledger: Path, entry_id: str) -> list[dict[str, str]]:
    with ledger.open(newline="", encoding="utf-8") as handle:
        rows = [row for row in csv.DictReader(handle) if row.get("entry_id") == entry_id]
    if len(rows) < 2:
        raise VerifyError(f"{entry_id} has {len(rows)} lines in {ledger}")
    return rows


def read_decision(db: Path) -> list[sqlite3.Row]:
    uri = f"{db.resolve().as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        conn.row_factory = sqlite3.Row
        return list(conn.execute(
            "SELECT id, entry_id, decision, reviewer, note, narrative_id, ledger_id "
            "FROM decisions ORDER BY id"
        ))
    finally:
        conn.close()


def screenshot(page, evidence: Path, name: str) -> None:
    path = evidence / name
    page.screenshot(path=str(path), full_page=True)
    if not path.is_file() or path.stat().st_size < 1000:
        raise VerifyError(f"screenshot {path} is missing or empty")


def drive_review(state: dict) -> None:
    evidence = Path(state["evidence"])
    playwright, browser, page = open_page(state["url"])
    try:
        wait_queue(page, evidence)
        text = page_text(page)
        if "Review rows keyed by" not in text or "csv:" not in text:
            dump_failure(page, evidence)
            raise VerifyError("the sidebar did not key this ledger as csv:<sha256>")
        if "No narrative yet for this entry." not in text:
            dump_failure(page, evidence)
            raise VerifyError(
                "a fresh review database already has a narrative; refusing to record on it"
            )
        narrative_button = require_key_not_used(page)
        entry_id = inspect_entry(page)
        reasons = section_between(text, "Why it was flagged", "Journal entry lines")
        if "JET-" not in reasons:
            dump_failure(page, evidence)
            raise VerifyError(f"no test id in the flag reasons:\n{reasons[:1500]}")
        (evidence / "flag-reasons.txt").write_text(reasons, encoding="utf-8")
        lines = entry_lines(Path(state["ledger"]), entry_id)
        with (evidence / "entry-lines.txt").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(lines[0]))
            writer.writeheader()
            writer.writerows(lines)
        screenshot(page, evidence, "review-opened.png")

        sidebar = page.locator('[data-testid="stSidebar"]')
        reviewer = sidebar.get_by_label("Reviewer", exact=True)
        reviewer.click()
        reviewer.fill(REVIEWER)
        reviewer.press("Enter")
        # Enter reruns the script and replaces the button. Enabled is the
        # signal that the new run drew the form with the name in place.
        from playwright.sync_api import expect

        record = page.get_by_role("button", name="Record decision")
        try:
            expect(record).to_be_enabled(timeout=180_000)
        except AssertionError:
            dump_failure(page, evidence)
            raise VerifyError(
                "Record decision stayed disabled after the reviewer name was set"
            ) from None

        form = page.locator('[data-testid="stForm"]')
        form.get_by_text("Escalate", exact=True).click()
        # The radio is inside the form, so the click must not have rerun the page.
        checked = form.locator("label").filter(has_text=re.compile(r"^Escalate$")).locator("input")
        if checked.count() and not checked.is_checked():
            dump_failure(page, evidence)
            raise VerifyError("Escalate is not selected")
        form.get_by_label("Note").fill(NOTE)
        screenshot(page, evidence, "review-decision-filled.png")
        record.click()
        page.get_by_text(f"Recorded: escalate by {REVIEWER}.").wait_for(timeout=180_000)
        page.get_by_text("Decision history (append-only)").wait_for()
        if "Review progress: escalate 1" not in page_text(page):
            dump_failure(page, evidence)
            raise VerifyError("review progress did not show escalate 1")
        decided = page.locator('[data-testid="stMetric"]').filter(has_text="Decided")
        value = decided.locator('[data-testid="stMetricValue"]').inner_text().strip()
        if value != "1":
            dump_failure(page, evidence)
            raise VerifyError(f"Decided metric is {value!r}, expected 1")
        # Still unclicked after the rerun that recorded the decision.
        require_key_not_used(page)
        page.get_by_text("Decision history (append-only)").scroll_into_view_if_needed()
        screenshot(page, evidence, "review-decision-recorded.png")
        snapshot = page.locator('[data-testid="stApp"]').aria_snapshot()
        (evidence / "review-after.aria.txt").write_text(snapshot, encoding="utf-8")

        rows = read_decision(Path(state["db"]))
        rendered = []
        for row in rows:
            rendered.append(
                f"id={row['id']} entry_id={row['entry_id']} decision={row['decision']} "
                f"reviewer={row['reviewer']} narrative_id={row['narrative_id']} "
                f"ledger_id={row['ledger_id']}\nnote={row['note']}"
            )
        (evidence / "decision-row.txt").write_text(
            f"narrative_button: {narrative_button}\n" + "\n".join(rendered) + "\n",
            encoding="utf-8",
        )
        if len(rows) != 1:
            raise VerifyError(f"expected one decision row, found {len(rows)}")
        row = rows[0]
        if row["entry_id"] != entry_id or row["decision"] != "escalate":
            raise VerifyError(f"stored decision does not match the page: {rendered[0]}")
        if row["reviewer"] != REVIEWER or row["note"] != NOTE:
            raise VerifyError("stored reviewer or note does not match what was submitted")
        if row["narrative_id"] is not None:
            raise VerifyError("the decision points at a narrative; the run did not write one")
        if not str(row["ledger_id"]).startswith("csv:"):
            raise VerifyError(f"decision is not filed under a csv ledger: {row['ledger_id']}")
    except VerifyError:
        raise
    except Exception as exc:
        dump_failure(page, evidence)
        raise VerifyError(f"{type(exc).__name__}: {exc}") from exc
    finally:
        close_browser(playwright, browser)


def inspect_entry(page) -> str:
    # The id is the combobox value. The widget's inner text is only the label.
    value = page.get_by_role("combobox", name="Inspect entry").input_value().strip()
    if ENTRY_ID.fullmatch(value) is None:
        raise VerifyError(f"Inspect entry did not show an entry id: {value!r}")
    return value


def drive_tab(state: dict, target: str) -> None:
    label, ready, filename = TABS[target]
    evidence = Path(state["evidence"])
    playwright, browser, page = open_page(state["url"])
    try:
        wait_queue(page, evidence)
        page.get_by_role("tab", name=label).click()
        # "Conformity" is also a substring of the Benford caption ("close conformity").
        page.get_by_text(ready, exact=target == "benford").wait_for(timeout=180_000)
        text = page_text(page)
        if target in ("tiers", "quality") and "Read these sceptically" not in text:
            dump_failure(page, evidence)
            raise VerifyError(f"the {label} tab does not show the detection caveat")
        if target == "quality" and "Provide a labels CSV" in text:
            dump_failure(page, evidence)
            raise VerifyError("detection quality has no labels; the launch ledger was not paired")
        if target == "benford" and "MAD" not in text:
            dump_failure(page, evidence)
            raise VerifyError("the Benford tab did not show MAD")
        screenshot(page, evidence, filename)
    except VerifyError:
        raise
    except Exception as exc:
        dump_failure(page, evidence)
        raise VerifyError(f"{type(exc).__name__}: {exc}") from exc
    finally:
        close_browser(playwright, browser)


def cmd_launch() -> None:
    repo = repo_root()
    home = home_dir()
    evidence = evidence_dir()
    refuse_checkout_paths(home, evidence, repo)
    evidence.mkdir(parents=True, exist_ok=True)
    if state_path().is_file():
        stale = json.loads(state_path().read_text(encoding="utf-8"))
        pid = int(stale.get("pid", 0))
        if pid and pid_alive(pid) and our_server(pid, home):
            raise VerifyError(
                f"a verification server is already running as pid {pid}. "
                "Run cleanup before launch."
            )
    data = home / "data"
    if data.exists():
        raise VerifyError(f"{data} already exists. Run cleanup before launch.")
    data.mkdir(parents=True)
    config = home / ".streamlit"
    config.mkdir()
    (config / "config.toml").write_text(
        "[browser]\ngatherUsageStats = false\n\n"
        "[server]\nheadless = true\naddress = \"127.0.0.1\"\n"
        "fileWatcherType = \"none\"\nrunOnSave = false\n\n"
        "[global]\ndevelopmentMode = false\n",
        encoding="utf-8",
    )
    # cwd is the disposable home, so a checkout .env is not what the process loads.
    generate_log = run_logged_generate(data, evidence, home)
    if "realistic-" in generate_log or "heldout-" in generate_log:
        raise VerifyError("generate wrote a realistic or held-out ledger")
    if "ledger.csv" not in generate_log:
        raise VerifyError("generate did not report ledger.csv")
    port = free_port()
    url = f"http://127.0.0.1:{port}"
    log_path = evidence / "streamlit.log"
    log_handle = log_path.open("w", encoding="utf-8")
    env = os.environ.copy()
    env["STREAMLIT_BROWSER_GATHER_USAGE_STATS"] = "false"
    env["STREAMLIT_SERVER_HEADLESS"] = "true"
    proc = subprocess.Popen(
        [
            sys.executable, "-m", "streamlit", "run", str(repo / "app.py"),
            "--server.headless", "true",
            "--server.address", "127.0.0.1",
            "--server.port", str(port),
            "--browser.gatherUsageStats", "false",
            "--server.fileWatcherType", "none",
            "--global.developmentMode", "false",
        ],
        cwd=str(home),
        env=env,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    state = {
        "home": str(home),
        "repo": str(repo),
        "port": port,
        "pid": proc.pid,
        "url": url,
        "ledger": str(data / "ledger.csv"),
        "labels": str(data / "labels.csv"),
        "db": str(data / "review.sqlite"),
        "evidence": str(evidence),
    }
    save_state(state)
    try:
        wait_health(url, proc, log_path)
        playwright, browser, page = open_page(url)
        try:
            wait_queue(page, evidence)
        finally:
            close_browser(playwright, browser)
    except Exception:
        cmd_cleanup()
        raise
    if not bound_to_loopback(port):
        cmd_cleanup()
        raise VerifyError(f"streamlit port {port} is not bound to 127.0.0.1")
    pointer = Path("/opt/cursor/artifacts/verify-before-done/LATEST.txt")
    pointer.parent.mkdir(parents=True, exist_ok=True)
    pointer.write_text(str(evidence) + "\n", encoding="utf-8")
    print(f"ready {url} pid {proc.pid} evidence {evidence}")


def run_logged_generate(data: Path, evidence: Path, home: Path) -> str:
    # Same shape as run_cli, but launch has not written state yet.
    proc = subprocess.run(
        [sys.executable, "-m", "ledgerlens.cli", "generate", "--out-dir", str(data)],
        cwd=str(home),
        check=False,
        capture_output=True,
        text=True,
    )
    text = (
        f"$ {sys.executable} -m ledgerlens.cli generate --out-dir {data}\n"
        f"exit: {proc.returncode}\n--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}"
    )
    (evidence / "generate.log").write_text(text, encoding="utf-8")
    if proc.returncode != 0:
        raise VerifyError(f"generate failed\n{(proc.stderr or proc.stdout)[-2000:]}")
    return text


def import_versions() -> str:
    try:
        import streamlit

        from ledgerlens import __version__
    except ImportError as exc:
        raise VerifyError(
            "ledgerlens or streamlit is not importable from this interpreter. "
            "From the repo root: python3 -m venv .venv && source .venv/bin/activate "
            '&& pip install -e ".[dev,app]" && pip install playwright'
        ) from exc
    return f"ledgerlens {__version__}; streamlit {streamlit.__version__}; python {sys.version.split()[0]}"


def cmd_doctor() -> str:
    state = load_state()
    home = Path(state["home"])
    repo = Path(state["repo"])
    evidence = Path(state["evidence"])
    pid = int(state["pid"])
    port = int(state["port"])
    problems = []
    if not pid_alive(pid):
        problems.append(f"pid {pid} is not running")
    elif not our_server(pid, home):
        problems.append(f"pid {pid} is not the streamlit this launch started: {cmdline(pid)!r}")
    else:
        try:
            cwd = Path(os.readlink(f"/proc/{pid}/cwd"))
        except OSError as exc:
            problems.append(f"could not read the server cwd: {exc}")
        else:
            if cwd.resolve() != home.resolve():
                problems.append(f"server cwd is {cwd}, not {home}")
    if not bound_to_loopback(port):
        problems.append(f"port {port} is not bound to 127.0.0.1")
    health = state["url"].rstrip("/") + "/_stcore/health"
    try:
        with urllib.request.urlopen(health, timeout=3) as resp:
            body = resp.read().decode("utf-8", "replace").strip()
            if resp.status != 200 or "ok" not in body.lower():
                problems.append(f"health {health} returned {resp.status} {body!r}")
    except (OSError, urllib.error.URLError) as exc:
        problems.append(f"health {health} failed: {exc}")
    ledger = Path(state["ledger"])
    labels = Path(state["labels"])
    if ledger.name != "ledger.csv" or not inside(ledger, home):
        problems.append(f"ledger is not the disposable ledger.csv: {ledger}")
    elif not ledger.is_file():
        problems.append(f"missing {ledger}")
    if labels.name != "labels.csv" or not inside(labels, home) or not labels.is_file():
        problems.append(f"labels are not the disposable labels.csv: {labels}")
    # ingest.identity_path: ledger.csv beside ledger.identity.json.
    sidecar = ledger.with_name(ledger.stem + ".identity.json")
    if sidecar.exists():
        problems.append(f"refusing a ledger with an identity sidecar: {sidecar}")
    controls = ledger.with_name(ledger.stem + ".controls.json")
    if controls.exists():
        problems.append(f"refusing a ledger with a controls file: {controls}")
    try:
        refuse_checkout_paths(home, evidence, repo)
    except VerifyError as exc:
        problems.append(str(exc))
    key_state = "set" if os.environ.get("ANTHROPIC_API_KEY") else "unset"
    try:
        versions = import_versions()
    except VerifyError as exc:
        versions = str(exc)
        problems.append(str(exc))
    report = "\n".join((
        f"url: {state['url']}",
        f"pid: {pid}",
        f"home: {home}",
        f"ledger: {ledger}",
        f"labels: {labels}",
        f"review_db: {state['db']}",
        f"evidence: {evidence}",
        f"versions: {versions}",
        f"ANTHROPIC_API_KEY: {key_state}",
        f"loopback: {bound_to_loopback(port)}",
        "problems: " + ("; ".join(problems) if problems else "none"),
    )) + "\n"
    if problems:
        raise VerifyError(report)
    return report


def cmd_cli(target: str) -> None:
    state = load_state()
    ledger = state["ledger"]
    labels = state["labels"]
    # cwd is the disposable home so the CLI's .env load does not read the checkout.
    if target == "test":
        text = run_cli(["test", ledger, "--labels", labels], "test.log", Path(state["home"]))
        if "Ran " not in text or "Read these sceptically" not in text:
            raise VerifyError("ledgerlens test did not print the run line and the caveat")
    elif target == "summary":
        run_cli(["summary", ledger, "--labels", labels], "summary.log", Path(state["home"]))
    elif target == "benford":
        run_cli(["benford", ledger, "--by", "account_code"], "benford.log", Path(state["home"]))
    else:
        raise VerifyError(f"unknown cli target {target}")
    print(f"cli {target} wrote {state['evidence']}")


def cmd_drive(target: str) -> None:
    state = load_state()
    if target == "review-decision":
        drive_review(state)
    elif target in TABS:
        drive_tab(state, target)
    else:
        raise VerifyError(f"unknown drive target {target}")
    print(f"drive {target} wrote {state['evidence']}")


def cmd_cleanup() -> None:
    path = state_path()
    if not path.is_file():
        home = home_dir()
        if home.exists() and not inside(home, repo_root()):
            subprocess.run(["rm", "-rf", str(home)], check=False)
        print("nothing to stop")
        return
    state = json.loads(path.read_text(encoding="utf-8"))
    pid = int(state.get("pid", 0))
    evidence = state.get("evidence", "")
    if pid and pid_alive(pid):
        if not our_server(pid, Path(state["home"])):
            raise VerifyError(
                f"pid {pid} is alive but it is not the server this launch started; not killing it"
            )
        try:
            os.killpg(os.getpgid(pid), 15)
        except OSError:
            os.kill(pid, 15)
        for _ in range(50):
            if not pid_alive(pid):
                break
            time.sleep(0.1)
        if pid_alive(pid):
            try:
                os.killpg(os.getpgid(pid), 9)
            except OSError:
                os.kill(pid, 9)
    home = Path(state["home"])
    if home.exists() and not inside(home, Path(state["repo"])):
        subprocess.run(["rm", "-rf", str(home)], check=False)
    if evidence and not Path(evidence).is_dir():
        raise VerifyError(f"cleanup removed the evidence directory {evidence}")
    print(f"stopped; evidence kept at {evidence}")


def evidence_missing(evidence: Path) -> list[str]:
    missing = []
    for name in PROOF:
        path = evidence / name
        if not path.is_file() or path.stat().st_size == 0:
            missing.append(name)
    return missing


def cmd_prove() -> None:
    repo = repo_root()
    data = repo / "data"
    before = sorted(p.name for p in data.iterdir()) if data.is_dir() else None
    evidence = evidence_dir()
    os.environ["LEDGERLENS_VERIFY_EVIDENCE"] = str(evidence)
    notes = []
    failure = ""
    try:
        cmd_launch()
        try:
            report = cmd_doctor()
        except VerifyError as exc:
            (evidence / "doctor.txt").write_text(str(exc), encoding="utf-8")
            raise
        (evidence / "doctor.txt").write_text(report, encoding="utf-8")
        print(report, end="")
        cmd_cli("test")
        cmd_drive("review-decision")
        for target in ("tiers", "benford", "quality"):
            cmd_drive(target)
        generate = (evidence / "generate.log").read_text(encoding="utf-8")
        match = re.search(r"Wrote [0-9,]+ lines / ([0-9,]+) entries", generate)
        count = match.group(1) if match else "unknown"
        if count != "5,085":
            notes.append(
                f"the default ledger at v1.3.0 has 5,085 entries; this run generated {count}"
            )
    except VerifyError as exc:
        failure = str(exc)
        print(failure, file=sys.stderr)
    except Exception as exc:
        failure = f"{type(exc).__name__}: {exc}"
        print(failure, file=sys.stderr)
    finally:
        try:
            cmd_cleanup()
        except VerifyError as exc:
            failure = (failure + "\n" if failure else "") + str(exc)
    after = sorted(p.name for p in data.iterdir()) if data.is_dir() else None
    if before != after:
        failure = (failure + "\n" if failure else "") + (
            f"the checkout data directory changed: before={before} after={after}"
        )
    missing = evidence_missing(evidence) if evidence.is_dir() else list(PROOF)
    if missing:
        failure = (failure + "\n" if failure else "") + "missing proof: " + ", ".join(missing)
    if failure:
        verdict = "FAIL"
    elif notes:
        verdict = "PASS+NOTES"
    else:
        verdict = "PASS"
    lines = [f"VERDICT: {verdict}"]
    if notes:
        lines.extend(f"NOTE: {note}" for note in notes)
    if failure:
        lines.append("FAILURE:")
        lines.append(failure)
    lines.append(f"evidence: {evidence}")
    for name in PROOF:
        path = evidence / name
        size = path.stat().st_size if path.is_file() else 0
        lines.append(f"file: {name} bytes={size}")
    text = "\n".join(lines) + "\n"
    if evidence.is_dir():
        (evidence / "checklist.txt").write_text(text, encoding="utf-8")
    print(text, end="")
    if verdict == "FAIL":
        raise SystemExit(1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify LedgerLens before calling work done.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("launch")
    sub.add_parser("doctor")
    sub.add_parser("cleanup")
    sub.add_parser("prove")
    drive = sub.add_parser("drive")
    drive.add_argument("target", choices=("review-decision", *TABS))
    cli = sub.add_parser("cli")
    cli.add_argument("target", choices=("test", "summary", "benford"))
    args = parser.parse_args(argv)
    try:
        if args.command == "launch":
            cmd_launch()
        elif args.command == "doctor":
            print(cmd_doctor(), end="")
        elif args.command == "cleanup":
            cmd_cleanup()
        elif args.command == "prove":
            cmd_prove()
        elif args.command == "drive":
            cmd_drive(args.target)
        elif args.command == "cli":
            cmd_cli(args.target)
    except VerifyError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
