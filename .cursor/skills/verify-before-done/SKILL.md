---
name: verify-before-done
description: >-
  Launch LedgerLens on a disposable synthetic ledger, drive the review
  dashboard in a browser and the journal-entry commands in the CLI, and save
  screenshots and command output before calling work done. Use before
  reporting a LedgerLens change done, or when asked to verify the dashboard,
  the exception queue, the journal-entry tests, Benford, or detection quality.
---

# Verify LedgerLens before calling work done

A green import, a passing unit test, or a sentence that says the page works is not done. Done means this skill's checks passed on the running app, and the proof files are still on disk after the server is stopped.

The shape follows the pstack verification skill: Launch, Doctor, Drive, Evidence, Cleanup. The feature map under `features/` is the list of user-facing flows. `prove` runs the core one (record an escalate decision on the synthetic ledger) plus the three other dashboard tabs and `ledgerlens test` on that same ledger. When a change touches a flow `prove` does not drive, run that flow's file too. Do not mark a skipped flow as covered by a different one.

The script runs on macOS and Linux. The product under test is this checkout's package and `app.py`. An editable install made from another checkout would be the wrong code: doctor names the file `ledgerlens` is imported from, and fails when it is not under this checkout's `src/`. In a worktree that shares a virtualenv, set `PYTHONPATH` to the worktree's `src` (the full path). This skill does not change detection, the dashboard, or the CLI. It never generates the held-out seed or `REALISTIC_SEED`, never writes into the checkout's `data/`, and never invents an API key or a QuickBooks credential.

## Launch

From the repository root, with Python 3.9 or newer:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,app,verify]"
```

If `python3 -m venv` fails because `ensurepip` is missing, install the distro `python3-venv` package and run the venv command again. The helper opens Google Chrome when it is installed. Otherwise install Playwright's browser once:

```bash
python -m playwright install chromium
```

Start a disposable instance. This generates the ordinary synthetic ledger (the generator's default seed and dates, no `--held-out`, no `--realistic`, no `--seed`) under `/tmp/ledgerlens-verify/data`, then starts Streamlit with that directory as its working directory so the sidebar defaults `data/ledger.csv`, `data/labels.csv` and `data/review.sqlite` are that ledger. The server listens on `127.0.0.1` and a free port, not 8501, so it does not take a dashboard someone already has open. Ready means the exception queue has rendered `Why it was flagged`, not merely that `/_stcore/health` returned ok. The first load fits the model and can take a few minutes.

```bash
.venv/bin/python .cursor/skills/verify-before-done/scripts/verify.py launch
```

One instance owns `/tmp/ledgerlens-verify`. A second run sets `LEDGERLENS_VERIFY_HOME` to a new or empty directory outside the checkout: launch refuses a directory that holds anything, your home directory, the checkout, and any directory that holds one of those. `LEDGERLENS_VERIFY_EVIDENCE` overrides the proof directory, which must be new or empty too, so an earlier run's file cannot pass for this run's proof. Leave both unset for `prove`.

Narration (`ledgerlens narrate`, the dashboard's Write narrative button) needs `ANTHROPIC_API_KEY` in the checkout's `.env` or the environment. A QuickBooks pull needs `QBO_CLIENT_ID` and `QBO_CLIENT_SECRET` plus a sandbox token. This skill does not create those, does not copy `.env.example` into `.env`, and does not call either flow. A missing key is the expected state for `prove`. If a key is already in the environment, the narrative button may be enabled; still do not click it unless the task is narration and the operator already provided a real key.

## Doctor

Read-only. Run it before driving whenever the page looks wrong. It checks that the recorded pid is alive, that it is Streamlit running `app.py` with the disposable home as its working directory, that the port is bound to `127.0.0.1` and no other address, that `ledgerlens` is imported from this checkout, that health returns ok, that the ledger and labels are `ledger.csv` and `labels.csv` inside that home, and that no QuickBooks identity sidecar and no controls file sit beside the ledger. It reports whether `ANTHROPIC_API_KEY` is set or unset, and does not print the value.

```bash
.venv/bin/python .cursor/skills/verify-before-done/scripts/verify.py doctor
```

A problem is printed as the report and the command exits 1. Do not drive that instance.

## Drive

The harness is `verify.py`. Prefer its commands over ad-hoc clicks. Browser actions use accessible names (the sidebar label `Reviewer`, the radio `Escalate`, the button `Record decision`, the tabs `Tier comparison`, `Benford`, `Detection quality`). The helper runs headless Chrome.

```bash
.venv/bin/python .cursor/skills/verify-before-done/scripts/verify.py drive review-decision
.venv/bin/python .cursor/skills/verify-before-done/scripts/verify.py drive tiers
.venv/bin/python .cursor/skills/verify-before-done/scripts/verify.py drive benford
.venv/bin/python .cursor/skills/verify-before-done/scripts/verify.py drive quality
.venv/bin/python .cursor/skills/verify-before-done/scripts/verify.py cli test
.venv/bin/python .cursor/skills/verify-before-done/scripts/verify.py cli summary
.venv/bin/python .cursor/skills/verify-before-done/scripts/verify.py cli benford
```

`drive review-decision` is the core loop: a fresh browser session, the entry the queue opens first, the flag reason and the journal lines, the reviewer name `verify.reviewer`, Escalate, a short note, Record decision, the append-only history on the page, then a read-only query of `decisions`. It does not insert a row with SQL and it does not click Write narrative.

`cli test` runs `ledgerlens test <ledger> --labels <labels>` on the disposable files and saves stdout, stderr and the exit code. The CLI's top-10 order is not the dashboard's queue order. Trust the entry id on the page.

Recipes, preconditions and gotchas are in `features/`. Read `features/README.md` first.

## Evidence

`prove` writes a new directory:

```text
~/.cache/ledgerlens-verify/<YYYYMMDDTHHMMSSZ>/
```

`$XDG_CACHE_HOME` replaces `~/.cache` when it is set. On a machine with `/opt/cursor/artifacts` (a Cursor cloud agent), the directory is `/opt/cursor/artifacts/verify-before-done/<YYYYMMDDTHHMMSSZ>/` instead. `LATEST.txt` beside the run directories holds the latest path. The directory is outside the checkout and outside the home cleanup deletes.

| File | What it proves |
|---|---|
| `generate.log` | `ledgerlens generate` exit code and the ordinary `ledger.csv` path |
| `streamlit.log` | server log |
| `doctor.txt` | pid, loopback bind, versions, the package file under test, key set or unset |
| `test.log` | `ledgerlens test --labels`, including the detection caveat |
| `review-opened.png` | queue open on the first entry, reason and lines visible |
| `review-decision-filled.png` | Escalate selected and the note filled, before submit |
| `review-decision-recorded.png` | `Recorded: escalate by verify.reviewer.` and the history |
| `review-after.aria.txt` | accessibility snapshot after the decision |
| `flag-reasons.txt` | the DOM text between "Why it was flagged" and "Journal entry lines" |
| `entry-lines.txt` | that entry's lines read back from the CSV |
| `decision-row.txt` | the one `decisions` row, read with SQLite `mode=ro` |
| `tab-tiers.png` `tab-benford.png` `tab-quality.png` | the other three tabs |
| `checklist.txt` | `VERDICT: PASS`, `PASS+NOTES`, or `FAIL` |
| `failure.png` `failure.txt` | only when a drive stops early |

Proof standards:

- Exercise the page and the CLI. Do not call `ReviewStore.record`, insert into `decisions`, or satisfy the check by editing the DOM.
- Save the action and the result: the filled form, then the history and the stored row. The last screenshot alone is not the proof.
- The journal-line grid and the history grid are canvases. Their cell text may be missing from the accessibility snapshot. The screenshots, `flag-reasons.txt` (the reasons are markdown, so they are in the DOM), `entry-lines.txt` and `decision-row.txt` are the record of those values.
- `ledgerlens test` prints the detection caveat because the labels were passed. A number from that log is not a new measurement. Quote it only with the caveat that is in the same log.
- Mocks are not used. The model fit and the tests run on the generated ledger. The narrative API is not called, which is observable: `narrative_id` is empty and the button was not clicked. `decision-row.txt` records whether the button was enabled.
- The default generator writes 5,085 entries. `prove` records a `NOTE` when the count differs and still passes the rest. Report `PASS+NOTES` when that line is present. Do not call it a clean pass.

Each screenshot waits until every table on the open tab has painted, the Benford chart is there, and two pictures in a row are identical. A page that never gets there fails the run. That is still not a reading of the page. Open the three `review-*.png` files and the tab screenshots before reporting done. A Streamlit exception, a blank grid, or a history that does not show the escalate row means the run failed even if a later file exists.

## Cleanup

Stop only the server this launch started, then delete the disposable home (ledger, labels, review database, Streamlit config). Never `pkill streamlit` and never kill port 8501: that may be someone's dashboard.

```bash
.venv/bin/python .cursor/skills/verify-before-done/scripts/verify.py cleanup
```

The command signals the recorded pid only when its command line is the dashboard's and its working directory is the disposable home (read from `/proc` on Linux, with `ps` and `lsof` on macOS). When the system will not say, it stops nothing and deletes nothing. It deletes only a directory holding the marker file launch wrote, `.ledgerlens-verify`. Proof files are not in that tree. After cleanup, the evidence directory must still contain every file in the table above. A cleanup that deletes them is a failure.

## The run that has to pass

```bash
.venv/bin/python .cursor/skills/verify-before-done/scripts/verify.py prove
```

`prove` is launch, doctor, `cli test`, `drive review-decision`, the three tabs, cleanup, then the survival check. Exit 0 only for `PASS` or `PASS+NOTES`. `checklist.txt` is the verdict.

## Checklist before reporting done

Do this after the change under test is in the tree the server loaded. All of it. A missing item is not done.

1. `prove` exited 0 and `checklist.txt` says `VERDICT: PASS` or `VERDICT: PASS+NOTES`.
2. The three review screenshots show, in order, the open entry and its flag reason, Escalate with the note filled, and `Recorded: escalate by verify.reviewer.` with Decision history on the page.
3. `decision-row.txt` has one row. Its `entry_id` is the id in `flag-reasons.txt` / the open screenshot, `decision` is `escalate`, `reviewer` is `verify.reviewer`, the note is the sentence the form was filled with, `narrative_id` is `None`, and `ledger_id` starts with `csv:`.
4. `test.log` exits 0 and contains `Read these sceptically`.
5. `doctor.txt` shows the server on `127.0.0.1`, `ANTHROPIC_API_KEY` as `set` or `unset` with no secret value, and `problems: none`.
6. The narrative button was not clicked. `decision-row.txt` says so.
7. The checkout's `data/` is unchanged. No `.env`, controls file, or credential was added.
8. The evidence directory still exists after cleanup, at the path in `LATEST.txt`.
9. If the change is not the review loop, the feature file for the flow that changed was driven too, and its proof is in the evidence directory. A flow that could not run says which precondition was missing. It is not described as passed.

`pytest` is the unit suite, and CI runs it. It does not replace this list.

## Helpers

The only helper is `.cursor/skills/verify-before-done/scripts/verify.py`. The commands above are the interface. `launch` writes `state.json` in the home. `doctor`, `drive` and `cli` read it. `cleanup` removes it with the home.

## Keeping the map honest

When a user-visible flow changes, update the matching file under `features/` in the same change and run `prove` again, plus that flow if `prove` does not drive it. If the page no longer exposes the accessible name a recipe clicks, fix the recipe. Do not weaken a recipe so a broken flow counts as passed.
