"""The live demo: the review dashboard on a synthetic ledger, for anyone with the link.

    streamlit run demo/app.py

It makes its own ledger and takes no path, so there is nothing of the server's to open and no
way to load a real one. It holds no API key: the notes on show are the ones the real API wrote
for the narrative eval, committed under evals/. Each visit gets a review database of its own,
so nobody sees what another visitor typed.

The package is read from this checkout, not installed: an installed copy would stay as it was
when a push changes the code the host serves.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
import time
from contextlib import closing, suppress
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:  # once: this script runs again at every click
    sys.path.insert(0, str(ROOT / "src"))

# Before the imports below, which take a sleeping host many seconds with nothing on the page.
# The placeholder is made at every run, so that what follows it keeps its place.
starting = st.empty()
if "demo_db" not in st.session_state:
    starting.info("Starting the demo. The first visit after a quiet spell can take a minute.")

from ledgerlens.dashboard import page  # noqa: E402
from ledgerlens.generate import generate_ledger  # noqa: E402
from ledgerlens.ingest import ledger_identity, load_csv  # noqa: E402
from ledgerlens.narrate import DEFAULT_MODEL  # noqa: E402
from ledgerlens.review import ReviewStore  # noqa: E402

BANNER = (
    "**Synthetic data:** a made-up company's ledger. To record a decision, type any name in the "
    "sidebar. It shows in this browser tab only, and a reload starts over. The server keeps it for "
    "a day or more, so type nothing private. "
    "Claude wrote the notes beforehand, for some of the entries. "
    "[Code, method and limits](https://github.com/JasonIIVI/Rio-Ledger-Lens)"
)
VISITS_KEPT = 24 * 60 * 60  # seconds


@st.cache_resource(show_spinner="Making the ledger...")
def prepared() -> Path:
    """A folder with the default ledger, its labels, and a review database holding the notes."""
    folder = Path(tempfile.mkdtemp(prefix="ledgerlens-demo-"))
    lines, labels = generate_ledger()
    lines.to_csv(folder / "ledger.csv", index=False)
    labels.to_csv(folder / "labels.csv", index=False)
    ledger_id = ledger_identity(load_csv(folder / "ledger.csv"), folder / "ledger.csv")
    ReviewStore(folder / "notes.sqlite", ledger_id)
    # Not save_narrative: it dates a note now, and these were written on the day of their run.
    with closing(sqlite3.connect(folder / "notes.sqlite")) as conn, conn:
        conn.executemany(
            "INSERT INTO narratives (entry_id, summary, why_flagged, evidence_to_request, "
            "suggested_control, confidence, model, generated_at, ledger_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(row["entry_id"], note["summary"], note["why_flagged"], "\n".join(note["evidence_to_request"]),
              note["suggested_control"], note["confidence"], row["model"], row["graded_at"], ledger_id)
             for row, note in notes(ledger_id)])
    (folder / "visits").mkdir()
    return folder


def notes(ledger_id: str) -> list[tuple[dict, dict]]:
    """The committed eval's notes on this ledger, from the model the tool uses by default: a run on
    another model would show here as a newer version of each. Not the one on an entry whose
    description the eval replaced: it answers a text this ledger does not hold."""
    evals = ROOT / "evals" / "narratives"
    replaced = {case["entry_id"] for case in json.loads((evals / "cases.json").read_text(encoding="utf-8"))["cases"]
                if case.get("overrides")}
    rows = [json.loads(line) for path in sorted(evals.glob("runs/*/results.jsonl"))
            for line in path.read_text(encoding="utf-8").splitlines()]
    return [(row, row["narrative"]) for row in rows
            if row["status"] == "ok" and row["model"] == DEFAULT_MODEL
            and row["entry_id"] not in replaced
            and ledger_id == "csv:" + row["ledger_sha256"]]


def own_database(folder: Path) -> Path:
    """This visit's review database: a copy of the notes, made at its first run."""
    if "demo_db" not in st.session_state:
        for old in (folder / "visits").iterdir():
            with suppress(FileNotFoundError):  # another visit's journal, or one it cleared first
                if time.time() - old.stat().st_mtime > VISITS_KEPT:
                    old.unlink()
        with tempfile.NamedTemporaryFile(dir=folder / "visits", suffix=".sqlite", delete=False) as file:
            st.session_state["demo_db"] = file.name
        shutil.copyfile(folder / "notes.sqlite", st.session_state["demo_db"])
    return Path(st.session_state["demo_db"])


if __name__ == "__main__":
    made = prepared()
    starting.empty()
    page(str(made / "ledger.csv"), str(made / "labels.csv"), str(own_database(made)), demo=BANNER)
