# LedgerLens verification map

This directory is the maintained source for verifying LedgerLens as a reviewer would. Read it before driving the app, then follow the feature file for the flow the change touches.

## Baseline preconditions

- The helper is `.cursor/skills/verify-before-done/scripts/verify.py`, run with the repo `.venv` after `pip install -e ".[dev,app]"` and `pip install playwright`.
- `verify.py launch` has exited 0. The server is the one `verify.py doctor` describes.
- The ledger is the ordinary synthetic ledger that launch generated in the disposable home. It is not a QuickBooks pull, and it was not built with `--held-out`, `--realistic` or `--seed`.
- The review database starts empty. `prove` uses a new home, so that is true. Do not point the dashboard at a database that already has decisions.
- Drive only the instance this launch started. A dashboard on port 8501 is not it.
- Proof goes to the evidence directory doctor prints. Cleanup must leave that directory in place.

## Driving conventions

- Start every recipe from the baseline unless the recipe says otherwise.
- Browser steps go through `verify.py drive`. CLI steps go through `verify.py cli`.
- Treat every command as literal. Keep the reviewer name, the note and the flags unchanged.
- The dashboard opens on the Exception queue tab. Other tabs are explicit `drive` targets.
- Restore nothing in the checkout. The disposable home is deleted by `verify.py cleanup`. Do not delete proof files.

## Proof and skip reporting

- Capture the action and the resulting state. For the decision, that is the filled form, the history on the next screen, and the row read back from SQLite.
- A UI proof includes a screenshot. The queue's reason text is also saved from the DOM, because the line grid and the history grid are canvases and their cells may not appear in an accessibility snapshot.
- A CLI proof includes the command, stdout, stderr and the exit code (`test.log` and the matching log for `summary` and `benford`).
- Record which feature was driven. `checklist.txt` is that record for `prove`.
- If a precondition is missing, report the command that was run and the unmet precondition. Do not drive a different feature and call this one done.
- Narration and QuickBooks need credentials this map does not supply. They are not features here. Do not invent a key to add them.

## Feature entry contract

Each feature file has an H1, one opening paragraph, then four H2 sections in order: `Sub-features`, `How to get to it (user POV)`, `Driving it with verify.py`, `Gotchas`.

## Features

- [Record a decision](review-decision.md) is the core loop `prove` drives: open the first queued entry, read why it was flagged, escalate it, see the history, read the row back.
- [Journal-entry tests](rule-tests.md) is `ledgerlens test` on the same synthetic ledger, which `prove` also runs.
- [Tier comparison](tier-comparison.md) is the dashboard tab that keeps the two scores apart. `prove` opens it.
- [Benford](benford.md) is the digit tab and the `benford` command. `prove` opens the tab. The command is a separate drive.
- [Detection quality](detection-quality.md) is the tab that shows precision and recall with the caveat. `prove` opens it. It needs the labels file launch wrote.
