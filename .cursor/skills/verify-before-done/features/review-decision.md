# Record a decision

A reviewer names themselves, reads the entry the queue opens first, chooses Escalate, and sees that choice in the append-only history. The same choice is in the review database afterwards.

## Sub-features

- `review-open` shows the queue and the flag reason for the entry the Inspect entry control opens on.
- `review-lines` shows that entry's journal lines on the page.
- `review-escalate` records Escalate under `verify.reviewer` with the note below.
- `review-history` shows Decision history after the recording.
- `review-stored` reads that one row back from the database without writing.

## How to get to it (user POV)

- Launch the dashboard. It opens on the Exception queue tab.
- The sidebar already names the synthetic ledger, the labels and the review database, because Streamlit was started in the disposable home.
- Type the reviewer name in the sidebar. The decision form's Record decision button stays disabled until that name is committed.

## Driving it with verify.py

Preconditions:

- `verify.py doctor` reports `problems: none` and a ledger path ending in `data/ledger.csv` inside the disposable home.
- The page shows `No narrative yet for this entry.` Recording on a database that already has a note is a different run.
- The reviewer field starts empty.

- **Open the queue.** `verify.py launch` already waited until `Why it was flagged` was on the page. `verify.py drive review-decision` opens a fresh browser at the instance URL and waits for that text again. The sidebar contains `Review rows keyed by` and a `csv:` id.
- **Read the entry.** The Inspect entry control shows an id of the form `JE-YYYY-NNNNNN`. The text under Why it was flagged contains a `JET-` id. The heading Journal entry lines is on the page. The drive saves `review-opened.png`, `flag-reasons.txt` and `entry-lines.txt`.
- **Name the reviewer.** Fill `Reviewer` with `verify.reviewer` and press Enter. The script reruns. Record decision becomes enabled.
- **Choose Escalate.** Click Escalate inside the decision form. Nothing is selected when the form appears. Fill `Note` with `Synthetic ledger only. Escalate for the verification run.` The drive saves `review-decision-filled.png` before submitting.
- **Record.** Click Record decision. The page says `Recorded: escalate by verify.reviewer.` Review progress includes `escalate 1`. The Decided metric reads `1`. The heading `Decision history (append-only)` is on the page. The drive saves `review-decision-recorded.png` and `review-after.aria.txt`.
- **Read the row back.** The drive opens the review database with SQLite `mode=ro` and writes `decision-row.txt`. One row, the entry id from Inspect entry, decision `escalate`, reviewer `verify.reviewer`, the note above, `narrative_id` empty, `ledger_id` starting with `csv:`.
- **Leave the narrative button alone.** The drive checks it and does not click it. With no API key the button is disabled and the page says `Set ANTHROPIC_API_KEY`. With a key already in the environment the button may be enabled. Either way it is not clicked, and `decision-row.txt` records which of the two it was.

## Gotchas

- Record decision does nothing useful until a choice is selected. The form has no preselected decision. The drive clicks Escalate before Record decision.
- The reviewer name is committed with Enter, then the script reruns, then the button enables. Clicking Record decision in the same moment as typing the name races that rerun.
- The queue order is risk score, then model score. `ledgerlens test` orders its top 10 by risk score, amount and entry id. The entry on the page is the one that counts, not the first line of the CLI top 10.
- Write narrative is not this flow. Clicking it spends an API call when a key is present. `prove` must not do that.
- A decision with no narrative is valid. An empty `narrative_id` is the expected row, not a failed save.
- The history grid is a canvas. Use the screenshot and `decision-row.txt`, not the accessibility snapshot, for the cell values.
- Do not insert the row with SQL. The button is the path a reviewer has.
