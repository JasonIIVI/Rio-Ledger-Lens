# LedgerLens — working context

Audit analytics over general ledger data. Read this before changing anything.

> This file is committed to a **public** repository. Keep it technical. Personal or
> business context belongs in the private vault, never here.

## Where things are

| | |
|---|---|
| Repo | `JasonIIVI/Rio-Ledger-Lens` (public, MIT) |
| Working folder | `~/Library/Mobile Documents/com~apple~CloudDocs/LedgerGen project` (iCloud) |
| Virtualenvs | `~/.venvs/ledgerlens` (3.9) and `~/.venvs/ledgerlens312` (3.12) — **deliberately outside iCloud**, one set per machine |
| Python here | system 3.9.6 plus python.org **3.12.0** at `/usr/local/bin/python3.12`. Code must stay 3.9-compatible; only `mcp_server.py` needs 3.10+. pandas 2.2 or later (`ingest` imports `pandas.tseries.api.guess_datetime_format`), Streamlit 1.49 or later (`st.dataframe(width="stretch")`); CI installs the latest (pandas 2.3 on 3.9, 3.1 on 3.11 and 3.12; the venvs have 2.3 and 3.0.6), so the floors themselves are not run, and a new pandas reaches CI before the venvs |
| CI | GitHub Actions: pytest on 3.9 / 3.11 / 3.12, each leg type-checked with mypy first and failing under a coverage floor (96% on 3.9, 97% on the others, compared to two decimals), + a detection-quality gate + a `rule-1` job (no data or secret file tracked) + a `package` job (the wheel and source archive built, held to a list of what they may contain, and the wheel used in a folder with no checkout) + a `dashboard` job (the whole suite again with every extra but `verify`, the `app` extra among them, so with pyarrow: on 3.9 under Streamlit 1.50, the last one 3.9 can install, and on 3.12 under the newest; the test jobs install no Streamlit, which requires pyarrow, so their 3.11 and 3.12 legs stay the suite's runs on pandas 3 without pyarrow, and a step in them fails if pyarrow is there); `claude.yml` answers `@claude`; `weekly.yml` regenerates the default ledger on Mondays and opens an Issue with `ledgerlens summary`; `publish.yml` uploads the package to TestPyPI or PyPI, by hand only. The 3.9 jobs run on `ubuntu-24.04` (setup-python has no 3.9 for Ubuntu 26.04, `ubuntu-latest` since November 2026), the rest on `ubuntu-latest`; that holds while GitHub keeps 24.04 runners, and dropping 3.9 is the maintainer's call |
| History | `docs/development-log.md`: each change's full record since v0.3.0 |

```bash
source ~/.venvs/ledgerlens/bin/activate && pytest -q && ruff check src tests app.py demo && mypy
source ~/.venvs/ledgerlens312/bin/activate && pytest -q && mypy   # also runs the MCP tests
```

Run both before every commit. The 3.9 venv has anthropic 0.x; the 3.12 venv has anthropic 1.x
and the MCP SDK, so between them the suite runs under both SDKs and the MCP tests run. They
do not run every version CI does: each CI job installs the newest release its Python allows,
so every job differs from the venvs (the three test jobs on 2026-11-15, among others: ruff
and python-dateutil newer on each; pandas, anthropic, pytest and mcp newer on 3.11 and 3.12;
numpy newer on 3.12; numpy and scipy on 3.11 older than the 3.12 venv's). The dashboard
job's 3.12 leg resolves to a newer pyarrow too. Green here is not yet green there. For the
dashboard that had a second sense until 2026-11-24: its tests read what a session holds
after a stopped run only from Streamlit 1.66 (the dashboard-reads bullet below), and the
3.12 venv had 1.64, so CI's 3.12 dashboard leg could fail where both venvs passed. On the
maintainer's word the 3.12 venv now has Streamlit 1.67.0, that leg's version when it was
installed, and reads a stopped run as CI does; the 3.9 venv stays on 1.50, the last one
Python 3.9 can install. Both venvs have mypy since the same day (1.19.1 on 3.9, the last
release for it, and 2.4.1 on 3.12). CI's 3.11 and 3.12 legs install the newest mypy, so a
new mypy reaches CI before the 3.12 venv, as a new pandas does.

## Current state

The full record of each change since v0.3.0 (what changed, what its reviews found, what was
left as it was) is in `docs/development-log.md`. A merged PR gets one line here and a bullet
there.

| Version | Pull requests | Tag on | Published (UTC) |
|---|---|---|---|
| v1.4.0 | #51 to #53, and #54 (the realistic measurement and the version bump) | `95b5eb2` | 2026-12-09 |
| v1.3.0 | #39, #41 to #48, and the version bump | `6f2c561` | 2026-12-01 |
| v1.2.2 | #32 to #37, bump #38 | `a1bde96` | 2026-11-24 |
| v1.2.1 | #21 to #30, bump #31 | `589c06a` | 2026-11-11 |
| v1.2.0 | #18 to #20 | `1f11203` | 2026-10-24 |
| v1.1.0 | #12 to #15, #17 | `5c99403` | 2026-10-22 |
| v1.0.0 | #8, #9 | `039a3ad` | 2026-10-08 |
| v0.4.0 | #6, #7 | `dc018ed` | 2026-09-30 |
| v0.3.1 | #3 to #5 | `23b1e83` | 2026-09-25 |
| v0.3.0 | #2 | `7973953` | 2026-09-23 |

**On `main` since v1.4.0:**

- The v1.4.0 tag recorded (`docs/record-v1.4.0`): the table above names its commit, `95b5eb2`,
  and the release's day is corrected to 2026-12-09 there and in the changelog.
- The seed comments corrected (`fix/stale-seed-comments`): above `REALISTIC_SEED` and
  `HELD_OUT_SEED` they no longer say the tests fail if anything generates with the seed, which
  stopped being so when each measurement removed its guard; they say what the tests do since.
  Comments only.
- The public docs corrected (`docs/truth-pass`): the README lists the ledger's fourteen columns
  under "Use your own ledger", pinned to `REQUIRED_COLUMNS` by tests, and no longer calls the
  held-out measurement a coming milestone. Documentation, a docstring and tests only.
- A verification skill for coding agents (#55, `.cursor/skills/verify-before-done/`): `verify.py
  prove` launches the dashboard on a disposable copy of the ordinary synthetic ledger, records
  one escalate decision in a browser and keeps the screenshots and command output. It runs on
  macOS and Linux, deletes only a folder it marked as its own, stops only the server it
  started (`tests/test_verify_skill.py`), and needs the `verify` extra (Playwright), which no
  test does. Narration and a QuickBooks pull stay outside it: both need a credential.
  Detection, the dashboard and the CLI are unchanged.
- The dashboard's Benford chart sets observed and expected side by side (#62):
  `st.bar_chart` stacks by default, and it added the two shares.
- A test that could not run says so (#63), the first of the importer's three pull
  requests (`docs/import-ledger.md`): `jets.coverage` puts each test in one of three states (ran,
  ran on some entries, not run) and every output prints the last two with their reason. A ledger
  marks what nobody recorded in `entered_at_basis` and `created_by_known`, which a pull writes; a
  `source` or `account_type` outside `schema.py`'s lists counts as unknown. The three published
  ledgers record everything, so no figure moves.
- `ledgerlens import-ledger` (#64), the second: `importer.py` rewrites an export
  (CSV or Excel) into the ledger's columns through a mapping file. Every row is loaded or counted, the
  export's totals must agree to the cent, what it lacks is marked, and nothing is guessed. Detection
  is unchanged.
- `ledgerlens dashboard` (#65), the first piece of the packaging: the page is
  `ledgerlens.dashboard.page`, drawn afresh at each call, and the root `app.py` only calls it. The
  command answers this computer only. CI's test jobs leave the dashboard out of their coverage total,
  and its own job holds it to 97%. What the page shows is unchanged.
- The package made fit to publish (#66), the second: the distribution is
  `rio-ledger-lens`, its page on PyPI is `docs/pypi.md`, CI's `package` job builds it and uses the
  wheel where there is no checkout (`.github/check_package.py`), and `publish.yml` uploads it by hand,
  with no stored token. Nothing has been published. Detection is unchanged.
- The live demo's script (`feat/live-demo`), the third: `demo/app.py` calls `dashboard.page(demo=...)`,
  which draws no path box, reads no `.env` and asks for no note whatever key the server holds. It
  makes the default ledger, shows the eval's committed notes, and gives each visit its own review
  database. It is not hosted yet. The dashboard as it was is unchanged.

**Decided by the maintainer, still in force:**

- Week 7 is a separate ledger, `generate --realistic` from its own streams (2026-11-16).
- Merges, tags and releases wait for the maintainer's word each time.
- Review rows are keyed by ledger, not by controls (2026-10-18).
- Clearly trivial sets nothing aside, and no band is promised a draw (2026-10-22).
- `validate` is inside the grader's hash, so a change to it moves the hash (`58593980...`, #33).
- The decision form has no preselected choice (2026-11-16).
- CI's coverage floors are 96 on 3.9 and 97 on 3.11 and 3.12: raised once the total is
  well clear, never lowered to get a change through (2026-11-24). They leave out the dashboard,
  which those jobs cannot import; its own floor is in the `dashboard` job.
- A deprecation warning from any library, laid at a `ledgerlens` line in `prepare`,
  `load_labels` or `build_features`, fails CI (the trade-off chosen in #21).
- The distribution name is `rio-ledger-lens` (2026-12-23); the command and the import stay
  `ledgerlens`, a name another project's package holds on PyPI (2026-11-10).
- A hosted demo runs on synthetic data only and holds no API key (2026-12-23).
- A workpaper text over a cell's limit is cut with its length, not left to be cut silently
  (chosen while planning #34).
- `benford --by` on a column the ledger lacks is one `error:` line (2026-11-24).
- Dropping Python 3.9 (CI's 3.9 jobs run on `ubuntu-24.04`) is the maintainer's call.

**Known and left as they are:** a pull made before `entered_at_basis` says only that a time was
estimated, so its estimated entries are left out of all three keying tests until it is pulled
again; the narration system prompt still says "distinct tests"
(changing it would date the published eval silently); notes stored before #25 hold the
requested model; the CLI's own reads after its open (`narrate`, `report --db`,
`summary --db`) are still a traceback if the file fails in between; one test runs in no CI
job (`test_a_differently_cased_spelling_of_the_checkout_is_still_refused`); JET-07 still
fingerprints an entry by its whole set of accounts as one string (`jets._entry_pairs`), by
design: a re-posted entry repeats every account, so it is not read by pairs.

- **Next** — in the order the maintainer approved on 2026-12-23: a ledger loaded as an
  accounting system exports it (`docs/import-ledger.md`: what is left is the `qbo-journal` preset,
  which waits for a Journal and an Account List export from a sandbox company); then
  packaging as `rio-ledger-lens` (left: the first upload, which needs the maintainer's PyPI and
  TestPyPI accounts, and a release to upload) and the hosted demo (left: the maintainer deploys `demo/app.py`, and its link goes
  in the README); then
  the narration default moved to a current model, with a new eval run. Open beyond that, unchanged:
  week 5's model train/test split (a re-measurement under rule 10); a Benford baseline for
  a ledger's own size (the bands still depend on n above 300); a note's model and time in
  the workpaper and the MCP entry rows (the explain tool returns both); the prompt a note
  answered (a review-schema change); and the reported model on new eval rows (a row-shape
  change).

- 1859 tests on 3.9 (2 skipped) / 1880 on 3.12 (twenty-one tests need the MCP SDK, so 3.10+), ruff and mypy clean.

**Verified on the real API (2026-09-23; the injection case on 2026-09-26):** 25 narratives
cached (89% of input tokens read from cache), eval 94% pass-all over 17 cases (the seventeenth
took one request). The grader has been corrected four times since the first run, each
disclosed under "Grader notes" in the report; the first correction moved one row (88% to 94%),
the later ones none. `ANTHROPIC_API_KEY` is in `.env`
(never read it, never commit it) and in the repository secrets; the Claude GitHub App is
installed; the `ledgerlens` MCP entry in Claude Desktop's config needs re-adding (found
missing on 2026-09-25; the local review database was migrated to schema 4 and its rows
adopted on 2026-09-29, so it is ready, see rule 8). An organisation-level
key needs `ANTHROPIC_WORKSPACE_ID` as well; a workspace-scoped key does not.

## Architecture

```
                        ┌──▶ 12 journal-entry tests ──┐
ledger CSV ──▶ ingest ──┼──▶ Isolation Forest ────────┴──▶ exception queue ──▶ Claude note ──▶ reviewer ──▶ Excel workpaper
  or QuickBooks         │                                   (Streamlit)      (advisory JSON)  (append-only)
                        │                                         └───▶ MCP server (read-only) ───▶ Claude Desktop
                        └──▶ Benford analysis ──▶ reported beside the queue (its own dashboard tab, workpaper sheet, MCP tool)
```

| Module | Role |
|---|---|
| `schema.py` | column contract, the optional columns that mark a value nobody recorded (`MARK_COLUMNS`), 11 anomaly archetypes, the 5 held-out ones (`HeldOutType`), US holiday calculator |
| `coa.py` | chart of accounts for the fictional test company |
| `generate.py` | labelled synthetic GL generator; `held_out=True` adds the held-out archetypes from their own streams (`HELD_OUT_SEED` used once, after the freeze) |
| `realistic.py` | `generate_realistic_ledger`: the ordinary ledger for a seed plus multi-line activity (`RealisticActivity`, `REALISTIC_MIX`) from its own streams, all of it labelled normal, and a per-entry activity frame; `REALISTIC_SEED` was generated with once, after the freeze (2026-12-02); skipped kinds warn (`ActivitySkipped`) |
| `ingest.py` | validation + derived columns; the marks read strictly, and `known_values()`, what each line's source recorded; `entry_level()` collapses lines to entries; `ledger_digest()` / `ledger_identity()`, the review-store key (`csv:<sha256>`, or `qbo:<realm>` from a `.identity.json` sidecar) |
| `importer.py` | `import-ledger`: a mapping file (`parse_mapping`, as strict as a controls file), the rows of a CSV or a workbook (`read_rows`), and `import_rows`, which loads or counts every row, compares the export's own totals to the cent, and marks what the export does not have |
| `controls.py` | a company's approver list (JET-12) and approval limit (JET-06) from `<stem>.controls.json` beside the ledger; `DEFAULT_CONTROLS` (the synthetic company's) when there is none; a file that cannot be used is refused, never replaced |
| `jets.py` | 12 deterministic tests + severity-weighted risk score; JET-06 and JET-12 read a `Controls`; `coverage` / `gaps`, which tests could judge which entries and why not, for every output to print |
| `materiality.py` | `Materiality` (the overall figure given per run and never defaulted; the performance and clearly trivial shares default to 75% and 5%), the fiscal year the figures are set for (`fiscal_year_for`), whole cents (`to_cents`), and each entry's band against the figures (`bands`, `count_by_band`): beside the risk score, never in it |
| `sampling.py` | the population (one fiscal year's entries with a positive amount) and two seeded selections against a `Materiality`: monetary unit sampling (no expected misstatement) and stratified random sampling; the selection memo (`collect_memo` / `render_memo`, text / markdown / JSON) |
| `benford.py` | first-digit test, MAD (Nigrini bands) + chi-square; no band under 300 amounts (`SMALL_SAMPLE_NOTE`) |
| `features.py` | 16 engineered per-entry features for the model tier; one built from a value nobody recorded is held at the median (`unrecorded_features`) |
| `model.py` | Isolation Forest, rank-based flagging, tier comparison |
| `evaluate.py` | precision/recall, by archetype, by test, tier comparison, model lift; `attribution` (which test caught each archetype), `budget_recall_by_archetype` / `held_out_budget` (the model's budget against chance), `sweep`; `check_labels` (labels must cover exactly the ledger's entries), `check_activity` and `flags_by_activity` (the realistic activity file, read like the labels, for evaluation only) and the two caveat constants |
| `report.py` | 5-tab Excel workpaper; all the text it writes but its own fixed headings goes through `_CellText` (what a cell cannot hold shown as its code point, a text longer than a cell holds cut with its length, both counted on the Summary sheet) |
| `review.py` | append-only SQLite store keyed by ledger (`ledger_id`; schema version 4 via `PRAGMA user_version`, numbered migrations from frozen DDL): decisions and versioned narratives, enforced by triggers; `read_only()` opener; `ledgers()` / `adopt_legacy()`; `CALLER_FAULTS`, the driver's errors that are a caller's fault rather than a refused write |
| `narrate.py` | Claude narratives: structured-output JSON contract (checked again by `validate`: a field that is not text, or text the store cannot encode, refused; an evidence item's lines joined into one), cacheable system prompt, usage accounting, the model each response names (`response_model`), each note of a batch handed to the caller's `keep` as it comes back (`NoteNotKept` stops the batch) |
| `narrative_eval.py` | case selection (the one label reader), rubric grader (the citation stripped before numbers are counted), `case_prompt` with per-case `overrides`, runner with case-file and ledger provenance, report with grader notes, case-set notes and baseline |
| `ledger_context.py` | read-only query layer (summary, top exceptions, explain, search, Benford, review status), each question starting from `state()`, the loaded state as it stands with nothing missing (`LedgerNotLoaded` if a piece was taken away); opens the review DB `mode=ro`, bound to the ledger's identity; 3.9-safe |
| `mcp_server.py` | MCP registration over `ledger_context` (v2 SDK, stdio); needs 3.10+ |
| `summary.py` | one page on a scored ledger (`collect`, `render` as text / markdown / JSON); scores nothing itself; `md_code` renders ledger text as inert markdown |
| `env.py` | dependency-free `.env` loader |
| `connectors/qbo.py` | QuickBooks Online: `QboConfig` (`QBO_*`), transports (urllib, `RecordedTransport` replay, sanitizing `Recorder`), OAuth (`QboAuth`, `CallbackServer`), `QboClient` (refresh, throttling, paging), and the mapping into the ledger contract (`pull`, `PullStats`, `write_identity`); HTTP, OAuth and the callback server on the standard library, the mapping on pandas |
| `connectors/tokens.py` | QuickBooks token store: `~/.config/ledgerlens/qbo-<environment>-<realm>.json` (`$XDG_CONFIG_HOME/ledgerlens/` when set; `$LEDGERLENS_TOKEN_DIR` overrides both), mode 600, a record only for the realm its file names, refuses any path inside a git checkout; stdlib |
| `cli.py` | `generate` / `test` / `score` / `benford` / `report` / `summary` / `sample` / `narrate` / `adopt-legacy` / `eval-narratives` / `qbo-auth` / `pull-qbo` / `import-ledger` / `dashboard` |
| `dashboard/` | Streamlit dashboard: queue, note, decision form, history. `page()` in `__init__.py` draws it; what one run must remember is a `_Run`, never a module name, because a server's sessions share the module. `app.py` is the script the command has Streamlit run; the root `app.py` is the one for a checkout. `page(demo=...)` is the page open to anyone: a control added to the page that opens a file, spends money or shows another visitor's rows is not drawn there (`tests/test_demo.py`) |
| `demo/app.py` | the hosted demo, on Streamlit Community Cloud from `main`: it reads the package from the checkout, and `demo/requirements.txt` (held to `pyproject.toml` by a test) is what the host installs |

## Rules that must not be broken

1. **Never commit real data.** Synthetic + QuickBooks sandbox only. Before any push touching
   data handling:
   ```bash
   git ls-files -ci --exclude-standard                                    # must be empty (force-added ignored files)
   git ls-files -z | LC_ALL=C grep -zaiE '\.csv$|\.xlsx$|\.parquet$|\.sqlite$|\.sqlite3$|\.db$|^data/|(^|/)\.env(\..*)?$|(^|/)secrets/|qbo-(sandbox|production)-[^/]*\.json$|\.controls\.json$' | tr '\0' '\n' | grep -vx '.env.example'   # must be empty
   ```
   (NUL-separated and any case on purpose: `git ls-files` quotes and escapes a path with a
   non-ASCII byte, which a line-based grep never matches.) CI's `rule-1` job runs the same
   check. The committed eval rows under `evals/narratives/runs/`, the case file and
   `docs/narrative-eval.md` are for the generator's default ledger only: `ledgerlens
   eval-narratives`, and `run_eval` / `save_cases` beneath it, refuse to write rows, cases or
   the report for any other ledger into evals/ or docs/, however the path is spelled; every row
   written since PR #6 records the ledger's sha256 (the 2026-09-23 rows gained it in the
   offline re-grade across the injection case's addition, once each prompt had been rebuilt
   from the ledger); and a test rebuilds every
   stored prompt in every file under the runs root.
2. **Detection code never sees the labels.** Only `evaluate` joins them back. This is the only
   reason the reported metrics mean anything.
3. **The two tiers are scored separately and never blended.** They answer different questions;
   averaging them produces a number that answers neither.
4. **No model feature may encode a rule's answer.** Day-of-week is cyclical, not a weekend flag —
   otherwise the model just relearns JET-02 and tier disagreement becomes meaningless.
5. **Every flag carries a written `reason`.** A score with no explanation moves work to the
   reviewer instead of saving it.
6. **A flag is a question, not a finding.** Word all reasons and narratives accordingly; never
   assert an error or speculate about intent.
7. **A threshold is chosen against labelled data, never for roundness, and every sweep is
   recorded in `docs/tuning.md`.** Only JET-11's was chosen on the default ledger; the other
   settings are swept there and left, because that ledger cannot choose them. The approver list and approval limit (`controls.py`) are not thresholds:
   they are company facts, stated in a controls file and never tuned. Materiality
   (`sampling.py`) is neither: it is the auditor's judgement, given for each run; the overall
   figure is never defaulted (the two shares default to 75% and 5%), and none of it is tuned.
8. **The LLM never decides anything.** It explains flags and suggests evidence. A named human
   records every accept / dismiss / escalate. Decisions and narratives are append-only, enforced
   by SQLite triggers, and each decision records the narrative it was made against. The MCP
   server is therefore read-only: no tool records a decision, a read never creates the review
   database, and the connection it opens is `mode=ro`. Review rows are keyed by ledger
   identity: a store is bound to one `ledger_id` and never shows another ledger's rows; rows
   from before the key (`legacy`) are copied into a ledger only by `ledgerlens adopt-legacy`,
   and the originals stay.
9. **Eval expectations are written from the entry's own data, before any run,** and are never
   adjusted to fit a model's output. Report whatever the numbers are. Every result row carries
   the case file's sha256 and the grader's; `--regrade` never calls the API, keeps the grades
   it replaces under `metrics_history`, refuses to cross a changed file unless
   `--allow-cases-change`, and the report then says so. Any grader change goes in
   `GRADER_NOTES` with its effect on the published score; any case-set change goes in
   `CASE_SET_NOTES` with the commit that introduced it and its measured effect on the rows
   already graded, the crossing re-grade ships in that commit, and a case added by hand is
   narrated only after that commit is pushed. A case's `overrides` are part of the prompt its
   note answered, so a narrated case's override is frozen: new text means a fresh runs
   directory (or another entry's case), never a re-grade, and the eval refuses to cross it.
10. **The held-out figures are the ones measured at the freeze.** The held-out ledger is
    generated once, from the commit tagged `held-out-freeze`, with `HELD_OUT_SEED`, and nothing
    is tuned on it. Before the measurement no test generated with that seed (a conftest guard,
    removed with it). After the tag no commit touches `src/` or `app.py` until the measurement
    is merged;
    a defect found then is disclosed in `docs/limitations.md`, not fixed. A later change that
    moves the held-out figures labels the new ones "re-measured, no longer held out".
11. **The realistic figures are the ones measured at the freeze.** Nothing is generated with
    `REALISTIC_SEED` before the tag `realistic-freeze`; each of the two ledgers on it (the
    realistic one and the ordinary one) is generated once, from the tag, and nothing is tuned
    on the seed. Before the measurement no test generates with that seed (a conftest guard,
    removed with it). After the tag no commit touches `src/` or `app.py` until the measurement
    is merged, but for the version string in `src/ledgerlens/__init__.py` that the
    measurement's own pull request raises; a defect found then is disclosed in
    `docs/realistic.md`, not fixed. What is reported is registered there first. A later change
    that moves the realistic figures labels the new ones "re-measured". The measurement was
    made on 2026-12-02 from the tag (`23429c3`), and its figures are the ones published in
    `docs/realistic.md` and the README; the guard is gone, and the measured ledgers are session
    fixtures that `tests/test_realistic_measurement.py` reproduces.

## The honest framing of the results

Headline: precision 0.843, recall 0.974 over 5,085 entries. **These are partly circular** — for
eight of eleven archetypes the generator injects the anomaly using the same definition the test
looks for, so recall on those is near-tautological. The other three are not measurements either:
`benford_drift` (0.75) is all JET-12's (the injector picks the keyer at random), JET-09 catches
none of `dormant_account` (1.00 by JET-08 and JET-12), and JET-08 three of seven
`rare_account_pair` (0.86). `evaluate.attribution` counts which test caught what. (Until week 5
the caveat said "nine of eleven" and called benford_drift and rare_account_pair the honest
figures.)

Same pattern in the model tier: it is a strong re-ranker (top-25 precision 0.60, 40x lift over
random) but a weak independent detector — the "model only" segment sits at the base rate, because
these anomalies were *defined* as rule violations.

**Breaking that circularity was the single most valuable remaining task.** Week 5 measured a
held-out ledger of archetypes no rule describes, once, at the freeze, against chance, with what
is reported registered first in `docs/limitations.md` (rule 10): the model's budget held 6 of
the 43 held-out entries against 0.86 by chance, all of them token amounts, and none of the four
other archetypes (three of which exist only between entries). Quote that beside the default
figures, and do not quietly report the flattering number.

Week 7 measured a realistic ledger once, at its freeze, as registered first in
`docs/realistic.md` (rule 11): the ordinary ledger of a seed plus 2,262 entries of legitimate
multi-line activity, beside the ordinary ledger of the same seed. The rule tier's precision is
0.487 there against 0.839 on the ordinary ledger, every false flag counted; on the added activity
only JET-11 (allocations, remittances) and JET-12 (allocations, accruals, corrections,
suspense and intercompany entries) raise flags, and no cause is claimed for them; the model's
top N holds fewer anomalies at every printed cut. It carries no new anomaly type, so it
measures false positives and the tiers' agreement, not detection on multi-line books. Quote any
of it only with its caveat, in its one wording: "The realistic activity is multi-line business a
company's books hold (payroll, allocations, invoices, bills, payments, accruals, corrections,
suspense and intercompany amounts), drawn by one generator. These figures are one seed of
patterns written for this project: not real books, and no evidence about any company's."

The narrative eval has the same shape of caveat: it grades properties (grounded, specific,
non-assertive, confidence in band), not insight. A note can pass every check and still be
unhelpful. Say so wherever the number is quoted.

## Conventions

- Feature branch → PR → squash merge → tag. No direct commits to `main`.
- Tests live beside the module they cover; the session-scoped `ledger` fixture is in
  `tests/conftest.py`.
- Comments explain *why*, not *what*. Existing code sets the density — match it.
- A sort that picks one row, cuts a top-N or prints rows says how a tie breaks (a second
  key, or an index sort and then a stable `kind`). A one-key pandas sort is not stable: on any
  key but pandas 3's `str` it keeps tied rows in input order up to 16 rows and scrambles them
  from 17 (pandas 2.3 and 3.0 alike), and the order it gave tied lines differed between a Mac
  and the x86-64 Linux runners. A table that cannot reach 17 rows (the dashboard's four
  agreement counts) may rest on that.
- Run `ruff check src tests app.py demo`, `mypy` and the test suite in both venvs before every
  commit.
- `src/` has no `assert`, no `cast` and no `# type: ignore`. Where mypy cannot see that a
  value is there, test the value itself: `if df is None:` after a helper that returns a
  value or the line to print (exactly one of the two is None), or read the state through a
  typed view that is built from the live attributes, as `LedgerContext.state()` is. A
  statement that cannot be reached is not added to satisfy the checker, and neither is a
  fallback that would misbehave quietly if it ever were. A constructor that takes more than
  its fields hold says so in a `TYPE_CHECKING`-only `__init__`, and `tests/typed_callers.py`
  (checked by mypy, not collected by pytest) holds the calls a typed caller must be able to
  write. The six functions the eval's grader hashes are annotated already: do not touch
  them for typing.
- A merged PR gets one line under Current state, and its full record goes as a bullet
  appended at the end of `docs/development-log.md` (no grouping by release). At a release,
  the "On `main` since" lines move into that release's bullet in the log.
- A change someone using the tool would notice gets a line under `Unreleased` in
  `CHANGELOG.md`. A version bump renames that section to the version and the day its
  release is published (UTC), gives each line its PR's number, opens a new empty
  `Unreleased` section above it, adds the version's link and points the `Unreleased` link at
  the new tag; if the release is published on another day, the PR that records the tag
  corrects the date. The changelog quotes no detection figure.
- The Claude API is never called from a test: `tests/conftest.py` has the fake client
  (`llm` fixture) shaped like the real responses, thinking block included.
- The held-out recipes are tested on `DEV_SEEDS`. The measured ledger (`HELD_OUT_SEED`) is the
  session fixture `held_out_raw`, pinned by `HELD_OUT_LEDGER_SHA256`; `tests/test_limitations.py`
  reproduces its measurement. A test that moves those figures is a re-measurement (rule 10).
- The realistic recipes are tested on `DEV_SEEDS` too. The two measured ledgers
  (`REALISTIC_SEED`) are the session fixtures `realistic_raw` and `realistic_ordinary_raw`,
  pinned by `REALISTIC_LEDGER_SHA256` and `ORDINARY_LEDGER_SHA256`;
  `tests/test_realistic_measurement.py` reproduces the measurement and pins the README's
  figures. A test that moves those figures is a re-measurement (rule 11).
- No test touches the network: QuickBooks responses are replayed from `tests/fixtures/qbo/`
  (`RecordedTransport`), and a recording is made only with `pull-qbo --record` against a
  sandbox company, sanitized on the way to disk.
- `evals/narratives/cases.json` is tied to the generator by tests; regenerate it only if the
  generator changes, in this order: take the new `DEFAULT_LEDGER_SHA256` from the failing pin
  test (`test_ledger_digest_is_canonical_and_pins_the_default_ledger`) and set it in
  `narrative_eval.py` (until then the CLI refuses the committed case file for the changed
  ledger), then `ledgerlens eval-narratives LEDGER --select --labels LABELS --overwrite`, then
  rewrite the expectations by hand. Runs committed under the old constant can no longer be
  rebuilt from the new ledger, and nothing deletes rows, so deciding what happens to them (a
  recorded history of default digests, or retiring the directory) is part of that change.
- Eval run rows live in `evals/narratives/runs/<utc-date>-<model>/` and are committed (synthetic
  entries only). Never edit a row by hand; re-grade through the CLI so provenance is recorded.
- Prompts for eval cases are built only through `case_prompt`. A case may override a line's
  `description` (its `overrides`) and nothing else, so the ledger file stays untouched.
  `--select --overwrite` rewrites the selected cases and drops the hand-written injection
  case: re-add it by hand.
- A review-schema change is a new numbered migration step in `review.py` built from frozen
  DDL literals, never from the live constants, so the step keeps doing what it did when it
  shipped; old-schema fixtures in the tests are DDL in code, never binary files.
- Publishing waits for the maintainer's word each time, as a tag does: a version on PyPI can never
  be uploaded again. TestPyPI first (`gh workflow run publish.yml -f index=testpypi`), then PyPI from
  the release's tag. A file the package should carry is added to the lists in
  `.github/check_package.py` on purpose.
- `weekly.yml` and `claude.yml` run only from `main` (the weekly one on its schedule or by
  hand; `ci.yml` also runs on a pull request), so a change to them is checked by
  `tests/test_workflows.py` before it is pushed, and its commands are run by hand first. A
  `ledgerlens` command added to a workflow is added to that file's `COMMANDS` table.
- Text that came from a ledger, or from a ledger's controls file, is data. Where it leaves the
  machine it is made inert: the summary's markdown through `summary.md_code`, a prompt
  through the data-not-instructions rule, a refusal through `ascii` of the id it quotes, the workpaper's string cells written
  as text (openpyxl would store one beginning with `=` as a formula), and all but the workpaper's
  own fixed headings through `report._CellText` (a character a cell cannot hold shown as its code
  point in brackets, a text longer than a cell holds cut with its length, each counted on the
  Summary sheet), the CLI's own lines
  through `summary.one_line`, and in the dashboard a flag's reason and an approver's name as
  code spans (`summary.code_span`) and the note's prose with its markdown escaped (`dashboard.md`: no construct
  forms, though Streamlit still links a bare URL and redraws `->`); its tables are drawn as
  text. `summary.py` and its tests stay ASCII
  (pinned by a test), because their patterns name characters that could not be reviewed if
  written raw.
- A test that turns on a value a ledger may lack is listed in `jets._judged` with what it needs,
  and an output that prints flags or their counts prints `jets.gaps` beside them, in
  `Coverage`'s own words, which hold no ledger text. A test that did not run is never a 0.
- A caveat has one wording (`evaluate.DETECTION_CAVEAT`, `evaluate.MODEL_TIER_CAVEAT`) and is
  printed by everything that prints the number it qualifies: `test`, `score`, `summary`,
  the dashboard, the workpaper and CI's detection gate.
- `.env` holds configuration only (the API key, `QBO_*` client settings). QuickBooks tokens go
  through `connectors/tokens.py` to `~/.config/ledgerlens/` (`$XDG_CONFIG_HOME/ledgerlens/` when that is set; `$LEDGERLENS_TOKEN_DIR` overrides both), which refuses any path inside a
  git checkout.
