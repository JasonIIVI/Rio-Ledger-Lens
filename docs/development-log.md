# Development log

This file holds the full record of each change since v0.3.0: what changed, what its reviews
found, and what was left as it was. It was moved here from `CLAUDE.md` on the day of the
commit that created it, and `CLAUDE.md` keeps a summary. New bullets are appended at the end.
References inside the moved bullets to "this file", the module table or a rule number mean
`CLAUDE.md` as it was when the bullet was written.

- **v1.2.2** is #33 to #37 (#33 `fix/narrate-validate-and-save`, squash-merged 2026-11-12 as
  `7c702e0`; #34 `fix/workpaper-cell-text`, 2026-11-15, `c5ec5d3`; #35 `ci/dashboard-tests`,
  2026-11-16, `bf578e8`; #37 `fix/dashboard-store-reads`, 2026-11-17, `75e88e4`; #36 is an
  Issue, the weekly run's) and the version bump (#38 `release/v1.2.2`, 2026-11-22,
  `a1bde96`), tagged on `a1bde96` (annotated; the release published 2026-11-24 00:43 UTC)
  with release notes reviewed against the code and covering all four.
- **v1.2.1** is #21 to #30 (#21 `fix/pandas-4-warnings`, squash-merged 2026-10-25 as
  `b0434a2`; #22 `fix/display-sort-ties`, 2026-10-26, `cd00a95`; #24
  `fix/benford-small-sample`, 2026-10-30, `2b113b7`; #25 `fix/reported-model`, 2026-10-31,
  `246fbe9`; #27 `fix/dashboard-request-errors`, 2026-11-08, `dbfe89c`; #29
  `fix/ci-python-3.9-runner`, 2026-11-10, `dfda99d`; #30 `fix/dashboard-store-errors`,
  2026-11-10, `c6ce5fd`) and the version bump (#31 `release/v1.2.1`, 2026-11-11, `589c06a`),
  tagged on `589c06a` (annotated; the release published 2026-11-11 20:08 UTC) with release
  notes reviewed against the code and covering all seven.
- **v1.2.0** is #18 to #20 (#18 `fix/pandas-3.1-review-state`, squash-merged 2026-10-23 as
  `8fcee26`; #19 `week6/sampling`, 2026-10-23, `540d078`; #20 `week6/materiality-band`,
  2026-10-23, `1f11203`), tagged on `1f11203` (annotated; the release published 2026-10-24
  00:31 UTC) with release notes reviewed against the code and covering all three.
  **v1.1.0** is #12 to #15 (#15, `week5/held-out`, squash-merged 2026-10-21 as `e0a2b02`) and
  #17 (`fix/pandas-floor-and-tie-order`, squash-merged 2026-10-22 as `5c99403`), tagged on
  `5c99403` with release notes reviewed against the code.
  **v1.0.0** was PR #9 (`week4/automation-and-readme`, squash-merged 2026-10-07 as `039a3ad`,
  tagged once the weekly run had opened its first Issue, #10; release notes reviewed against
  the code). **v0.4.0** was PR #7 (2026-09-29; v0.3.1 was PR #5 on 2026-09-25; v0.3.0 was PR #2
  on 2026-09-23). Weeks 1–4 complete; weeks 1–3 were: narratives, review loop, dashboard
  integration, MCP server, narrative eval, `@claude` workflow. Week 5 is three PRs: ledger
  validation (PR #12, squash-merged 2026-10-13 as `8bd6c0f`), settable controls for JET-12
  and JET-06 (PR #14, 2026-10-18, `ec2d73f`), and a held-out ledger of archetypes no rule
  describes (PR #15, 2026-10-21, `e0a2b02`).
- **Review follow-up on `main`** (PR #4, 2026-09-24) — the first `@claude` review's findings:
  narratives are versioned and each decision records the note it saw (`narrative_id`);
  append-only is enforced by SQLite triggers; the MCP path opens the review database read-only;
  a data-not-instructions rule in the system prompt; `cases_sha256` on every eval row, with
  `--regrade` refusing to cross a changed case file; an explicit citation allowlist in the
  grader (replaced by stripping the citation in the second follow-up); grader notes and the "always medium" baseline in the report; run rows committed under
  `evals/narratives/runs/`; `fetch-depth: 0` for reviews.
- **Second follow-up (PR #5, 2026-09-24)** — the second review's findings: `BEFORE INSERT`
  guards close the `REPLACE INTO` route around the triggers; the dashboard records the note it
  rendered and refuses if it changed before the submit; `narrative_seen_by_reviewer` in the
  workpaper, `narrative_history` / `narrative_superseded` over MCP; `--regrade` can never call
  the API and never deletes rows; `grader_sha256` and `metrics_history` on every row; the
  AU-C 240 citation is stripped before counting numbers instead of a bare "240" being allowed.
- **Pre-QuickBooks hardening (PR #6, 2026-09-25)** — the review database carries a schema
  version (`PRAGMA user_version`; numbered migration steps built from frozen DDL; newer,
  foreign or damaged files refused with a message; a lost append-only guard is put back by a
  read-write open and refused by a read-only one; `ledgerlens report --db` reads without
  migrating); every eval row written since records the ledger's sha256 and a re-grade records
  it on older rows once their prompt rebuilds; `run_eval`, `save_cases` and the CLI refuse any
  ledger but the generator's default for the committed eval paths (evals/ and docs/, however a
  path is spelled); a test rebuilds every stored prompt in every file under the runs root; and
  CI has a `rule-1` job that reads paths the way git prints them.
- **Week-4 hardening (PR #7, tagged v0.4.0)** — the three
  items the second review asked for before QuickBooks. The review store is keyed by ledger
  (schema version 4: `ledger_id` on both tables; the identity is `csv:<ledger sha256>` or
  `qbo:<realm id>` from a `<ledger>.identity.json` sidecar; a store is bound to one identity
  and every read and write is filtered by it; rows from before the key sit under `legacy`
  until `ledgerlens adopt-legacy LEDGER --db …` copies them into a ledger with no rows yet;
  until then `narrate` refuses unless `--ignore-legacy` and the dashboard's write buttons wait
  for adoption or an explicit "start from scratch", and the dashboard, the workpaper and
  `review_status` say what other ledgers a file holds). A hand-written injection eval case:
  a line description replaced through the case's `overrides` before the prompt is built,
  expectations committed and pushed before its one narration, the crossing re-grade in the
  same commit, `CASE_SET_NOTES` in the report (17 cases, 94%). And `connectors/tokens.py`,
  which keeps QuickBooks tokens outside any checkout with mode 600. A multi-agent review before
  the merge confirmed 29 findings (one medium: a dashboard write before `adopt-legacy` shut the
  legacy rows out for good), all fixed on the branch: the dashboard's writes wait for adoption
  or "start from scratch", a malformed sidecar is a message on every surface, the eval checks
  override lines before narrating, the token store writes only records `load()` accepts for its
  file's realm, and tests that could not fail were tightened (checked with mutants). A
  verification pass over those fixes found four more, also fixed: the start-from-scratch
  choice was keyed by ledger but not by file, a `null` override and a Unicode-digit line key
  got past the case loader, and the draft half of the per-entry keying was untested.
- **QuickBooks Online connector (PR #8, `week4/qbo-connector`, released in v1.0.0)** — `connectors/qbo.py`,
  no new dependency (HTTP, OAuth and the callback server are the standard library's; the
  mapping uses pandas): OAuth 2.0 through the token store (`ledgerlens qbo-auth`, a
  localhost callback that accepts only the expected state), a client that refreshes once on
  a 401, waits out a 429 (60 s unless `Retry-After` says otherwise) and pages queries, and a
  pure mapping (`ledgerlens pull-qbo`): journal entries from the entity with the user from
  the GL report, every other transaction rebuilt whole from the GL report, the type as
  `source` and in the entry id (a type it does not map gets `System` and is named in a
  warning), the entry time from the earliest date any of a transaction's rows gives (a time
  of day preferred within that day; the posting date only when no row gives a date),
  timestamps read by explicit formats so Python 3.9 and 3.12 agree, a date alone estimated at
  noon and flagged, an unreadable one (report or `CreateTime`) estimated, counted and warned
  about, a UTC time without `QBO_TIMEZONE` warned about on either clock, every skipped line
  and every transaction with no posting line counted in `PullStats`. It writes `data/qbo-ledger.csv` and the `qbo:<realm>` sidecar. Tests replay
  `tests/fixtures/qbo/`: `pull/` is a sanitized `pull-qbo --record` of a real sandbox
  company (Intuit's sample company, 2026-07-01..2026-09-30, recorded 2026-09-30; 116
  entries / 297 lines), and its README answers the ten questions the recording had to
  settle. Shapes the quarter lacks are reached by editing a copy of the recording in the
  test, or by a minimal report built in the test for row-level cases; no hand-shaped file
  remains in `pull/` (`auth/` stays hand-shaped: a code exchange cannot be replayed). The
  recording found three defects: the report writes `create_date` offsets as `-0700`,
  which Python 3.9 could not read (on 3.9 only, every report-built entry lost its time of
  day and 65 of 113 their keying date); Cash Expense and Sales Tax Payment fell back to
  `System` (now AP); and one transaction's rows can carry different create dates. A review
  of those commits (security, correctness and claims lenses; eleven findings confirmed by a
  skeptic, nine lower-ranked ones not verified, the real ones among them fixed too) found no
  security problem, and smaller ones all fixed: a date plus an offset read as a time of day
  (the report's colon-less form on 3.12 only; now explicit formats), a ranking that could
  prefer the posting date over a real date, warnings that miscounted, report times in UTC
  not warned about, description and user rules the one-user sandbox could not test, and
  overstated wording; a strict parser would have made an odd `CreateTime` a traceback, so
  it is now estimated and counted. A verification of those fixes found a further round,
  also fixed: a later time of day beat an earlier date (so the keying date was lost again),
  two tie-breaks, a gate stricter than its parser (now gone: the parser decides), unpadded
  leading dates, set-aside counts, and types outside the map filed as `System` in silence
  (Credit Card Payment now Bank). A last check of that round found an id that only starts
  like a date (`2026-1-12345`) winning as the keying date, a row with no type filed as
  `QBO--57` (now `UnknownType`), and test gaps; fixed, with every timestamp format pinned. Facts about Intuit's API were checked against its
  current documentation on 2026-09-30 (minor version 75; no documented `Retry-After`; the
  transaction id on the `txn_type` cell; reads are metered). A security review and a
  correctness review before the push found 16 problems (two medium: a rotated refresh token
  could be lost before it was saved, and `--out` could take over the synthetic ledger or its
  identity file however spelled); all fixed, and a check of those fixes found six more, also
  fixed: the token directory is checked before any code or refresh is spent, redirects are
  never followed, the callback server is threaded and holds both loopback addresses, a
  recording is re-scrubbed and checked on every exit, and pulled books stay in `data/`.
- **Automation and the README (PR #9 `week4/automation-and-readme`, version 1.0.0)** —
  `ledgerlens summary` (`summary.py`): one page on a ledger as text, markdown or JSON. It
  scores nothing itself (the counts are `LedgerContext`'s, the measured quality `evaluate`'s),
  keeps the tiers in separate sections, and carries each caveat as a field of the payload:
  the circularity caveat precedes any precision or recall, which appear only with labels,
  headed "rule tier only", each archetype as caught-of-n with the two measured ones first, and
  a ratio over nothing printed as "undefined". The markdown is posted in public by the weekly
  workflow, on a repository whose `claude.yml` answers a mention in an Issue, so every string
  that came from the ledger goes through `md_code` (one line, the characters a reader cannot
  see removed by the ranges in `summary._UNSEEN_RANGES`, a code span whose fence outruns any
  backticks, a pipe written as an entity, a zero-width space after every `@`); no format
  carries note text, a reviewer's name or another ledger's identity, and a decision is named
  only if it is one of the kinds this version records; `--out` inside a checkout lands only
  under `out/`, the path expanded once so the one judged is the one written; `--format json`
  prints one document and nothing else, with the caveats as fields and a `defined` flag per
  ratio. `evaluate.check_labels` refuses labels that do not cover exactly the ledger's entry
  ids, compared as the values `evaluate` joins on (`test`, `score`, `report` and `summary`
  print `refused:`; the dashboard, whose sidebar offers `data/labels.csv` for every ledger,
  sets them aside and shows the reason as text) and can show a mismatch, never that a file
  belongs; `load_labels` reads `is_anomaly` strictly. `evaluate.DETECTION_CAVEAT` and
  `MODEL_TIER_CAVEAT` are the one wording of the two caveats, printed by everything that
  prints the numbers they qualify. `LedgerContext.summary()` lists every test and every tier
  relation, zeros included, and keeps any key outside the two lists. `.github/workflows/weekly.yml` (Mondays 13:23 UTC, or
  by hand; `contents: read` and `issues: write`; no repository secret; `github.token` the only
  expression; credentials not persisted) opens an Issue labelled `weekly-run` from the
  markdown and then closes the previous one. The generator is seeded, so the Issue is a
  regression watch for the code and its dependencies, not new data.
  `tests/test_workflows.py` reads the workflow files without a YAML parser and parses every
  `ledgerlens` line in them with `build_parser()`. README final pass: a Mermaid diagram,
  `docs/demo.gif` (recorded against a copy of the review database, no API call), a "how to
  read it" column on the results and tier tables, and what the tests make of a QuickBooks
  pull; `tests/test_readme.py` and a test on the recorded fixtures compute the README's
  figures and look for them in its text. A review of the five feature commits before the
  push (security, correctness and claims lenses, every finding judged by a skeptic) kept 33
  findings, none high once judged, fixed in four commits: `--out=~/x` passed the guard and
  was written to a directory named `~` inside the checkout; the review line counted every
  decision as a part of the flagged entries, and named decision kinds straight from the
  database file; the invisible-character list missed a bidi control and the whole tag block
  (ASCII no reader sees); a refusal quoted ids raw into the dashboard's markdown and the
  terminal; ids were compared as text but joined as values; `is_anomaly` was read with
  `astype(bool)`, so a blank cell was an anomaly; the caveat was claimed to be shown wherever
  a number is while `test`, `score`, the workpaper and CI's gate printed bare figures; three
  statements about "every format" were false for JSON; the Issue step's shell had no test
  that ran it (it now runs against a stand-in `gh`); the Mermaid diagram drew Benford into
  the queue; the README said running the weekly workflow by hand re-enables it (it is
  enabled from the Actions tab); and the first GIF carried the recorder's own labels. A
  verification pass over those four commits (four verifiers, one per commit, and a critic
  over the 33 findings) found 44 more, four of them medium: the Issue-step tests' stand-in
  `gh` logged `"$*"`, so an unquoted `--title $title` passed; the workpaper stored a cell
  beginning with `=` as a live formula; the dashboard still drew a flag's reason as markdown
  (an image fetched on load from a `created_by`); and `detection.defined` was pinned by no
  test with nothing flagged. All 44 fixed in eight commits (`--out ./~/x` kept literal; the
  eval guard judging the path it writes, from any directory; every ledger load one `error:`
  line; `ascii` for quoted ids; data rows not file lines; a clear message when the model
  cannot be fitted; the dashboard's reasons and notes escaped and its cache keyed on what
  the files are; the unseen list completed and the whitespace a removal leaves collapsed;
  the workpaper's cells as text; a shell-faithful extractor and a stand-in that records
  argv; the CI gate run rather than grepped; both ASCII diagrams redrawn; the README's
  prose figures pinned), each with a test that failed first or a mutant it kills. A
  verification of those eight (four verifiers, a critic) found 29 more, none medium, also
  fixed: the ascii cut by escaped length, the model-fit message on every surface, the
  sidecar in the dashboard's cache key, reasons drawn as code spans (escaped prose still
  gets a bare URL linked and `->` redrawn: checked in a browser), table cells through
  one_line, identifiers unwrapped in the workpaper, the extractor's target rule, the
  stand-in's NUL-separated record, and tests that could not fail. The PR's first CI run
  then failed on Linux, on the README's model-tier figures: the entry's account (what
  `amount_z_in_account` is measured against) came from a one-key sort of its lines by
  amount, nearly every entry the generator makes is two lines of equal amount, and a
  one-key pandas sort is not stable, so which line came first differed between a Mac and
  the x86-64 runners (most likely numpy's vectorised sort there: the runners' own 3.9 and
  3.12 jobs disagreed as well). The account is now the first of the largest lines
  (`line_no` breaks the tie), `model_lift` gives a tie at its cut to the lower entry id,
  and the figures moved once (top-25 precision 0.60, 40x lift, read as re-ranking against
  the same labels). A review of that fix found JET-07 and JET-09 leaving a same-day tie to
  the sort (JET-07 could flag the original of a same-day re-post instead of the re-post);
  on one day the entry keyed first now stands, then the lower id. `docs/demo.gif` predates
  the fix: the model scores in its queue are the old ones.
- **Ledger validation (week 5, PR #12, `8bd6c0f`)** — `ingest.prepare` refuses a
  cell no test can read before converting anything: blank or whitespace-only in a column a
  test keys on (`entry_id`, `line_no`, both dates, `fiscal_year`, `period`, `account_code`,
  `account_type`, `source`, `created_by`), a date that does not parse or carries a time
  zone offset, a whole-number column that is not whole, an amount that is not a finite
  number. One `SchemaError` names every such column with its count and first data row, the
  cell quoted through `ingest.quote` (the one quoting rule, re-exported as
  `evaluate._example`). Before, a blank account code was a TypeError in
  `jets._entry_pairs` on six commands, the dashboard and the MCP server; a blank entered
  time a TypeError inside the load; a blank entry id dropped its line, so the entry looked
  unbalanced; `abc` or `1,234.00` in an amount became 0.00 and `inf` was taken as one; a
  line number of 1.5 became 1. A blank account name, description or amount (0.00) is still
  allowed. Only an empty field is missing (`load_csv` and `load_labels` read with
  `keep_default_na=False`): pandas' default list had made a user called `NA` blank and
  Excel's `#N/A` in an amount 0.00. So a ledger whose text cells hold such a word (a
  description "N/A") now has another `csv:` identity than under v1.0.0, and its earlier
  review rows show as another ledger's; "NA" in an amount must be written blank or 0. A
  date written as a number, or as digits in a text column (one cell of another kind makes a
  CSV column text; text is counted as written, so a leading zero is a digit), is read by its
  digits (8, 12 or 14: `%Y%m%d`, plus `%H%M`, plus `%S`) and any other count refused, never
  guessed (read as a number it was nanoseconds since 1970; left to pandas as text, six-digit
  YYMMDD was read as DDMMYY); `today`
  and `now` are refused, not read as the clock. Every date column is read in one format, its
  first text cell's: pandas' own guess where it makes one (so a ledger pandas reads reads as
  before), and where it makes none (a two-digit year such as 02/01/24 or 02-Jan-24, an
  afternoon time or 12 AM, which pandas tries on a 24-hour clock), the guess with the AM or PM
  set aside and the year widened, named back as written (`_format_of`). A month or weekday in
  capitals (Oracle's 02-JAN-24, SAS's 02JAN2024) is guessed as Jan or Mon would be; May is
  `%b` and `%B` alike, so a month-named column with May first is read with `%b` where that
  reads more of it; " at " in lower case and the h of a 24-hour 09h15 between date and time
  are allowed (as written: `AT`, `9h15 AM`, or `09h15` after a two-digit year are not). A column
  padded to a fixed width whose cells differ in width, and a two-digit-year column that
  mixes spellings, are refused as in more than one format. am, pm, a.m., p.m.,
  "a. m." and a or p alone are first written AM or PM: pandas wrote a lower-case or dotted one
  into its format as text beside a 24-hour clock ("2:05 pm" read as 02:05 after "12:30 pm" in
  row 1), and pandas 2 took the M of "P.M." for a zone. A column no format can be taken from,
  or whose format would keep a word of the cell as text (pandas 2's `%H:%M:%S ET`, a weekday
  row 1's date contradicts, `2nd`), is refused rather than read cell by cell: pandas read such a
  column with dateutil, a day of 12 or under as the month wherever it could, a bare time as
  the day the ledger was read and "Jan 2024" as the first. Below row 1 pandas reads a weekday
  without checking it against the date, which is read as written. A cell in another format than the
  column's is named against the row the format came from, with the format, and a column that
  reads day first throughout is told so. A day-first ledger whose days are all 12 or under
  cannot be told from a month-first one, nor a two-digit year written first (24-01-02,
  24-JAN-02) from a day: write YYYY-MM-DD. A zone is found before pandas sees it, on text (`Z`, a name such as
  `UTC` or `EST`, `+05:30`, `-0700`, an hour alone, `UTC+1`; after an AM or PM too, and before
  a year as Java writes one) and on datetime objects; a weekday or `HRS` after the time is not
  a zone, and any other word of three to five letters there is refused as one rather than
  dropped. A name written another way (`ET`, `EST.`, `Mon EST`, `, EST`) pandas keeps as text
  in its format, so the column is refused as having no format, alike on both pandas versions
  (pandas 2 had dropped the name and loaded the time, pandas 3 refused it; `HRS` likewise),
  and such a cell below one read in the column's format is in another format (pandas 2) or
  not a readable date (pandas 3). pandas 2
  read the machine's own zone name, and once raised an AttributeError on one (now caught too);
  any zone pandas reads that none of these sees is one "mixes times" problem. pandas' warnings
  from the parse are not passed on. A review of this work (two reviewers) found eleven
  problems, a verification of those fixes ten more (one a regression CI in UTC could not see:
  an AttributeError on the machine's own zone name), a re-check of that under five machine
  zones five more, a verification of that fix seven more (four caused by it), and a
  verification of that one, which re-ran a hundred date spellings, ten more: the per-cell
  reading those fixes had kept was itself the fault, so it is gone. A verification of the
  one-format reading found no value read wrong in 100,960 loads and nine more: ledgers it
  refused that earlier commits read (months in capitals, May first, a space after PM), and
  its speed. Read from a CSV of 500,000 rows it is as fast as `e19d210` or faster on 3.12;
  on 3.9 ISO and m/d/yy dates read as fast, and digits held as text and AM/PM times about a
  tenth slower (2.5 to 2.6 s against 2.3 to 2.4 s; digit text in memory on 3.12 too), the
  price of reading them. A last check of that
  round found one regression of it, fixed: a column whose first time read " AM" refused rows
  below written `2:05PM` or `2:05 p.m.`. A QuickBooks pull goes
  through the same check (a user or an account number of spaces is counted as unknown,
  not a refused pull). The dashboard shows
  the reason as text (it quotes a cell) and catches an unreadable path too; the MCP server
  turns any `OSError` or `ValueError` into a tool error and logs its traceback first;
  `test --only` refuses an id it does not know in one line and runs a repeated one once.
  `evaluate.precision_by_test` heads its count `entries_flagged` (it counts entries, beside
  `test`'s count of flags). The workpaper, the methodology and the README now say the rule score sums the
  flags (JET-09 and JET-11 judge lines, so one entry of the default ledger scores 4.0 for a
  single JET-11), and that `--contamination` does not move the 0-1 score (the min-max
  rescale cancels sklearn's offset); the JET-11 tuning table is per entry. The narration
  system prompt still says "distinct tests": the grader's hash does not cover it, so a
  change would date the published eval silently (recorded for `docs/limitations.md`).
- **Short generator ranges (`fix/generate-short-range`)** — `generate --start 2024-01-01
  --end 2024-01-10` was an `IndexError` from `random.choice`: every one of the eleven
  injectors drew from a day list a short range can leave empty. Each injector is now handed
  its days. A range with no Saturday or Sunday, no federal holiday on a weekday, or none of
  a month's last three days leaves that archetype out with an `ArchetypeSkipped` warning
  (a `Warning:` line from the CLI), and the other archetypes keep their counts; a range
  with no business day is refused (`ValueError`; one `error:` line, exit 2, nothing
  written), as is `--end` before `--start`. The draws for a range that holds every
  archetype are unchanged: the default ledger's two CSVs are byte-identical on 3.9 and
  3.12. Not changed: a duplicate's re-post lands one to three days after its original and
  so can fall after `end` (the default ledger's does not).
- **Settable controls (week 5, `week5/controls`)** — `controls.py`: a company's approver
  list (JET-12) and approval limit (JET-06) in `<stem>.controls.json` beside the ledger
  (`{"version": 1, "manual_entry_approvers": [...], "approval_limit": 10000}`); no file is
  `DEFAULT_CONTROLS`, the synthetic company's (`controller`, `mchen`; $10,000), tied by a
  test to the generator's constants, which `jets.py` no longer imports. A file that cannot be
  used is refused, never replaced by the defaults, every problem named in one
  `ControlsError` (a `ValueError`): not JSON, a duplicate key, NaN or Infinity, an unknown or
  missing key, a version other than the integer 1, approvers that are not a non-empty list
  of distinct strings, or one that is empty, holds a comma, is over 64 characters or is not
  one line of visible text by `summary.one_line`'s test; a limit that is not a number, not
  above 0, not whole cents, or has more digits than a float keeps. Approvers are kept
  sorted, so the defaults restated render "(controller, mchen)" and "$10,000" byte for byte
  (the committed prompts still rebuild). `jets.run_all(..., controls=)`; read by test, score,
  report, summary, narrate and eval-narratives (one `error: cannot use the controls file`
  line), by `LedgerContext` for a ledger given by path (so the MCP server), and by the
  dashboard (cache key covers the file; the MCP server reads it at its first load). test,
  score, report, narrate and eval-narratives print "Controls from ..." first when a file was
  used (summary names it on the page); the summary (a `controls` block; `CONTROLS_NOTE`, `DEFAULT_CONTROLS_NOTE`, and
  `SEEDED_NOTE` only for the default ledger under the defaults), the workpaper (Summary rows,
  a Methodology block), the dashboard's sidebar and the MCP summary name them.
  `eval-narratives` refuses other controls on the default ledger in every mode. `pull-qbo`
  says when no controls file sits beside the pull; `generate` says when one already sits
  beside the ledger it writes. `*.controls.json` is gitignored and in rule 1's pattern
  (real approvers are real people). A review (correctness and security, claims, test
  strength) found no high: fixed were inputs that escaped as a traceback or hung (deep
  nesting, huge exponents and digit strings, a FIFO), so a file is now read only if it is a
  regular file of at most 64 KiB, numbers of over 40 characters and NaN or Infinity are named
  against the key holding them, every problem (duplicate keys included) is named in one
  message, at most 50 approvers, a limit below $1 trillion; a leading `~` in a ledger path
  (pandas expands it) is expanded for the controls and identity files too, and by `pull-qbo
  --out`, so the guard judges the path written; a failed `LedgerContext.load` keeps no identity
  or controls; a link to nothing keys the dashboard's cache apart from no file; and claims
  (only JET-11's threshold was swept; 12 of the 17 committed prompts quote the defaults).
  A verification of those fixes found a medium (`pull-qbo --out ./~/x.csv`: a Path drops the
  `./`, and pandas then expanded the `~`; the path is now made absolute too) and two
  regressions of them (Decimal arithmetic rounds to 28 digits, so 10000.000…001 passed as
  whole cents and 1e-1000030 as a $0 limit: now compared with `quantize`; a NaN inside a
  list printed an object's address), plus a value nested near the decoder's limit that
  crashed the message (containers now shown through `reprlib`, two levels), a link loop keyed
  like no file in the dashboard's cache, the Controls line split at a space (now one line,
  as the Ledger line is), and the identity sidecar's own FIFO, depth and dangling-link
  defects (on `main` before this branch; it is now read as the controls file is).
  Names are compared as written (no Unicode normalisation; a ledger name with stray spaces
  cannot be listed): documented. Review rows are keyed by ledger, not controls, so after a
  controls change a decided entry stays out of the queue whatever it is now flagged for; the
  maintainer decided on 2026-10-18 to keep that documented rather than record the controls on
  each row (a schema change).
- **Breaking the circularity (week 5, `week5/held-out`, before the freeze)** — four steps.
  - **Attribution.** `evaluate.attribution` counts which test caught each archetype: eight
    are caught wholly by the test written for them, and `benford_drift`, `dormant_account` and
    `rare_account_pair` mostly by others (`NOT_DEFINITIONAL`, replacing
    `NON_CIRCULAR_ARCHETYPES`). The caveat says "eight of eleven"; the README carries the
    table and three corrected bullets; `test --labels` prints it; the summary reads those
    three as "not definitional" (was "measured").
  - **The held-out ledger.** `schema.HeldOutType` (five archetypes, 43 entries,
    `generate.HELD_OUT_MIX`), injected only by `generate_ledger(held_out=True)` /
    `generate --held-out` (`heldout-ledger.csv`, never `ledger.csv`), from their own streams and
    numbered last, so the rest of that ledger is the one the seed gives alone. Each is built
    to be rule-silent (JET-01 to 06, 10 and 12 by construction; JET-07, 08, 09 and 11 read the
    population), and the tests check it on four development seeds (no flag on a held-out
    entry, no other entry's (entry, test) flag counts moved); on other seeds the held-out lines
    can move another entry's JET-11 flag (`docs/limitations.md`). `--held-out` without `--seed` uses
    `HELD_OUT_SEED`; until the measurement `tests/conftest.py` failed any test that generated
    with it (removed in the measurement's commit).
  - **The surfaces.** `evaluate.budget_recall_by_archetype` and `held_out_budget` (the
    model's budget against chance, n x B / P), printed by `score --labels` and on the
    dashboard's tier tab; the summary reads held-out rows as "held out" with `HELD_OUT_NOTE`;
    `DEFAULT_CONTROLS_NOTE` no longer tells a generated ledger the synthetic company's
    controls are "not its own"; `MODEL_TIER_CAVEAT` says only the held-out archetypes measure
    the model as a detector.
  - **The sweep.** `evaluate.sweep` and `docs/tuning.md`: every test with a setting swept on
    the default ledger, pinned by `tests/test_tuning.py`, no default changed (JET-08 at 5
    would catch all seven rare pairs, because four drew the same pair; JET-09 catches no
    dormant entry at any setting). `TUNING_NOTE`, the workpaper and the README no longer say
    the thresholds were tuned: only JET-11's was chosen. `docs/limitations.md` registers the
    measurement before it is made. Version 1.1.0.
  - **The review** (one reviewer, scratch clone, no held-out seed, no held-out scoring) found no
    value read wrong, crash or regression; fixed before the freeze: the caveat and
    `NOT_DEFINITIONAL` now say which test catches the three depends on the draw (JET-08
    catches all seven rare pairs on seed 101), `HELD_OUT_NOTE` no longer says "by
    construction", attribution lists held-out rows first, the seed guard moved to
    `pytest_configure` and covers `_HeldOutStreams`, the held-out line `score` prints is
    pinned whole, and four tests that could not fail were tightened; the docs say where rule
    silence rests on construction and where on seeds, and close three gaps in the
    registration (the environment and versions, no controls file, the old archetypes' total).
    A verification of those fixes (one agent) found nothing the stop rule covers; its findings
    were fixed too: the registration runs every command from a checkout of the tag with
    `PYTHONPATH` set (the venvs' editable install is another checkout's 1.0.0 code), generates
    once and records both files' sha256, and the summary lists held-out rows in
    `HeldOutType`'s order.
  - **Frozen** at `6055581` (annotated tag `held-out-freeze`; CI run by hand green, five jobs).
  - **Measured once** (2026-10-18, 21:50 UTC), as registered: generated in 3.12, both files
    hashed, `test` and `score` run on them in 3.12 and 3.9 with byte-identical output, pasted in
    `docs/limitations.md`. The rule tier caught none of the 43. The model's budget (103 of 5,138)
    held 6 of 43 against 0.86 by chance (7.0x, recall 0.14), all six token amounts: by the
    registered reading it catches `token_amount` (6 of 8) and none of the other four. The
    eleven generator archetypes on the same ledger: 74 of 77 by the rule tier. The commit after
    the tag touches only docs and tests (`git diff held-out-freeze -- src app.py` is empty): the
    measured ledger is a session fixture pinned by `HELD_OUT_LEDGER_SHA256`, and
    `tests/test_limitations.py` runs `test` and `score` on it again and compares with what was
    printed, so CI on Linux reproduces the measurement or fails. Its first Linux run reproduced
    every value but printed the tied rows of `test`'s "Recall by archetype" and "Precision by
    test" tables in another order (one-key unstable sorts in `evaluate`, in `src/`, frozen):
    disclosed in `docs/limitations.md`, and the test compared those two tables' rows regardless
    of order until the tie fix below.
- **Version floors and stable tie order (#17, `fix/pandas-floor-and-tie-order`, before the
  v1.1.0 tag)** — found after the merge.
  - **pandas 2.2.** Since #12 `ingest` imports `pandas.tseries.api.guess_datetime_format`,
    public from pandas 2.2.0 (absent in 2.0.3 and 2.1.4), and reads with
    `to_datetime(format="mixed")`, from 2.0.0, while `pyproject.toml` said `pandas>=1.5`: an
    install pip accepted with pandas 1.5 to 2.1 failed at the start of every command. Found by
    the release notes' claims review. `pyproject.toml` says `pandas>=2.2`, and
    `tests/test_version.py` pins it.
  - **Streamlit 1.49.** `app.py` has given `st.dataframe` `width="stretch"` since #1, which
    Streamlit takes from 1.49.0 (1.48.0's `width` is an int or None), while the `app` extra
    said `streamlit>=1.30`. Found by this branch's review. The extra says `streamlit>=1.49`,
    pinned beside the pandas floor.
  - **Ties.** `recall_by_archetype` breaks a tie on recall by name, and `precision_by_test` a
    tie on precision by test id: the order the Mac printed the measurement in (pandas' default
    sort kept tied rows in order there in a table of up to 16 rows and could scramble them in
    a longer one; on CI's Linux runners it scrambled the 16-row recall table too, and on 3.9
    the 12-row precision table). Two keys go through a stable lexsort, so the order no longer
    depends on the platform's sort, and `tests/test_limitations.py` compares the whole of
    `test`'s output again. No value moves. The other tables that only display rows
    (Benford by MAD, review counts, mean model score by archetype) left a tie to a one-key
    sort until the display-sort bullet below.
- **pandas 3.1 (`fix/pandas-3.1-review-state`)** — pandas 3.1.0 (2026-10-22) keeps a nullable
  integer's dtype through `Series.map` (GH 63903). In `review.review_state` the note shown is
  `Int64`, so in a store with decisions and no note a lookup found nothing, came back `Int64`,
  and `fillna("")` raised a TypeError: the workpaper (`report --db`), `summary` and the MCP
  server's entry rows (`LedgerContext._attach_review`) crashed for such a store, and an empty
  store's note columns turned `Int64`. Found by CI's 3.11 and 3.12 jobs on another branch, the
  day 3.1.0 was released. The lookups now go
  through an object copy, and the two time columns are filled as objects (filling a float64
  column with "" warns in 3.1 and is to raise in pandas 4). Probed on five stores,
  `review_state` gives what it gave before under 2.3 and 3.0.6, and under 3.1.0 what it gives
  under 3.0.6, dtypes included. pandas 3.1 also warned of pandas 4 changes in `ingest.py` (a
  `fillna("")` on a float column, `dt.dayofweek`) and `features.py` (`dt.dayofweek`); nothing
  failed, and they were fixed after v1.2.0 (the pandas 4 bullet below).
- **Materiality and sampling (week 6, PR 1, `week6/sampling`)** — `sampling.py` and
  `ledgerlens sample`. Materiality comes from the command line only (`--materiality`; the
  `--performance` and `--trivial` shares default to 0.75 and 0.05, below 1, to at most six
  places, each figure rounded down to the cent and refused under a cent), every problem named
  at once; numbers built by numpy are read by their value (a float32 by its own text). The
  population is one fiscal year (`--fiscal-year`, needed when the ledger spans several; a
  QuickBooks pull's year is the posting date's calendar year): its entries with a positive
  amount, lines in `line_no` order first; entries of no amount and of a negative one are
  counted apart.
  Monetary unit sampling: R = -ln(1 - confidence) (no expected misstatement; tolerable
  misstatement = performance), n = ceil(book value x R / performance), interval exact
  (`Fraction`), a seeded start, each entry's units counted from its bounds in one pass (no cap
  on n; every entry of the interval or more is certain, and the memo names the whole cent from
  which that holds). Stratified: everything at or above performance in full, a seeded draw of
  `--size` from everything below it in bands of near-equal value, shared by largest remainder.
  Clearly trivial sets nothing aside (the plan had it set aside: on the default ledger that was
  $2.97M, 61% of the book value), and no band is promised a draw; the maintainer accepted both
  changes on 2026-10-22. Only `random.Random(seed).random()` is drawn, so a seed gives
  one selection on every Python; the default ledger's FY2025 selections are pinned by id. The
  memo states every figure, the seed (drawn and stated when not given) and what the population
  leaves out; ledger text through `md_code` / `one_line`; `--out` through the summary's guard,
  now shared (`_checked_out`). `--size`, `--strata`, `--seed` and `--fiscal-year` are checked
  before the ledger is read, each refusal one `error:` line. It reads no flag, model score,
  controls file or label. One review (no value read wrong; one high: numpy floats crashed
  `Materiality`; mediums: the units-versus-entries refusal and its false reason, negative
  entries counted as of no amount, a two-year population against one materiality), all fixed.
  A verification of those fixes found a crash (`--seed=+-5`, a superscript or circled digit
  passed `isdigit` and int() raised; argparse had refused them before) and test gaps (seven
  of eight mutants survived, among them `certain_from` rounded to the nearest cent), fixed
  with a float32 read by its own text, a text `fiscal_year` column and a missing description.
- **Materiality band (week 6, PR 2, `week6/materiality-band`)** — `materiality.py` holds
  `Materiality`, its parsers and `SamplingError` (moved from `sampling.py`, which lends them
  back out; the module imports nothing from `summary`, so `summary`, `report` and the
  dashboard reach it without a cycle), `to_cents` and `fiscal_year_for` (the population's own
  rounding and year check, factored out and called by it), and `band_of_cents` / `bands` /
  `count_by_band`: material, above performance, below performance (at or above each figure),
  clearly trivial (at or below it), no amount, negative, other year. `test`, `summary` and
  `report` take `--materiality`, `--performance`, `--trivial` and `--fiscal-year` as `sample`
  does (one `_add_materiality_arguments`); a share or a year without the figure, or an
  unusable figure, is refused before the ledger is read, a multi-year ledger without the year
  after it, in `fiscal_year_for`'s words. The band goes beside the risk score, never into it
  (rule 3): after each top entry's amount and in `test --out`'s csv; on each summary entry,
  with a block of the figures and the flagged entries by band (its notes first); right after
  the amount on the Exceptions sheet, with the figures on the Summary sheet and a Methodology
  section. Without the flag every output is byte for byte what it was, apart from the version
  string the summary's markdown and JSON print. The dashboard takes the
  figure in its sidebar (a year choice for a multi-year ledger), adds the column, a band
  filter and a fourth metric; an unusable figure is said as text. One wording each:
  `materiality.BAND_NOTE` and `FISCAL_YEAR_NOTE` (the selection memo gained the latter).
  Version 1.2.0.
- **pandas 4 warnings (`fix/pandas-4-warnings`, after v1.2.0)** — pandas 3.1.0 (installed by
  CI's 3.11 and 3.12 jobs; the venvs' 2.3.3 and 3.0.6 print nothing) laid three
  `Pandas4Warning`s at our lines. `Series.dt.dayofweek` is deprecated: `entered_dow`
  (`ingest.prepare`, the weekday JET-02 reads) and `dow_sin` / `dow_cos`
  (`features.build_features`, a model feature) now come through `day_of_week`, the same
  property under its name since pandas 1.2. `load_labels` read `anomaly_type` by its cells, so
  a labels file with every type blank came back float64 (`na_values=[""]` makes a blank
  missing) and `fillna("")` on it is to raise in pandas 4: the column is now read as text like
  `entry_id` and `is_anomaly`. A blank is "" and a type is the text written; read by its
  cells, a type that looked like a number, a boolean or an infinity had been converted (`007`
  to 7, a `7` beside a blank to 7.0, `FALSE` to False, `Infinity` to inf), and the generator's
  archetype names are words, so no labels file the project has written reads differently. The
  `string` dtype is as before, and the `astype("string")` after the fill is gone. No value
  moved: on the default ledger the weekday columns, the feature matrix, the rule flags and the
  model scores are bit for bit the previous code's under pandas 2.3.3, 3.0.6 and 3.1.0, `test`
  and `score` print the same bytes, and `load_labels` gives the same frames and dtypes for the
  default labels and an all-blank copy. Tests pin `entered_dow` to `datetime.weekday` (the
  weekend test compared only `is_weekend` with `entered_dow`, so a day-of-year mutant passed
  it), `dow_sin` / `dow_cos` to the weekday on the unit circle, and a type that looks like a
  number, a boolean or an infinity to the text written (it fails on the previous code), and
  `test_prepare_labels_and_features_raise_no_pandas_deprecation` fails on any deprecation
  warning, pandas' or another library's, laid at a `ledgerlens` line in `prepare`,
  `load_labels` or `build_features`: under 3.1.0 it failed on `1f11203` with the three and
  passes now, and under 2.3.3 and 3.0.6 it passes on both. CI installs the newest pandas, so a
  new deprecation in those three paths fails that test there instead of printing a warning (a
  pandas or numpy release can now fail CI over a warning: the trade-off chosen). pandas 3.1.0
  was run from a `pip --target` folder in the scratchpad put ahead of the 3.12 venv on
  `PYTHONPATH`, neither venv changed, and the whole suite passes under it; the only warnings
  left are Streamlit's own, from its package. A
  review (one reviewer on a scratch clone: 22 hand-written label files under the three pandas
  versions from both trees, every reader of labels downstream, the pandas source for the
  accessor, the new test under each version) found no value read wrong on any labels file the
  project writes, no crash and no regression, and three claims corrected before the push: the
  accessor's name dates from pandas 1.2, not 1.1; the converted spellings above had been
  called "as before"; the release date needed its clock. Version unchanged (1.2.0).
- **Display-only sort ties (`fix/display-sort-ties`, after v1.2.0)** — the three tables that
  only display rows and still left a tie to a one-key sort (the #17 bullet above) have a second
  key through pandas' stable lexsort: `benford.segmented_benford` by MAD then `label`,
  `evaluate.score_by_archetype` by mean score then `anomaly_type`, `ReviewStore.summary` by
  count then `decision` (text by then). Measured here on pandas 2.3.3 and 3.0.6: a one-key
  sort on any key but pandas 3's `str` (numbers, object text, categories) keeps tied rows in
  input order up to 16 rows and scrambles them from 17 (the Linux runners scrambled 16 in
  #17; pandas 3's `str` keys stay in order at any size), and a two-key sort keeps them at any
  size (checked at 20 and 5,085 tied rows). Two cuts that sorted on two keys with no third
  now say how their tie breaks, as the context layer's cuts did: `jets.score_entries` (risk
  score, amount, then `entry_id`; `test` prints its top, and the default ledger ties at the
  tenth row: `JE-2024-005006`, `JE-2024-005009` and `JE-2025-005002` at 4.0 and $75,000.00)
  and the workpaper's re-sort of the Exceptions sheet by risk and model score
  (then `entry_id`). The entries' order could not change: `entry_level` hands the sort its
  rows in id order and the stable sort kept them, so the tenth row was the lower id on every
  platform; the sheet's ties kept the entries' amount order and now go by id, and the default
  workpaper has none. On the default ledger every output is byte for byte what it was: `test`
  (the top ten, `--top 25` and `--out`'s csv of 5,085 rows), `benford --by` account, user and
  source, `score --labels`, `summary --db` and `report` (every sheet, cell for cell, with and
  without the model) on a copy of the review database, and the context layer's
  `review_status` and `benford`; the one tie among them, accounts 1510 and 6800 at MAD
  0.007229 in the 17-row account table, already stood in label order on this Mac, and the
  copy held no decision, so the review table was empty there. One test per sort: twenty tied
  rows in the tie-break order, which is also the order `groupby` hands the sort, plus one row
  `groupby` puts last that the first key puts first; each of the three fails on `b0434a2`
  under 2.3.3 and 3.0.6, passes under both and 3.1.0, and fails again with no sort, with the
  second key dropped, or with it turned round; the sheet's fails on `b0434a2` (ties kept
  amount order) and the entries' only when its key is turned round (the order was already
  the id's). A review (one reviewer on a scratch clone: the threshold on five key dtypes,
  sixty sort sites, the outputs re-run, the tests under a sort-removed mutant) found the two
  unstated cuts, the 17 rows miscounted as 18, the `str` caveat, the tests passing with no
  sort, and the empty review table; all fixed before the push, and its reading of the
  entries' cut as platform-dependent corrected to the above. Version unchanged (1.2.0).
- **Benford's floor (`fix/benford-small-sample`, after v1.2.0)** — `benford_test` gave a
  Nigrini band for any n of 1 or more ("insufficient data" only at 0). Only the CLI warned
  under 300, and it printed the band on the next line. The dashboard's Conformity metric,
  the context layer and the MCP tool showed it with no warning. The recorded sandbox pull's
  297 amounts read "nonconformity" (MAD 0.0278). Under `MIN_SAMPLE` amounts (zeros not
  counted; one flag, `sufficient_sample`, drives the band and every note) the band is now
  "insufficient data", with MAD and chi-square still computed. `benford.SMALL_SAMPLE_NOTE`
  is the one wording, ahead of the figures whenever a test falls short: the CLI's
  population line and once before a segment table, an `st.warning` before the dashboard's
  metrics, and the first key (`small_sample`) of the context layer's result, which the MCP
  tool returns; the workpaper's Methodology section states it, and so does the MCP tool's
  description. Segments are still kept by their rows (`min_n`), so a kept one can be short,
  and the CLI's "had at least N entries" now says rows. On the default ledger every Benford
  output at the default settings is byte for byte what it was, and the workpaper cell for
  cell apart from the two Methodology lines it adds (the rows after them move down two). What
  changes there is a segment kept by a
  lowered `min_n`: at 16 to 299 (and over MCP, whose floor is 50) account 6200's 299
  amounts no longer read "marginal conformity", and below 16 the accounts with fewer rows
  lose "nonconformity" as `min_n` reaches them (6900 at 15, seven of them at 1). 300 is Nigrini's minimum, not a calibration: drawn from the law
  itself, 297 and 300 amounts both read "nonconformity" about a third of the time, 1,000
  almost never (`docs/tuning.md`'s table, each size seeded, recomputed by
  `tests/test_tuning.py`). No baseline for a ledger's own n is built. A review (one
  reviewer, scratch clone) found no value read wrong, crash or regression; fixed before the
  push: the docs had called the floor justified, the context layer put the note after the
  figures, "the one changed reading" missed `--min-n` 15 and below, the mixed and the
  all-sufficient segment tables were untested (four surviving mutants), and two figures were
  unpinned. A verification of those fixes (one agent) found no regression and four lows, also
  fixed: the smaller accounts change one by one as `min_n` falls (the sentence had all seven
  at 15), the chi-square aside now names its rule, the population's keys are pinned whole,
  and the note's first place is pinned at the MCP layer. The note still says the test is not
  meaningful below 300, which is true; it does not say 300 is enough, and `docs/tuning.md`
  says it is not. Version unchanged (1.2.0).
- **The model a note records (`fix/reported-model`, after v1.2.0)** — a saved note's `model`
  was the id the request named (`DEFAULT_MODEL` or `--model`): `narrate` stored
  `NarrationResult.model` and the dashboard `narrator.model`, so a note written by the dated
  snapshot an alias resolves to was filed under the alias. `narrate.response_model` reads the
  response's own `model`; `Narrator.write_note` returns the note and it; `narrate` (through
  `NarrationResult.models`, `model` staying the request) and the dashboard's write button store
  it. A response that names no model, or one that is not text, or is not one line of visible
  text by `controls._visible` (the test an approver's name is held to: `str.isprintable()` and
  `summary.one_line`'s test, so no surrounding or doubled whitespace, control, unassigned or
  format character, or filler drawn blank), or is over `MAX_MODEL_LENGTH` (100) characters, is
  refused (`NarrativeError`, the value quoted through `ascii`): that entry fails and the batch
  goes on, the dashboard shows an error (through `md`, since `st.error` draws markdown and the
  message can quote the response, so no markdown construct forms; a bare URL is still linked,
  as in the note's prose), nothing is stored, and the batch's usage line still counts the
  request. It is never filed under the request,
  which would be the claim removed. The API's schema requires `model` and the SDK types it a str
  (anthropic 0.125.0 and 1.8.0), but the client `Narrator` builds does not check a response
  against its types (the SDK's strict validation is off by default), so a missing, null or
  non-text value reaches the check as sent. `NarrationResult.describe()` prints
  the old line byte for byte when every response named the model requested, and otherwise the
  request and each reported model with its count, by name. `narrate_one` does not read the
  model, so the eval is unchanged: its rows record the model requested (what the runs directory
  and `--regrade` key on), and the grader hash, the committed rows and `cases.json` do not move.
  No schema change, so notes stored earlier keep the model requested and nothing in a row says
  which it holds: its `generated_at` does only against when the program writing to the store
  gained this change, which nothing records (`docs/limitations.md`). The dashboard shows a
  note's model in its caption, and the MCP server's `ledgerlens_explain_entry` returns it with
  `generated_at` for the latest note and every earlier version (the whole row); the workpaper
  and the MCP entry rows show neither. The CLI and dashboard tests fail on `2b113b7` on
  assertions; twenty mutants are killed by named tests. A review (one reviewer, scratch clone)
  found no value stored wrong, crash or regression; fixed before the push: the claim that the
  MCP tools show no model, `isprintable()` admitting a filler drawn blank or a doubled space
  (now `controls._visible`), a refusal quoting the response drawn as markdown in the dashboard
  (an image named as the model would have been fetched; `validate`'s quoted confidence took the
  same path), the reason given for refusing (the SDK does not check its types by default), the
  `generated_at` sentence, and two mutants that survived (a trailing space, `repr` for
  `ascii`). Four of the new tests (a doubled space, the filler, the blank braille cell, the
  escaped refusal) fail on the reviewed commit on assertions, the others pin mutants, and nine
  mutants of the fixes are killed by named tests. A verification of those fixes (one agent)
  found no value stored wrong, crash or regression, and five lows, fixed: the characters only
  the `isprintable()` half of `_visible` refuses (unassigned and some format characters, which
  `one_line` keeps) were untested for a model or an approver (two mutants survived), and four
  wordings (the refusal as "inert", the failing tests, the test's description, the SDK's
  default). Version unchanged (1.2.0).
- **The write button and the SDK's errors (`fix/dashboard-request-errors`, after v1.2.0)** —
  the dashboard's "Write narrative" caught only `NarrativeError`, so the SDK's request errors
  (`anthropic.APIError`: a refused key, no connection, a timeout, a rate limit, an overloaded
  API) escaped the script: Streamlit drew its traceback and stopped the run, and the decision
  form and history below the note were not drawn. (The CLI never had this: `Narrator.narrate`
  takes an exception from one entry as that entry's failure line, and a refused key on the
  first request as one `error:` line.) Now a `NarrativeError` is shown as before, and an
  `anthropic.APIError` as "The request to Claude failed, so no note was stored (Type: text)"
  through `md()`: a status error quotes the server's body. The class is looked up only once an
  exception reaches the clause (`app._sdk_errors`; none without the `llm` extra, where
  `Narrator` refuses first): the SDK reads its own settings (`ANTHROPIC_LOG`) when first
  imported, and the page loads `.env` after its imports, so loading the page must not import
  it. The SDK builds that text from the status code and the body, never the request's headers
  (read in anthropic 0.125.0, 1.8.0 and 2.3.0), so the key appears only if a server's own body
  quotes it. Nothing else is caught: a fault in our own code (building the prompt, reading the
  reply) and a reply the SDK cannot parse (a 2xx whose body is not JSON raises a
  `JSONDecodeError`) are still Streamlit's traceback, never worded as a failed request (the
  save, the flash and `st.rerun()` run after the `try`, only when a note came back). A refused
  save was a traceback too until the store-writes bullet below. Tests raise real SDK errors
  (`APIConnectionError`, a 401 whose body quotes markdown) and fail on `246fbe9` at the
  script's exception; a fault reading the reply, a refused save and a refused reply are each
  pinned as not the request failing, and so are the page loading without importing the SDK
  and the button without it. CI installs
  no Streamlit (`.[dev,llm,mcp]`), so `test_app.py` is skipped on every CI job: the
  dashboard's tests run in the two venvs only (until the dashboard-job bullet below).
  Version unchanged (1.2.0).
- **CI's 3.9 runner (`fix/ci-python-3.9-runner`, after v1.2.0)** — `ubuntu-latest` moved from
  Ubuntu 24.04 to 26.04 between #27's PR run (3 Nov, image 20261025) and its push to `main`
  (8 Nov, image 20261101), and `actions/setup-python` has no 3.9 for 26.04, so `test (3.9)`
  failed at setup before any test ran (the other four jobs passed). The test job's `runs-on`
  sends 3.9 to `ubuntu-24.04` and the others to `ubuntu-latest`, through an expression rather
  than a matrix key, so the check names do not change; `tests/test_workflows.py` pins it. It
  lasts while GitHub keeps 24.04 runners; dropping 3.9 (end of life, but the Mac's system
  Python) is the maintainer's call. Version unchanged (1.2.0).
- **The dashboard's store writes (`fix/dashboard-store-errors`, after v1.2.0)** — the
  dashboard's two writes to the review database had no handling: saving a note that came back
  (`store.save_narrative`) and "Record decision" (`store.record`). A store that refused the
  write raised a `sqlite3.Error`, Streamlit drew its traceback and stopped the page, and a
  refused save lost a note that had been requested (and paid for) without a word. A refusal is
  a read-only file, a lock held past SQLite's five-second wait (a database browser in a
  transaction: one insert by `narrate` or another tab is waited out), a file removed or
  replaced while the note was being requested (`no such table`, `file is not a database`), or a
  disk or iCloud error. (A file removed between clicks is not one: every run opens the store,
  which creates and migrates an empty file, as before.) Each write now catches the store's
  `sqlite3.Error`s and nothing else: `ProgrammingError` and `InterfaceError`, the driver's
  errors for a value it cannot bind, are re-raised first as our own fault (a reply whose
  `summary` was an object got past `narrate.validate`, which read it through `str()`, and
  reached the insert, though the request's structured-output schema asks for text, until the
  narrate bullet below). A refused
  save says the note came back but could not be stored, with the error's type and text and the
  request's usage, and the note is not drawn: a decision must point at advice on record (rule
  8), and this note is not; on a refused rewrite the stored note stays on screen and a decision
  records it. A refused decision says it was not recorded and that what was typed is kept;
  nothing that marks it done is set (the double-click guard, the flash, the draft's clearing),
  so the same submit records it on a retry. Both messages quote the error, so they go through
  `md()`, and the page goes on past them, unless its next read fails too (a file removed or
  replaced during the request: until the reads bullet below). A fault in our own code stays
  Streamlit's traceback, and so do `record`'s own `ValueError`s, with one exception found on
  the way: on Streamlit 1.50 a click lands when the reviewer's name is cleared and the button
  clicked before the rerun that disables it, and `record` refused the nameless decision as a
  traceback that stopped the page (on `main` too). The submit now refuses a missing name in
  words and keeps the draft; Streamlit 1.64 drops that click. #27's test that pinned the
  traceback on a refused save now pins the message. The tests refuse each write with an
  `OperationalError`, a plain `DatabaseError`, an `IntegrityError` and a `DataError`
  (monkeypatched) and through SQLite itself (the file made read-only after the page loaded,
  then writable again for the retry), bind an object from a reply, and check that `TypeError`,
  `ValueError`, `ProgrammingError` and `InterfaceError` are still tracebacks from either write,
  and click Record with the name just cleared; 26 mutants are killed by named tests (the name
  guard's only under Streamlit 1.50, where the click lands; building the `Decision` inside the
  `try` is equivalent). Checked in a browser on a read-only file: the message, the form and the
  draft, then the same click recording once the file was writable. Not changed: the page's
  reads (`get_narrative`, `history`, `summary`, `ledgers`) on a store that fails mid-session
  (until the reads bullet below), and the CLI's `narrate`, which saved only after the whole
  batch, so a refused save there lost
  the notes still waiting (until the narrate bullet below). CI installs no Streamlit, so these
  tests run in the two venvs only (until the dashboard-job bullet below). Version unchanged
  (1.2.0).
- **Narrate's contract and per-note save (`fix/narrate-validate-and-save`, after v1.2.1)** —
  two items the store-writes bullet left open. `narrate.validate` read `summary`,
  `why_flagged` and `suggested_control` through `str()` and kept them as they came, and every
  evidence item through `str()`. The request's structured-output schema asks for strings, but
  the reply is the text of a content block, which nothing on the client checks against that
  schema, so an object, an array, a number, a boolean or null passed under its Python spelling.
  In a text field an object, an array or an integer too large for SQLite reached the store's
  insert as a value the driver cannot bind (the integer as an `OverflowError`): a traceback,
  which in the dashboard lost the paid note with no usage line and in the CLI's `narrate` that
  note and every later one in the batch. Null or NaN in a text field was stored as NULL and
  another number or a boolean as text (`7`, `1`, `Inf`), and an evidence item of any kind as its
  Python spelling (`None`, `{'a': 'b'}`): a store written before this change may hold such rows,
  and nothing marks them. Text holding a lone surrogate (an unpaired surrogate escape is valid
  JSON) passed as well, and the insert raised `UnicodeEncodeError`, which is not a
  `sqlite3.Error`: the same traceback (found by the review; on `main` too). `validate` now
  refuses such a reply (`summary must be text, got dict`, `evidence_to_request item 2 must be
  text, got null`, `summary is not text the store can keep: it holds a lone surrogate`, which
  quotes none of the reply) like any other break of the contract: one failed entry in the CLI's
  batch, which goes on, and an error in the dashboard, whose page goes on (#30's test that
  pinned the traceback now pins the refusal). A valid reply comes out as before, except that an
  evidence item's lines (split at a carriage return or a line feed) are joined with one space:
  the store keeps the items one per line, so it read an item holding a line feed back as two
  (since the store was written; found by the review). `validate` is the schema check the
  eval's grader calls, so the grader's sha256 moved
  from `0273c171…` to `58593980…` (the maintainer chose this over a check on the storage path
  only, which would have left the eval grading such a reply `schema_valid`): the fourth
  `GRADER_NOTES` entry and an offline `--regrade` of the 2026-09-23 run ship with it (run once
  from `f366c35`'s rows under the final grader, so each row keeps one new grade); every stored
  field was already text and no evidence item held a line break, so no check moved on any row
  and the score stays at 94%, and the rule-9 test now pins that each row's grade before that
  re-grade is its grade. The CLI's `narrate` also saved only after the whole
  batch, so one refused save (a read-only file, a lock held past SQLite's five-second wait, a
  file replaced during the run, a disk or iCloud error) was a traceback that lost every paid
  note still waiting. `Narrator.narrate(..., keep=)` now hands each note to
  `keep(entry_id, note, model)` as its response comes back, before the next request; `keep`
  raising `narrate.NoteNotKept` fails that entry and stops the batch, so nothing more is
  requested (a store that refused one write will most likely refuse the next, and each request
  is paid for), and anything else it raises propagates. `NarrationResult` records `stopped_at`
  and `not_requested`; `describe()` is unchanged. The CLI's `keep` stores the note, turns a
  store refusal (`sqlite3.Error`) into `NoteNotKept` with the error's type and text, and leaves
  `review.CALLER_FAULTS` (`ProgrammingError`, `InterfaceError`; the dashboard's
  `_OUR_SQLITE_FAULTS`, moved) a traceback, as it does any other exception; the FAILED and stop
  lines print the entry id through `summary.one_line`. A stopped batch prints the usage line,
  the failure, and the entry it stopped at with the number of queued entries not requested, and
  exits 1 whatever was stored before it. When every note is stored, the output and the stored
  rows are what they were, compared with `f366c35` under a scripted client (an all-success
  batch, a run that skips, a batch with one cut-off reply); each note's `generated_at` is now its
  own save time. Not changed: `confidence`'s check (no JSON value but a string reads as high,
  medium or low through `str()`); keys a reply adds beyond the five (the review store keeps none
  of them); the dashboard's message for a refused reply, which carries no usage line, as for
  every other refused reply. 60 new test cases: 32 of the first commit's 33 new or changed ones
  fail on `f366c35` (the one that passes pins the unchanged cleaning of a valid reply), and so
  do the second's nine CLI cases; 11 of the review fixes' 15 fail on `8e7a550`, and so does
  the verification's one (the eval's own path for such a reply); the rest (the four `keep`
  cases, which need the new parameter, and the fixes' four guards) are checked by mutants: 23,
  each killed by named tests. A review (one reviewer, then a skeptic, one at a time, in a
  scratch clone) confirmed
  seven of the reviewer's eight findings and part of the eighth: the lone surrogate (medium: a
  crash, on `main` too); the CLI's save untested against a fault that is not the store's (a
  mutant catching `Exception` there survived every test); the auth path untested with `keep`;
  entry ids printed raw; and wording (the SDK's strict validation, which checks only the
  response's envelope; what was stored before; `validate`'s docstring; a commit message's claim
  that the same command picks up where a stopped batch left off, when under `--force` it starts
  over and pays again, as the printed line says). The skeptic added two: the same surrogate
  reaching the eval's report, and the evidence line break (a value read wrong, older still).
  All were fixed before the push. A fix-verification (one agent) found every fix closed and no
  regression (a differential fuzz of 60,000 replies against `8e7a550` and `f366c35`, the CLI's
  output and rows unchanged on five batches, the re-grade reproduced from `f366c35`'s rows), a
  test gap for the eval's own path and wording (fixed), and, outside this branch, the
  workpaper's crash on a control character (the cell-text bullet below). Version unchanged (1.2.1).
- **The workpaper's cell text (`fix/workpaper-cell-text`, after v1.2.1)** — the workpaper's
  text went to openpyxl unguarded (only `_text_not_formulas` touched it, for formulas).
  openpyxl refuses a C0 control character other than tab, line feed and carriage return
  (`IllegalCharacterError`), so a vertical tab (Word's line break, pasted into a note) in a
  ledger cell (a user, which JET-02, 03, 04 and 12 quote; an account code on the Benford
  sheet), a decision's note or reviewer, or a note's summary stopped `report`, and the review
  store is append-only, so the text could not be edited out: `report --db` stopped until
  something recorded later took its place in the workpaper, a new decision on the entry or,
  for a note, a rewrite (with a new decision on it, where a decision had recorded the old
  version). (Found by the narrate branch's fix-verification; on `main` too. Until the v1.2.2
  notes' claims review this bullet said such a store "could never write its workpaper again",
  as `c5ec5d3`'s message and #34's text still do, and #33's text in the present tense ("can
  never").) openpyxl
  writes U+FFFE and U+FFFF (valid UTF-8 in a CSV, valid JSON in a reply) and half of a surrogate
  pair without a word, and the file then fails to load (`ParseError`): `report` said it had
  written a workpaper that would not open. And it cut a text over 32,767 characters there in
  silence (pandas 3 warns on stderr, pandas 2 not at all): a reviewer's long note, or the
  reasons of an entry with hundreds of flagged lines (found while planning this; the maintainer
  chose to fix it here). `report._CellText` now fits all the text the workbook carries but its
  own fixed headings: the Exceptions, All flags and Benford frames (cells and column names)
  before `to_excel`, and every Summary label and value and Methodology line (the Methodology's
  lines moved into `_methodology()`, so they are fitted before the Summary sheet is written and
  its count is whole). A character XML 1.0 leaves out (`_UNWRITABLE_RANGES`) is shown where it stood as its
  code point in brackets (`[U+000B]`: ASCII, so any font draws it, and not the file format's own
  `_xHHHH_` escape). A text longer than `CELL_LIMIT` as shown, code points in brackets included
  (32,767, counted in UTF-16 code units, so a character past U+FFFF, as many emoji are, takes
  two: the stricter count, since openpyxl counts code points; Excel's LEN counts a surrogate pair
  as two unless the workbook is set to its Compatibility Version 2, and Excel was not opened to
  see which count its cell limit uses), keeps what fits and ends with ` [cut: shown in full, the
  text would run to N characters; a cell holds 32,767]`; the cut is measured on the text as
  written, so no code point in brackets is cut in half, and a character too wide for the room
  left ends it. Only the cells that need it change, on a copy: a column with one to change is
  set back by position from an object array (a categorical cannot take a value it did not have;
  pandas 3 may store the column as text again), and every other cell, blanks included, and the
  caller's frames stay as they were. When anything
  changed, the Summary sheet counts it right after "Shown in this workpaper" (`Characters a cell
  cannot hold`: N in M cell(s); `Texts cut to fit a cell`: K) and the Methodology sheet says so
  after Limitations (`UNWRITABLE_NOTE`, `CUT_NOTE`, one wording each): only the workpaper shows
  the text this way, and the ledger and the review store are not changed (`docs/methodology.md`
  says so too). A workpaper that needs neither is written as before: the same cell for cell
  (value, type, number format, bold, wrap, fill, widths, panes) as `7c702e0`'s on the default
  ledger with the model, labels and a copy of the review database, with materiality, and on the
  sandbox pull, under 3.9 and 3.12. Not changed: a carriage return is written as it is and read
  back as a line feed (XML's line-end handling), the same break; text already holding a literal
  `[U+000B]` reads like a replacement (the Summary counts replacements only: with no count
  row every marker is the text's own, and with one the count says how many markers are
  replacements, not which; until the v1.2.2 notes' claims review this said the count "tells
  them apart", as #34's text still does); a literal
  `_xHHHH_` is written as it is, as before, and the file format reads it as an escape, so Excel
  may show the character it names (not checked in Excel; openpyxl reads it back as written);
  `build_workpaper` still returns the path and the CLI prints no extra line (the workpaper is the
  record). Twelve tests: a ledger cell (the user, and the reasons quoting it on Exceptions and All
  flags), a decision's note and reviewer, and a note's text through `build_workpaper`, and all
  three through `report`; U+FFFE, U+FFFF, a surrogate (in the controls file's path) and a model
  report, whose file now opens; each edge of the set (a Benford label per code point either side
  of it); the set against openpyxl's own list over every code point; the cut (40,000 characters,
  exactly 32,767, 32,768, 20,000, 16,384 and 16,383 emoji, a wide character at the cut, a cut
  beside a run of markers, a text a cell would hold as written but not as shown); a categorical
  and an Arrow column; a caller's frame with a control character in a column name and repeated
  index labels and column names; and nothing said when nothing changed. Seven of the first nine fail on
  `7c702e0` with only the new constants added (five on `IllegalCharacterError`, one on a file
  that will not load, one on the silent cut); the pin and the guard pass there. Mutants on a
  scratch clone, one at a time: 35 against the first commit, 33 killed, and the pins added for the
  other two (a text only cut counted as a changed cell; the caller's frames rewritten in place)
  kill those. A review (one reviewer, scratch clone) found no crash or regression on input the CLI
  can produce, and one medium: a text a cell would hold as written was cut for what its code
  points in brackets took, with a tail giving the length as written ("runs to 32,200 characters;
  a cell holds 32,767"); the tail now gives the length as shown. And five lows: four fixed (three
  surviving mutants: the half-limit threshold raised, a wide character at the cut skipped where it
  should end it, the count rows after the blank row, which `_summary_cells` drops; a categorical
  or Arrow text column left unfitted, which the CLI's frames never hold but `build_workpaper`
  takes the caller's; and two wordings, "counts an emoji as two", where it is any character past
  U+FFFF, and "the ledger and the review store still hold the original", not true of a reasons
  cell, a path or a model report), and the `_xHHHH_` escape, recorded above as not changed. Of
  the tests the review changed or added, the cut-beside-markers, categorical and Arrow tests fail
  on the reviewed commit for the defects they pin; the other two changes pin the three mutants.
  A fix-verification (one agent, scratch clone) found every finding closed and no value written
  wrong, crash or regression (18 tail boundaries up to a seven-digit length; 35 frames of every
  dtype under both pandas versions, matching the reviewed commit wherever it could write), and
  eight lows and very lows, all fixed: a caller's column name holding a control character still
  raised `IllegalCharacterError` (now fitted, as the cells are); nothing pinned setting a column
  back by position (a by-name mutant wrote one repeated column's text into both); and wording
  (this bullet's count of the review's lows and of the tests that fail on the reviewed commit,
  "written back as objects", the class docstring, `docs/methodology.md` not yet saying the
  ledger and the review store are not changed; `5ccbe69`'s message says the convention below no
  longer claims every text goes through `_CellText`, which only this commit makes so). The new
  test fails on `5ccbe69` (`IllegalCharacterError` on the header), and the by-name and
  names-not-fitted mutants are killed. Version unchanged (1.2.1).
- **The dashboard's tests in CI (`ci/dashboard-tests`, after v1.2.1)** — CI's test jobs
  install `.[dev,llm,mcp]`, so `tests/test_app.py` skipped itself on every job and the
  dashboard's 73 test cases ran in the two venvs only (the #27 and #30 bullets above). So
  did `test_an_arrow_text_column_is_fitted_too` in `tests/test_report.py`, which skips
  itself without pyarrow. `ci.yml` now has a `dashboard` job for the two files, on Python
  3.9 and 3.12: it installs `.[dev,llm,app]`, imports what the tests would skip without
  (Streamlit's test harness, pyarrow, anthropic) in a step of its own, and runs `pytest -q
  tests/test_app.py tests/test_report.py`. The import step is what turns a missing package
  red: with two files collected, a file that skipped itself is a green job (collected alone
  it is not: pytest exits 5), and the step's log names the versions that ran. On 3.9 the
  extra brings Streamlit 1.50.0, the last version Python 3.9 can install, and on 3.12 the
  newest (1.67.0 on 2026-11-16; the 3.12 venv has 1.64.0), so a new Streamlit can now fail
  CI before the venvs see it, as a new pandas can. The extra stays out of the test jobs:
  Streamlit requires pyarrow, and with pyarrow installed pandas 3 keeps text columns in
  Arrow (without it, in Python objects), so adding it there would end the suite's only runs
  on pandas 3 without pyarrow (the 3.11 and 3.12 legs; 3.9 runs pandas 2.3), which is what
  an install without the `app` extra has. A step in the test job now fails if pyarrow can be
  imported there. Not changed: the rest of the suite is not run in CI with pyarrow installed
  (the 3.12 venv runs it so, on the pandas it has); one test still runs in no CI job, by its
  own condition (`test_a_differently_cased_spelling_of_the_checkout_is_still_refused` in
  `tests/test_tokens.py` skips on a case-sensitive filesystem, which every runner has); and
  the jobs on one Python share a pip cache key, and an entry that was hit is not saved
  again, so each job downloads on every run what the job that wrote the entry did not
  install (with today's entries, the dashboard job downloads Streamlit's wheels).
  `tests/test_workflows.py` pins both jobs line for line, comment and blank lines aside,
  because a line beside the ones that matter changes what they do (an `if`, a
  `continue-on-error`, an `env`, a second install); runs the two guard steps as the runner
  would (each step's script as `ci.yml` has it, through `bash -e`, where `python` is a
  stand-in that records what it is handed and runs it with only stand-in packages
  importable); pins the workflow's triggers, its three top-level keys and the names of its
  four jobs; pins every line of the two gates (`rule-1` and `detection-quality`) outside
  their scripts; and holds the three workflow files to printable ASCII and line feeds. The
  gates' scripts are not pinned: as before, one test reads rule 1's pattern and another runs
  the detection gate's script, which must now be its one command and here-document. A review
  of the first commit (one reviewer, scratch clone) found no fault in the job as written and
  three mediums in what was tested and said: 28 of its 40 mutants of the workflow passed the
  two tests that commit had, which matched six lines; the reason given for the import step
  was false for a job that collected one file; and the pyarrow test above still ran nowhere
  in CI. Those and its wording lows (which legs run pandas 3, what the two venvs cover, what
  the check before the push ran under) are fixed. A fix-verification (one agent, scratch
  clone) found no fault in either job as written, one medium in the tests and seven lows.
  The medium: a job's lines were read up to the first line at the jobs' indent, and the
  comment above the next job is one, so a key written below that comment (still the job's,
  in YAML) was in no job's pinned lines: twelve such mutants passed (a `continue-on-error`,
  an `if`, an `env`, a `shell`, a `working-directory`). A job is now read with the comment
  lines taken out first. The lows: a fifth job passed the four-jobs pin if its key line was
  quoted, carried a comment or held the job in braces (every line at the jobs' indent is
  compared now); the two gates could be switched off beside their scripts (first a pin that
  no `if` or `continue-on-error` is anywhere in the workflow, then the pin of the gates' own
  lines); the two guard tests ran the test's own copy of each step's Python, in the folder
  pytest was started in: started where the real packages were they failed, and two
  weakenings made in the workflow and in that copy at once passed (an import of
  `streamlit.testing` alone; `python -S`, under which a job's interpreter does not look in
  site-packages), which is why they now run the workflow's own lines; and wording (which
  releases CI installs that the venvs lack, which job downloads wheels, the test that runs
  in no CI job, two paragraphs left unwrapped). A claims audit of the same commit (one
  agent) found the same hole, by nine mutants of its own, and more wording: the first
  commit's two tests matched six lines, not five; the two venvs do not "run every code path"
  (CI's coverage is 97% and 98%: they run the suite under both SDKs, and the MCP tests); 26
  of the workpaper's 27 tests need neither package and already ran on Linux; the squash body
  had dropped "over the venv's other packages". A last check of the two fix commits (one
  agent; each finding was reproduced before it was fixed) found one medium and six lows. The
  medium: these tests end a line, and so a comment, at a line feed, and a YAML parser also
  ends one at U+0085, U+2028 and U+2029, so a key written after a comment and one of those
  characters was a key to the runner and a comment to every pin (eight mutants of `ci.yml`,
  one of `weekly.yml`). The three workflow files are now held to printable ASCII and line
  feeds. The lows: the no-`if` pin did not keep a gate from being switched off by a `shell`
  key, a `defaults` or an unusual spelling of `if`, and a line of shell before the detection
  gate's command passed (hence the pin of the gates' lines, which replaces it, and the
  script that must be its one command); the guard tests ran a step's script and read none of
  its other keys, so a `shell` added in the workflow and in the pinned lines at once passed
  (the step must now be its name and its script); the mutant count said 138 where seven
  repeated an earlier one; a comment called a `v1` with no `AppTest` a skip in
  `tests/test_app.py`, where it is a collection error; a temporary folder whose path holds a
  colon split `PATH`, which failed the guard tests and let the older Issue-step tests find
  the real `gh` before their stand-in (it was handed the tests' own token and refused, so
  nothing was created; both now skip there); and the cause given for the old guard tests'
  dependence on the folder. Mutants against the final tests, one at a time on a scratch
  copy: 170 runs of 160 different mutants, of which 156 are each killed by a named test. The
  other four: one adds only a comment as a job's first line, which changes nothing the
  runner reads (the earlier tests failed on it, because they ended a job's text at a
  comment), and three are guard scripts written, in the workflow and in the pinned text at
  once, to tell the tests' harness from a runner (an empty folder, a stripped environment,
  `-S`), which takes intent. The two job pins and the two guard tests fail on `f7f4b21`'s
  `ci.yml`, and they and the four-jobs pin on `c5ec5d3`'s. Before the push the job's two
  commands passed in the 3.9 venv, whose Streamlit, pandas, numpy, pyarrow, anthropic and
  pytest are the ones the 3.9 leg resolves to, and on 3.12 under the ones the 3.12 leg
  resolved to that day (1.67.0, 3.1.1, 2.5.5, 26.0.1, 2.8.0 and 9.2.0, from a `pip --target`
  folder over the venv's other packages; neither venv changed). CI's checks go from five to
  seven, and the pull request's own run was the first on Linux for the dashboard's tests:
  100 passed on each of the two new legs (2026-11-16). Version unchanged (1.2.1).
- **The dashboard's reads, the store's open and the decision draft
  (`fix/dashboard-store-reads`, after v1.2.1)** — the two items the store-writes bullet and
  the last Next left open, and more found on the way and by its reviews.
  - **Reads.** The page opens the store once a run and then reads it at seven places
    (`other_ledgers`, `ledgers`, `current`, `summary`, `decided_ids`, `get_narrative`,
    `history`), each on a connection of its own, so a file that opened can refuse the next
    read: locked past SQLite's five-second wait, removed or replaced while a note was being
    requested, a disk or iCloud error. That was Streamlit's traceback. `app._read` wraps
    each one: the store's refusal is a message through `md()`, with SQLite's own type and
    text, and the run ends there (`st.stop()`), because what the page draws next is built
    on what could not be read (the legacy check that gates writes, the queue's decisions,
    the note a decision must point at) and no write may follow a read that failed.
    `history` is the exception: it is the last thing the queue draws and nothing is built
    on it, so the message stands in its place and the other tabs are drawn (the case the
    store-writes bullet named: a file replaced during a request refuses the save and then
    this read). Five of the seven go through `pd.read_sql_query`, which raises
    `pandas.errors.DatabaseError`, an `OSError` and not a `sqlite3.Error`, with what SQLite
    raised as its cause: both are caught, and the cause is what is shown. Still a
    traceback: `review.CALLER_FAULTS`, raw or wrapped by pandas, a pandas error with no
    SQLite refusal behind it, and anything else of ours. Two of the reads that end the run
    (`decided_ids`, `get_narrative`) sit inside the first tab, where `history` is read too:
    their refusal is drawn above the tab bar, in a placeholder made before the tabs,
    because said inside that tab it left the other three blank with no word.
  - **The open** (`review.py`, so every caller has it). A probe of seven kinds of file found
    three faults. A folder that cannot be made (its own parent is a file) escaped as an
    `OSError`, and an empty file that is read-only as `OperationalError` from the schema
    statements every open runs: a traceback in the dashboard and in `narrate` (and, for the
    second, `adopt-legacy`), which show a `RuntimeError` from the open as one line. Both are
    `RuntimeError`s now (`CALLER_FAULTS` in the schema statements are re-raised as they are).
    And a file another program held locked past the wait was reported as "is not a SQLite
    database", because every `sqlite3.DatabaseError` while the schema was read was; an
    `OperationalError` there now reads "could not be read as a SQLite database", by both
    openers. The dashboard draws the open's message through `md()` too (it names the path as
    typed). The read-only opener's own check (of the schema and the append-only guard) is
    put into words the same way, and `adopt-legacy` prints one `error:` line when a file
    that opened then refuses the copy (read-only with rows to adopt, or locked by another
    program): it was a traceback.
  - **The draft that stayed.** After a recorded decision the page removed the draft's two
    keys from session state. That resets the value for the script and sends the browser
    nothing: a browser went on showing the choice and the note just recorded and sent them
    back with the next submit, on Streamlit 1.64 as on 1.50 (the last Next said 1.50). The
    keys are now assigned, which reaches the browser as the widget's new value
    (`set_value`): the note to empty and the choice to none. The form has no preselected
    decision any more (`st.radio(index=None)`), and a submit with none chosen records
    nothing and says so. Cleared back to "accept", as this change first had it, the form
    recorded an accept with an empty note at a second click, as the entry's latest decision:
    an escalation became an accept the reviewer never chose. (While a browser still showed
    the decision just recorded, the fault fixed here, the double-click guard refused that
    click.) A click that arrives on the run that clears the form carries the decision just
    recorded and is refused as the duplicate it is.
  - **The draft that was lost.** Found in the browser while checking the above: a run that
    stops before the form (the open's stop, on `main` already, and now a read's) takes the
    form off the page, and when the store answered again the form came back empty, so the
    decision being recorded was gone (1.50 and 1.64). It takes every control below the stop
    off the page as well, and a browser starts a control it is shown again from its
    default. So `app._stop_for_the_store` does two things with what the stopped run had not
    drawn. It sets aside the form's values and the controls that say which entry they were
    for and whether a decision may be written (the entry selector, "Outstanding only",
    "Start this ledger's review from scratch"), and each takes its value back by assignment
    when it is next drawn: a form only its own entry's draft, the selector only an entry
    still in the queue. And it forgets the queue's other filters and the fiscal year, so
    the script starts them from their defaults as the browser does (the filters are keyed
    for that, each key holding the filter's options; Minimum amount has none). A filter the
    run had drawn is still on the page and is kept. Three ways this change first had it,
    each found by review. Given back to the form alone, the draft returned only for a
    reviewer on the queue's first entry: on any other the browser's selector was back on
    the first, and the next click was thrown away. With the filters left in the session,
    the next run drew the queue from filters the browser no longer showed, and under
    Streamlit 1.50, where the entry selector is another control once its options change,
    the click after that went back to the queue's first entry and an empty form, and
    recorded nothing. And a decision recorded on the run before, whose form is waiting to
    be cleared, was set aside as a draft too: it came back into the form later, the next
    decision submitted for that entry was refused as "just recorded", and it could be
    recorded a second time. The caption under the message says what comes back and what
    starts over, says to rerun with the menu's Rerun, and says that reloading the tab
    starts a new session and loses what was being recorded. A pending "Recorded: ..." is
    drawn above the error: a decision recorded on the run before is still said once, where
    an error alone, straight after the click, read as if the click had failed. (The page
    itself says it only once the entry's note has been read: said before that read, a stop
    there left it below the error, inside the tab.)
  - **Tests.** 105 new cases (96 in `test_app.py`, six in `test_review.py`, three in
    `test_cli.py`): each read refused by each kind of store error, raw and through pandas;
    the two reads behind a condition (the legacy check's, the outstanding filter's); the
    file replaced between the open and a read, and during a request, through SQLite and
    pandas themselves; the faults of the open, the lock held by a real second connection;
    both drafts by what the browser is told (`set_value` on the widget's message, which
    AppTest exposes), on an entry that is not the queue's first and with "Outstanding only"
    ticked; a form with no decision chosen, a second click, and a click that arrives on the
    clearing run; a decision recorded just before a stop (before the tab bar and inside the
    tab), the next one for that entry, and a new one for an entry already decided; what a
    stopped run forgets (each of the five filters and the fiscal year) and what it keeps;
    the selector and the two boxes given back once, and either box left to the reviewer
    where the stopped run had drawn it; a start-from-scratch tick given back to its own
    file's box and no other, and never another ledger's on the same file; a draft that
    waits through a second stop while another entry is on the page; the confirmation said
    once, directly under the selector, on a healthy page; the open's and `adopt-legacy`'s
    refusals with more than one kind of error. 74 fail on `c5ec5d3` on both Pythons; the
    other 31 pin what must not change (a fault of ours is still a traceback; the same
    decision sent again is refused; the next entry's form is left alone; the confirmation
    stands where it stood; a tick for one ledger is not another's). The fourth commit's six
    also fail on `e5af5de`, two of them (the filters') on reading a key the filters did not
    have there, so what those two pin is shown by mutants; the fifth's pass on the fourth,
    and what they pin is shown by the 14; of the sixth's six, three fail on `e5af5de` (the
    two for a stop inside the tab, which are that commit's regression, and the tick's
    return with its file) and all pass on the fifth, whose code the sixth does not change,
    so what they pin is shown by its mutants; the seventh's two likewise pass on the sixth.
    Up to Streamlit 1.65 AppTest forgets more than a session does after a stopped run (it
    drops the state of every control it did not send, where a session keeps what the
    stopped run did not reach; from 1.66 AppTest keeps it too: read in the tagged source,
    and run here under 1.50, 1.64 and 1.67), so these tests read what the browser is told
    and what the session holds as the run stops, and the flows were checked in a browser on
    Streamlit 1.50 and 1.64. What the browser is told after a stop is read as a session
    would have it only from Streamlit 1.66: two plausible slips (the give-back assigning
    only what the session no longer holds, which is the first review's high again, and a
    stop that consumes the pending clear) pass every dashboard test under 1.50 and 1.64 and
    fail under 1.67. So CI's 3.12 dashboard leg sees what the two venvs cannot, until the
    3.12 venv has a Streamlit of 1.66 or later. On the third commit: a decision typed on
    the queue's third entry with "Outstanding only" ticked, the file made unreadable at the
    click and readable again, comes back with its entry after a rerun and records once; the
    form then holds no choice, and a second click records nothing. On the fourth: the same
    with the Severity filter narrowed instead (13 of the 16 entries in the queue of the
    small ledger the check ran on) and an entry further down picked: after the rerun the
    filter and the queue are back at their defaults, the entry and the draft are back, and
    the click records once. The third commit in that flow under Streamlit 1.50: the rerun
    drew 13 entries under a filter that showed all three severities, and the click went
    back to the queue's first entry and an empty form and recorded nothing. Before the push
    the dashboard job's two files were run under Streamlit 1.67.0 as well, the newest then,
    which CI's 3.12 dashboard leg installs (with pandas 3.1.1, pyarrow 26.0.1 and pytest
    9.2.0, from the `pip --target` folder #35 was checked with): 196 passed. Mutants, one
    at a time on a scratch copy: 42 of the first two commits, 20 of the third, nine of the
    fourth, the 14 of the test-strength review's 18 that had survived, and the six of the
    fourth round's ten that had (both below), three written for the sixth commit's own
    tests, and the last check's four survivors. Each was killed by a named test in at least
    one of the two venvs when it was run; two depend on Streamlit's version. One of the
    nine, a filter's key without its options, is killed under Streamlit 1.64 and 1.67 and
    not under 1.50, which makes the options part of a keyed control's identity by itself.
    One of the 20, assigning an entry that has left the queue, is killed under 1.50 only,
    where the selector takes the value and the page would inspect an entry that is not in
    its queue: from 1.64 Streamlit falls back to the first entry by itself, and the mutant
    changes nothing a session shows. (The fifth commit's test read what the browser is told
    on that run, to kill it under 1.64 as well. That held only in a harness that had
    already forgotten the selector, and failed under Streamlit 1.67: see Review.) A third
    did until the seventh commit: one of the 42, a second stopped run that empties what the
    first set aside, was killed only where the harness had forgotten the form by the second
    stop, so up to Streamlit 1.65, and passed every dashboard test under 1.67; the seventh
    commit's test kills it under 1.50, 1.64 and 1.67. The sixth and seventh commits'
    mutants were run under all three. The last check and its skeptic re-ran under 1.67 what
    still applies to the final text (the nine, the fifth commit's fifteen, and 29 of the
    first 62): no other depends on the version, and one of the 42 has been an equivalent
    mutant since the fourth commit (nothing of a recorded decision waits any more). The
    other 22 of the 42 (the reads, the open, the markdown) carry no state from one run to
    the next and were not run again.
  - **Review.** A correctness review of the first two commits (one reviewer, scratch clone)
    found two highs, one medium and six lows, all fixed in the third commit. The highs: the
    draft given back to the form alone, so lost on any entry but the queue's first, and the
    accept recorded at a second click. The medium: the draft tests ran on a harness that
    forgets what a session keeps (said under Tests). The lows: `adopt-legacy`'s traceback
    and the read-only opener's raw error (both under The open); a caption that told the
    reviewer to wait where waiting cures nothing and whose "press R" read as a reload; the
    order of the confirmation and the error, which no test pinned; a refusal inside the
    first tab that left the other tabs blank; and totals written against an older base. A
    verification of the third commit with a claims audit (one agent, scratch clone) found
    those closed for what they named, and two more highs, both said above: the recorded
    decision set aside as a draft (a regression of the third commit), and the filters under
    Streamlit 1.50 (found in a model of a session and a browser, AppTest with the page hash
    carried across runs and each newly drawn control given the value a browser would hold,
    then reproduced in a browser: under Tests). And five lows: the first rerun drew the
    queue from filters the browser no longer showed (gone with the filters' fix); the
    start-from-scratch tick was not kept, so after a stop the box showed unticked while the
    script held it ticked, and the next click was thrown away; the confirmation stood below
    the error when the run stopped at the note's read; "where it is an error" for a value
    that is no option, which Streamlit 1.50 takes; and wording (the caption promised back a
    decision that had only been typed, and one that another file, its second way out, does
    not show; "three multiselects" where a materiality adds a fourth; `adopt-legacy` said
    "could not be written" of a refused read as well; a comment on the form's handler). All
    are fixed in the fourth commit but two that sit in commit messages: `ca1e4bf`'s gives
    the suite as 1438 / 1453 where its own CLAUDE.md, after the rebase, says 1443 / 1458,
    and `e5af5de`'s says Streamlit 1.50 refuses a value that is no option. A test-strength
    review of the third commit (one agent, scratch clone; 18 mutants of its own, each run
    alone on both Pythons) found by itself the same regression and the confirmation below
    the error at the note's read, both fixed in the fourth commit by then, and no other
    fault. 14 of its mutants survived the tests they were run against, the third commit's
    (one of them, the confirmation drawn where the run stopped, was already killed by the
    fourth commit's test for the note's read). Nothing pinned that the selector and
    "Outstanding only" are given back once, that a box the stopped run had drawn is not set
    aside, where the confirmation goes at a stop inside the tab, that the clear is for the
    recorded entry's own form, or that an entry let go stays let go; one assertion held
    under Streamlit 1.50 only because two runs drew as many elements; and each handler of
    the open, and `adopt-legacy`'s line, had been tried with one kind of error and an
    ordinary path. The fifth commit is those tests (six new cases, six tests extended, no
    change to the code): all 14 are killed on both Pythons. A verification of the fourth
    and fifth commits, a claims audit and a skeptic over both (three agents, one after
    another, scratch clone) refuted nothing and found one thing to fix before the push, in
    a test of the fifth commit: `test_an_entry_that_left_the_queue_meanwhile_is_let_go`
    failed under Streamlit 1.67, which CI's 3.12 dashboard leg installs. It read that the
    browser is told nothing about the selector on the run that lets the entry go. AppTest
    from Streamlit 1.66 carries the page it was on from one run to the next, so it keeps
    what a stopped run did not reach, as a session does: the selector still holds the entry
    that left, the page assigns nothing, and Streamlit falls back to the first entry by
    itself and tells the browser so. The page is right under 1.50, 1.64 and 1.67; the
    assertion described a harness that had forgotten the selector, not a session, and is
    gone. The rest is answered in the sixth commit, which changes tests and, in `app.py`,
    two comments and a docstring: no code. Six of the verification's ten mutants had
    survived the tests they were run against: what is left out at a stop was pinned for a
    stop before the tab bar only, and nothing told the entry whose form waits to be cleared
    from the entry last decided; nothing pinned that the start-from-scratch box is given
    back once, or left alone where the stopped run had drawn it; the forget test narrowed
    two of the five filters; and nothing pinned where the confirmation stands on a healthy
    page (six new cases, three tests extended). Two behaviours it found are named under Not
    changed (the tick's return with its file, and a note written just before a stop under
    an older Streamlit). And wording, corrected in this bullet: what AppTest forgets, by
    version; what the test-strength review found by itself, and what its 14 mutants had
    been run against; "the draft given back to the wrong entry"; which reads sit in the
    first tab; the amount's key; and, under Next, a second reason to record the GIF again.
    A last check of the sixth commit, with a skeptic over it (two agents, one after the
    other, scratch clone), found no fault in the page and no test that fails, and one
    medium and five lows, each reproduced and answered in the seventh commit (tests and
    wording; no code). The medium: "but for two" was not so, a third mutant depended on
    Streamlit's version (under Tests), and from Streamlit 1.66 no test read that a second
    stop adds to what the first set aside. The lows: the confirmation test passed with the
    confirmation drawn twice, or inside the first score column (it now reads one, directly
    under the selector); nothing pinned the ledger half of the start-from-scratch key,
    which is `main`'s (a case added); "under Streamlit 1.50 only" said too little of the
    note written before a stop (Not changed); the two slips only Streamlit 1.66 or later
    lets a test see (under Tests); a test docstring that still had two reads in the first
    tab; and the lists of commit messages, which follow. Three more commit messages stay in
    the list with statements that are not so, and `e5af5de`'s holds a second one:
    `f376fa9`'s says that the review found one fault and that its 14 mutants passed every
    test, and counts as killed on both Pythons the mutant only Streamlit 1.50 kills (it
    was, by the assertion that is gone); `9f5c8a3`'s says that each of its nine mutants is
    killed by a named test (one is not under Streamlit 1.50), and it and `e5af5de`'s say of
    AppTest what holds up to Streamlit 1.65; `75e41d2`'s says "under Streamlit 1.50 only"
    of what holds before 1.64.
  - **Not changed.** A draft typed but not yet submitted when another control reruns the
    page into a failed read is still lost: the browser had not sent it. A browser reload
    starts a new session, so nothing is kept across one (the caption says so). A draft set
    aside comes back with the file it was submitted for: with another database named in the
    sidebar, the caption's second way out, the entry comes back and the form is empty, and
    the draft returns when the first file is named again. A start-from-scratch tick set
    aside at a stop does the same: it comes back to its own file's box, also after a visit
    to another file, where without a stop such a visit asks again (Streamlit forgets a box
    it no longer draws); it never reaches another file's box. After a run that stopped
    before it drew them, the queue's filters (Severity, Test, Tier agreement, Minimum
    amount, and Materiality band where a materiality is given) and the fiscal year start
    over. Under Streamlit before 1.64, a decision still in the form (a write the store
    refused, or a draft given back) is not set aside when the run that stops is the rerun
    straight after "Write narrative" saved a note: those releases count a run that ends at
    `st.rerun()` as finished and drop the form it had not drawn, where 1.64 and 1.67 keep
    it (run in AppTest under 1.50, 1.64 and 1.67; the tagged source has the exception for a
    rerun from 1.64.0, and not at 1.49.0, 1.50.0, 1.62.0 or 1.63.0; the same on the third
    commit, and `main` sets nothing aside). The page's three earlier stops (no ledger at
    the path, a ledger that cannot be loaded, a controls file that cannot be used) come
    before the store is opened and are as they are on `main`: nothing is set aside or
    forgotten there. A database path that holds a NUL is still a `ValueError` (a shell
    cannot pass one). The command line's own reads after its open (`narrate`'s ledgers and
    narrative ids, `report --db` and `summary --db`) are still a traceback if the file
    fails in between. `adopt-legacy`'s other lines print a database path as typed, so one
    that holds a line break is printed on two lines: only the refusal line added here puts
    it through `one_line`.
  Version unchanged (1.2.1).
- **A changelog and issue templates (week 8, `docs/changelog`, after v1.2.2)** — the first
  of week 8's hardening PRs. `CHANGELOG.md` summarises every release, v0.2.0 to v1.2.2, in
  the Keep a Changelog layout (Added, Changed, Fixed), each version linked to its release's
  notes on GitHub, the fuller record. It was written from the nine published notes, and
  from the commits for what they leave out: #6, which v0.4.0's notes do not name, week 1's
  work, and the PR numbers of v0.2.0 and v0.3.0. Each date is the day the release was
  published, in UTC. It quotes no detection figure, so no caveat has to travel with it. An
  `Unreleased` section heads it, and its lines get their PR numbers when it becomes a
  version. `tests/test_changelog.py` cannot check a summary's wording, and holds what a
  version bump or an edit would break: every second-level heading is `Unreleased` or a
  dated version, the newest version listed is the package's (a bump with no entry fails),
  versions run downwards and dates never upwards, every version links to its own release
  tag and `Unreleased` compares from the newest, and nothing in the file has the shape of a
  detection figure (a decimal below 1 to two places or more, a percent, a lift).
  `.github/ISSUE_TEMPLATE/` has a bug report and a feature request. Both say the repository
  is public and that nothing real goes into an Issue (rule 1 at the front door). The hazard
  is `claude.yml`: it runs when a new Issue's title or body holds its mention, and a
  template's text, an HTML comment included, is the body of every Issue opened from it, so
  a mention there would start that workflow for every Issue opened from it. The test reads
  the mention from the workflow and holds every file in the folder to it, in any case, and
  to no `@` at all. 19 mutants (a bump with no entry, a heading the pattern does not read,
  versions and dates out of order, a wrong or missing link, a figure of each shape, a
  mention in a template's comment), run one at a time on a scratch copy, are each killed by
  the test named for them. README and CONTRIBUTING point at the changelog, and
  CONTRIBUTING says which change gets a line and what a version bump does to the file. A
  claims review (one agent, read-only, against the nine notes, the commits and the code)
  found nothing false that a reader would act on, and five mediums, all fixed: four
  sentences that said more than the notes (a reply's evidence item was stored under its
  Python spelling, not a traceback; Benford's note is ahead of the figures on three
  surfaces and on the workpaper's Methodology sheet; the QuickBooks connector adds no
  dependency but does import pandas; `test`, `score` and `benford` print ledger text as one
  line, where "the command line" was too wide), and a bump recipe that, followed as
  written, failed the new test (it must open a new `Unreleased` section). Its lows are
  fixed too: five upgrade notes the first draft left out (v0.4.0's `adopt-legacy` step
  among them), a heading, and wording. The QuickBooks sentence was this file's own: the
  connector bullet above and the module table said "standard library only" and "stdlib",
  and now say what the code does. Version unchanged (1.2.2).
- **`benford --by` on a column the ledger lacks (week 8, `fix/benford-by-unknown-column`,
  after v1.2.2)** — `ledgerlens benford LEDGER --by nosuch` handed the name to pandas'
  groupby, which raised a `KeyError`: a traceback and exit status 1, in v1.2.1 and v1.2.2
  alike (found by the v1.2.2 notes' claims review; the maintainer agreed on 2026-11-24 to
  fix it). A name in another case (`Account_Code`) or with a stray space did the same.
  `cmd_benford` now checks the name against the ledger as loaded and prints one `error:`
  line, exit status 2: the name as typed, through `ingest.quote` (so a stray space, another
  case or an escape byte shows), and the columns there are, each through `one_line`,
  because a header is ledger text too. Nothing is tested or printed after it. Any column
  the loaded ledger has is still a segment key, the ones an extract adds and the derived
  ones (`is_weekend`) included, and every output for a column that exists is what it was.
  The context layer already refused an unknown column, and the MCP tool takes only three.
  Not changed: `--by ""` still reads as no `--by` (the whole population), and the two lines
  that repeat a name that is a column print it as typed. Two tests, both failing on
  `a1bde96` with pandas' `KeyError`; nine mutants, that code among them (the others: the
  check against the contract's columns instead of the ledger's, the name
  printed raw or through `repr`, the columns printed raw, exit status 0 or 1, the line
  said and the test run anyway, a shortened list), run one at a time on a scratch copy,
  are each killed by the test named for them. Version unchanged (1.2.2).
- **The MCP server's tests and a coverage floor (week 8, `test/mcp-server-coverage`, after
  v1.2.2)** —
  `mcp_server.py` was the one module under 90% coverage: 77% of its 64 statements,
  measured on Python 3.12. No test ran `main()`, the search tool's body, or the branch of
  `_ctx` that builds a context from the environment when none was set, so nothing held
  where the server takes its ledger from, that its refusal of a missing ledger goes to
  stderr (on stdio, stdout is the protocol), or that each search filter reaches the context
  layer under its own name. Five tests, the module unchanged, take it to 100%: the search
  tool passes every filter on under its own name, adds and drops nothing, and has `limit`
  and `source` validated before it runs; with no context set the tools serve the ledger
  and the review database the two environment variables name, build that context once and
  never create the database; `main()` refuses a ledger that is not there on stderr with
  exit status 2, nothing on stdout and the server not started; it takes the ledger and the
  review database from the flag, else the environment, else `data/`, starts the server once
  and prints nothing; and it loads `.env` before it reads the environment, where a
  variable already set outranks the file. 25 mutants of the module (a filter dropped,
  swapped or handed on as another; the default paths in place of the environment's; the
  context rebuilt at every call; the environment beating the flag; either source ignored
  for either path; the refusal on stdout, with another exit status, without what to do, or
  followed by serving anyway; the server never started or started twice; a line on stdout;
  `.env` read late or never), run one at a time on a scratch copy, are each killed by a
  test named for them. A test that lets `load_dotenv` write into `os.environ` first
  records the variable with monkeypatch (set, then removed): a `delenv` after the loader
  would otherwise put the loader's value back at teardown. The tests need the MCP SDK, so
  they run on 3.10+ only, as the rest of the file. With them comes a coverage floor in CI,
  which the maintainer agreed to on 2026-11-24. The test job's `pytest` takes
  `--cov-fail-under`, per leg: 96 on 3.9 and 97 on 3.11 and 3.12, each the whole percent
  under that leg's total as CI's own log gave it on `4bb2d63`, with these tests counted in
  (3.9: 174 of 5,293 statements missed, 96.71%, `mcp_server.py` counting as untested there
  because the SDK cannot be installed; 3.11 and 3.12: 109 of 5,297, 97.94%). A module of
  the MCP server's size (64 statements) landing untested fails either. `pyproject.toml`
  sets coverage's `precision` to 2 with it, and the floor does not hold without that: at the
  default of whole percents the total is rounded before it is compared, so under
  pytest-cov 7.1 a total of 3.97% against a floor of 4 printed "FAIL Required test coverage
  of 4% not reached" and exited 0, on Python 3.9 and 3.12 alike. `tests/test_workflows.py`
  pins the job's new line and runs a suite of three statements under the repository's own
  coverage settings: its 66.67% must fail a floor of 67 and pass one of 66. That test fails
  with the setting removed or at 0, 1 or 3 decimals, and four mutants of the workflow line
  (one floor for every leg, the floors swapped, no floor, the step allowed to fail) fail
  the pin. The floor is CI's alone: a local `pytest --cov` prints two decimals and enforces
  nothing. The two totals are computed from main's log and the 15 statements these tests
  add, not measured: the PR's own run is the first measurement. (It measured 96.71% on 3.9
  and 98.00% on 3.11 and 3.12, 106 of 5,300 statements missed: the new tests cover three
  statements outside the module too. The comment in `ci.yml` and CONTRIBUTING gave the
  computed 97.94% until the type-check PR corrected them.) A floor is raised once the
  total has moved well clear of it, and never lowered to get a change through. Version
  unchanged (1.2.2).
- **The type check (week 8, `ci/type-check`, after v1.2.2)** — CI's test job runs `mypy`
  on its three Pythons, after the lint and before the suite, and the package ships
  `py.typed`. The settings (`pyproject.toml`): every function annotated
  (`disallow_untyped_defs`, `disallow_incomplete_defs`), unannotated bodies checked. No
  `python_version`: mypy 2 refuses to check for Python 3.9, so each leg checks for the
  Python it runs on, the 3.9 leg under mypy 1.19.1 (the last release that runs there, hence
  `mypy>=1.19` in the dev extra) and the others under the newest (2.4.1 on 2026-11-24).
  pandas, scikit-learn, scipy and openpyxl ship no types, so what comes out of them is
  `Any`: the check covers the package's own signatures, its handling of `None` and its
  standard-library code (the connectors, the controls, the materiality figures, the review
  store's SQL), not what a frame holds. The MCP SDK's imports are missing on 3.9 and
  allowed to be. Before the change mypy reported 115 findings under these settings on 3.12
  and 117 on 3.9: 36 signatures with no annotation, and the rest values that may be
  `None`. The 36 are annotated and nothing else in them changed. The rest are settled
  without `assert`, `cast` or `# type: ignore`, by testing the value where the code tested
  something that implied it:
  - `cli.py`: fourteen sites read `if df is None:` (or `controls`) where they read
    `if problem:` after `_load_ledger` and `_load_controls`, which return a value or the
    line to print and never both or neither.
  - `ledger_context.py`: `state()` returns a `LoadedState` tuple (lines, flags, entries,
    controls, model report, identity) read from the attributes as they stand after
    `load()`, and every question starts from it. Nothing is kept between calls: the tests
    replace a loaded context's `flags` and `combined`, and the next question must see the
    replacement. `summary.collect` reads the same view. `load()` computes everything first
    and sets `combined` last, since `loaded` reads it and the MCP SDK runs tools in worker
    threads.
  - `model.py`: `AnomalyModel.report()` gives the fit's report or raises before a fit, as
    `score` does, so `score_ledger` returns a `ModelReport` and not an optional one.
  - `materiality.py`: `_decimal` gives `""` for "no problem" where it gave `None`, and
    `Materiality.__post_init__` tests the numbers; every `SamplingError` reads as it did.
  - `review.py`: `_row_id` reads the id of the row just inserted, in place of three
    `int(cur.lastrowid)`, and raises the same TypeError for a cursor that inserted nothing.
  - `connectors/qbo.py`: one function, `_loopback_port`, judges the redirect address for
    the config's check and for `callback_port`; the sign-in wait ends when it reads an
    outcome under the lock (the `Event` beside it is gone) and reads its listener from the
    selector key's data; `parse_qbo_datetime` tests for "no format matched" in place of a
    `for`/`else` the older mypy could not follow; three functions take any sequence of
    mappings.
  - `generate.py`: the held-out vendor drips look their five days up in a table built
    once and draw the start from the same list in the same order, so both ledgers are byte
    for byte what they were (their sha256 pins).
  The grader's hash is unchanged: the six functions it reads were annotated already and
  are untouched. Not preserved, in states `load()` cannot produce: a context with one of
  its six attributes set to None afterwards is refused by every question
  (`LedgerNotLoaded`, which is no RuntimeError, ValueError or OSError, so neither the
  command line nor the MCP server words it as a file that cannot be used); before, a
  question failed only if it read the missing piece, with an AttributeError or TypeError,
  and answered otherwise. 17 new test cases: a model's report before and after a fit;
  `state()` loading on first use and following a replaced attribute; each of the six
  questions asked after a frame was replaced, and with each piece missing; `load()`
  setting `combined` last; a cursor that inserted nothing; and `pyproject.toml`'s side
  (the marker shipped as package data, no `python_version`, the three settings, the files
  checked, mypy in the dev extra). Mutants, one at a time on a scratch copy: seven of the
  code (a question put back on `load()`, the state kept between calls, the error made a
  RuntimeError, `combined` set before the model's report, `_row_id` raising what
  `adopt-legacy` would print, `report()` handing back None) and seven of `pyproject.toml`,
  each killed by a test named for it; the first version of the ordering test let its
  mutant through (it read the last assignment, not the first) and was tightened. A review
  (one reviewer on scratch clones of both trees: 72 command-line runs on both Pythons, 771
  materiality cases, the generator's four files, the six grader functions) found no
  output, exit status, exception or draw that differs, and nothing high. Three mediums,
  all fixed. `Materiality` and `Controls` were declared by their fields, so a typed caller
  could not write `Materiality("50000")` (84 errors when mypy read the tests), and the
  package passed only because its own callers hand over `Any`: a `TYPE_CHECKING`-only
  `__init__` now says what each constructor takes, `load_csv` says it reads an open file
  too, and `tests/typed_callers.py` holds such calls under mypy (narrowing a constructor
  again is six errors there). The first version of the view raised a RuntimeError, which
  two handlers print as a refused review database: now `LedgerNotLoaded`, as above. And
  its test asked one question of six: now each has its own cases. Its lows are fixed too:
  `combined` last; two fallbacks that could not be reached and would have misbehaved
  quietly if they were (`port or 0`, and a timeout's wording for a wait that ended with no
  outcome); the error type of `_row_id`; wording. The gate runs mypy in both venvs, and
  coverage leaves out `if TYPE_CHECKING:` blocks, which never run. Not verified before the
  PR's own run: the 3.11 leg, whose numpy and mypy no venv has (mypy 2.4.1 told to check
  for 3.11 against the 3.12 venv's numpy 2.5 reports one error inside numpy's own stubs,
  which use syntax Python 3.11 lacks; the 3.11 leg installs an older numpy), and that a
  built wheel holds `py.typed` (neither venv can build offline; the package-data line is
  pinned). The same PR corrects #43's computed 97.94% to the measured 98.00% in
  `ci.yml`'s comment and CONTRIBUTING. Version unchanged (1.2.2).
- **The performance pass (week 8, `perf/digit-entropy`, after v1.2.2)** — measured on a
  generated ledger of 100,569 entries (201,138 lines; `generate --entries-per-day 198`),
  Python 3.12 on the maintainer's laptop, one run each: `test` 8.4 s, `score` 23.5 s,
  `summary` 25.0 s, `report` 23.7 s. A profile of `score` named two steps, and both were
  changed; every output is what it was.
  - `features._digit_entropy`, about 11 s of `score` (nearly half): a pandas `value_counts`
    for every amount. The entropy depends only on how often each digit occurs (the
    proportions, largest first, are the same array for 5,555.00 and 7,777.00), so it is
    worked out once for each such pattern, by the arithmetic it always was, and looked up
    after that: 37 patterns on that ledger, and under a tenth of a second. The column is bit
    for bit the old one on that ledger, the default and held-out ledgers, 60,000 random
    amounts and 21 awkward ones (zero, negative, NaN, infinities, sixteen digits and more),
    under pandas 2.3.3 and 3.0.6.
  - `jets.jet_duplicate_entries`, about 4.4 s of `test`: it visited every group of (amount,
    accounts, description), 99,633 of them, to find the 730 with two entries or more. It
    now groups only the 1,666 entries whose fingerprint occurs again
    (`duplicated(keep=False)`, which, like the groupby, takes two blank descriptions for the
    same one), in about 1.8 s. The same flags in the same order on six ledgers (the three
    above, two seeds with a fifth of the entries anomalous, and one with blank descriptions
    and tied amounts) under both pandas versions, and `run_all`'s whole frame with them.
  After: `test` 5.8 s, `score` 9.1 s, `summary` 10.4 s, `report` 9.0 s (on 3.9, `test`
  5.9 s and `score` 9.1 s). The four commands print byte for byte what they printed before
  on that ledger, and the workpaper is the same cell for cell apart from the time it was
  prepared. Not changed: `_entry_pairs` (about 1.4 s a call there, a Python call for every
  entry, run once by JET-07 and once by JET-08) is now most of JET-07's time. Three tests:
  the entropy of 30
  amounts equal to its definition to the last bit (amounts that share a pattern with other
  digits, share a length but not a pattern, or have no digits); one `value_counts` call for
  each pattern, counted and not timed; and JET-07 grouping only the repeated fingerprints of
  a 46-entry ledger and flagging what it did (a triple, and a pair with blank
  descriptions). Two of the three fail on the previous code (the bit-for-bit one passes
  there, as it must: it pins what may not move); eight mutants (three wrong patterns,
  nothing remembered, the first of each fingerprint left out, the description left out of
  the filter, no filter, blank descriptions never twins), run one at a time on a scratch
  copy, are each killed by a test named for them. The timings are one machine's, single
  runs, and no test pins them. Version unchanged (1.2.2).
- **The whole suite with the `app` extra in CI (week 8, `ci/suite-with-app-extra`, after
  v1.2.2)** — the last of week 8's hardening. CI's `dashboard` job ran two files
  (`tests/test_app.py` and `tests/test_report.py`) with the `app` extra installed, so no CI
  job ran the rest of the suite with pyarrow installed, where pandas 3 keeps text columns in
  Arrow (the dashboard-job bullet's "Not changed"; the 3.12 venv runs it so, on the pandas it
  has). The job now installs `.[dev,llm,mcp,app]` and runs `pytest -rs`: the whole suite, on
  3.9 (pandas 2.3, Streamlit 1.50) and on 3.12 (the newest pandas, pyarrow and Streamlit),
  the MCP server's tests among them on the 3.12 leg. `-rs` lists every skipped test with its
  reason, and there is no second `-q`: `pyproject.toml` already gives one, and with two
  pytest prints no count of what passed. The job keeps its key, so the checks are still
  `dashboard (3.9)` and `dashboard (3.12)` (`main` is not a protected branch, so no setting
  names them; the name is kept for the record's sake). It has no coverage floor: the test
  job's is the one that counts. Its import step asks for everything a test skips itself
  without: anthropic, pyarrow, pytest_cov, Streamlit's test harness, and the MCP SDK from
  Python 3.10, the bound of the `mcp` extra's marker (the 3.9 leg skips the MCP server's
  tests, as the test job's does). `tests/test_workflows.py` pins the job line for line and
  runs the step's own script against stand-in packages: under 3.9 it must pass without the
  SDK, and from 3.10 fail without it. A new test reads every `pytest.importorskip` in the
  suite and holds the step to exactly those packages (numpy aside: the package itself
  depends on it), and the step's Python bound to the extra's marker, because between two
  Pythons that both run the suite (3.11 for 3.10) no run of the step tells a wrong bound
  from the right one. 14 mutants, run one at a time on a scratch copy, are each killed in
  both venvs: six of the job's lines (no `mcp` extra, the two files again, a second `-q`,
  no `-rs`, the suite allowed to fail, one leg), seven of the import step made in the
  workflow and in the pinned text at once (pytest_cov or anthropic not asked for; the SDK
  never asked for, asked for on every Python, from 3.11, from 3.9, or looked for and not
  imported), and a test file that skips itself without a package the step does not import.
  The previous `ci.yml` fails two of the tests. Not verified before the PR's own run: the
  3.12 leg, the whole suite under the newest pandas with pyarrow on Linux (the 3.12 venv
  runs it under pandas 3.0.6 and pyarrow 25, and the test job's 3.12 leg under the newest
  pandas without pyarrow). Not changed: one test still runs in no CI job
  (`test_a_differently_cased_spelling_of_the_checkout_is_still_refused`, which skips on a
  case-sensitive filesystem), and the job now takes the suite's time, not two files' (the
  suite is about two and a half minutes on the maintainer's laptop). Version unchanged
  (1.2.2).
  Its own CI run (46084350112) measured it: dashboard (3.12), under pandas 3.1.1, pyarrow
  26.0.1, Streamlit 1.67.0 and anthropic 2.14.0 (the MCP SDK imported), passed 1524 tests with 1
  skipped; dashboard (3.9), under Streamlit 1.50.0, pyarrow 21.0.0 and anthropic 0.125.0 (the MCP
  SDK not installed), passed 1504 with 2 skipped.
- **CLAUDE.md's history moved here (week 8, `docs/lean-claude-md`, after v1.2.2)** — the
  `## Current state` section of `CLAUDE.md` had grown to 153 KB, 131 KB of it one bullet for
  each change since v0.3.0 with its reviews. Every one of those bullets, except `Next` and the
  counts line, is above word for word; `CLAUDE.md` keeps a releases table, one line for each
  change on `main` since the last release, the maintainer's standing decisions, what is known
  and left as it is, and `Next`. A script compared the two files against `origin/main`'s
  `CLAUDE.md` and found every bullet intact. Nothing else changed: no code, test or other
  document but a pointer in `CONTRIBUTING.md`. From here a merged PR gets one line in
  `CLAUDE.md` and a bullet appended at the end of this file, with no grouping by release.
  Version unchanged (1.2.2).
- **The README's first screen and a new demo GIF (week 8, `docs/readme-first-screen`, after
  v1.2.2)** — a visitor saw the title, four badges and "What this is", with the GIF three
  screens down in Quickstart and the headline result further still. Everything above `## What
  this is` is now the first screen: three sentences on what the project is, the GIF with its
  caption, five bullets, one paragraph with the rule tier's precision and recall, the
  circularity caveat and the held-out measurement (6 of the 43 against 0.86 by chance), and a
  contents line linking every section. The Mermaid diagram moved to the top of `Design
  decisions`; the ASCII diagram stays. Three tests hold it: the first screen quotes the measured
  precision, recall and the circularity caveat and carries the GIF; every contents link reaches a
  heading by GitHub's slug rule; and the first screen carries the held-out figures. `docs/demo.gif` was
  recorded again on 2026-12-01 in a browser through an extension's recorder with its overlays
  off: scripted clicks against the default synthetic ledger and a copy of the review database,
  the reviewer `demo.reviewer`, the note on screen written by the real API on 2026-09-23, no API
  call made. It shows the riskiest entry opened, Escalate chosen with a short note, the decision
  recorded, the form cleared to no choice and the new row in the history (1485 x 812, 16
  frames, about 21 seconds, 2.5 MB; the old one, 1.46 MB, predated v1.0.0's tie fix). Two
  wording fixes from the review: the intro and the bullets no longer read as if every flag gets a
  note and a decision (notes are written on request, and a flag may stay undecided), and `Design
  decisions` now points at the diagram under `What this is`. No code or figure changed; three tests were added.
  Version unchanged (1.2.2).
- **Version 1.3.0 (`release/v1.3.0`, after v1.2.2)** — the release of everything on `main`
  since v1.2.2: #39, #41 to #48, as `git log --first-parent v1.2.2..e2c4de3` gives them (#39
  `7f276f1`, record the v1.2.2 tag in CLAUDE.md; #41 `4bb2d63`, `CHANGELOG.md` and two issue
  templates; #42 `52a3257`, refuse `benford --by` on a column the ledger lacks in one line;
  #43 `1d75097`, test the MCP server's untested parts and fail CI under a coverage floor; #44
  `94fb3e2`, type-check the package with mypy in CI; #45 `ac61c0c`, speed up the digit-entropy
  feature and the duplicate test, outputs unchanged; #46 `8174443`, run the whole suite in
  CI's dashboard job with every extra installed; #47 `44dc466`, move CLAUDE.md's history into
  this file; #48 `e2c4de3`, a README first screen and a demo GIF of the dashboard). It bumps the version in `pyproject.toml` and
  `ledgerlens/__init__.py`, renames the changelog's `Unreleased` section to `[1.3.0] -
  2026-12-01` with each line's PR number (a new empty `Unreleased` above it), adds the week 8
  line's `(v1.3.0)` to the README's roadmap, and records the release in CLAUDE.md's table
  (the tag's commit is recorded by the next PR that touches that file). No other code
  changes. The version is the maintainer's choice: the release adds type information, so it is a
  minor one.
- **The realistic generator, its activity file and its report (week 7, PR A,
  `week7/realistic-generator`, after v1.3.0)** — the first of week 7's PRs. The synthetic
  generator writes two-line entries only, so every published figure was measured on tidier books
  than any company keeps. `src/ledgerlens/realistic.py` gives `generate_realistic_ledger`: the
  ordinary ledger for a seed, frame for frame, plus multi-line activity from its own random
  streams, numbered after every ordinary entry as the held-out archetypes are. Ten kinds
  (`RealisticActivity`): payroll runs, month-end allocations, sales invoices and vendor bills
  (with the monthly sales tax and the recurring insurance and software bills), partial
  payments, accruals and their reversals, corrections, suspense and intercompany entries. Every
  one is legitimate, labelled normal, on business days and hours, keyed by the ordinary user
  mix, balanced, and clear of the anomaly archetypes' fingerprints; a range with no room for a
  kind leaves it out with an `ActivitySkipped` warning. `generate --realistic` writes
  `realistic-ledger.csv`, `realistic-labels.csv` and `realistic-activity.csv` and prints the
  entries added and the mean lines per entry; without `--seed` it uses `REALISTIC_SEED`
  (20261202, to be generated with once, after a freeze; a conftest guard fails any test that
  does until then), and with `--held-out` it refuses in one `error:` line before writing.
  `test` and `score` take `--activity`: `ingest.load_activity` reads the file as the labels are
  read, `evaluate.check_activity` refuses one that does not cover exactly the ledger's entries
  (a `refused:` line, as for labels), and `evaluate.flags_by_activity` prints, per kind, the
  entries, the flagged, the rate and the tests that flagged them, after everything else the
  command prints. The activity is evaluation only (rule 2): no detection code reads it, and
  without `--activity` every output is what it was. README, CHANGELOG and CLAUDE.md say what is
  new and that the measurement is still to come, and no figure from a realistic ledger is
  quoted anywhere. Version unchanged (1.3.0).
- **The multi-line reading (week 7, PR B, `week7/multi-line-reading`, after v1.3.0)** — the
  fixes for entries of more than two lines, the first part. Every synthetic ledger was two-line,
  and there three readings gave what a question about the entry asks; on a longer entry they did
  not. JET-08 read an entry's whole set of debit accounts against its whole set of credit
  accounts as one string, so every payroll run and allocation was a combination seen once,
  however common each of its pairs; the model's `account_pair_freq`, `debit_account_freq` and
  `credit_account_freq` frequency-encoded the same strings; `amount_z_in_account` compared the
  entry's total with a baseline of lines; and `ingest.entry_level` took an entry's description,
  source, user, dates and times from whichever line the file listed first. Now an entry of more
  than two lines, with an account on each side and no line carrying both a debit and a credit,
  is read by its pairs (`jets._entry_account_pairs`: one row per distinct debit account and
  credit account, `by_pairs` true). JET-08 counts such a pair by the entries holding it and
  flags the entry once when any of its pairs occurs in `max_occurrences` entries or fewer (3,
  unchanged, not swept again), the reason naming each rare pair in pair order, joined by "; ".
  Its pair frequency is the share, among the entries holding a pair, of those holding its
  rarest pair; each side's frequency the share of entries holding its rarest account there; and
  `amount_z_in_account` measures its largest line, the line whose account it already used,
  capped at the entry's amount (a negative debit or credit can make a line larger than its
  entry: one that debits 100 and credits 150 and -50 has a line of 150 on a side whose total is
  100). Every other entry (two lines or fewer, lines on one side only, or a line on both sides)
  keeps every reading it had, computed as it was: JET-08's flag in the same words (a missing
  side still printed as `<NA>`), the three frequencies by its strings over every entry, its size
  its amount. Where an entry read by its pairs counts the entries holding a pair or an account,
  such an entry counts once, by its string. So a two-line ledger reads as before by
  construction. `entry_level` sorts the lines by `line_no` before grouping (stable, so a
  repeated number keeps the file's order). JET-07 keeps `_entry_pairs`, by design. One thing
  differs for an entry not read by pairs: JET-08's flags come in id order, where the set reading
  put an entry with credit lines only after all the others (no ledger the generator writes has
  one). And a file that lists an entry's lines out of `line_no` order, with lines that differ in
  description, source, user or time, now gives the entry its line 1's (JET-07's description
  match, the summary and the narration among the readers).
  How it got there. The first commit read every entry with an account on each side by its pairs,
  a two-line one included (its one pair is its set of accounts), and kept the set reading only
  for an entry with one side. It capped the largest line because the measured held-out ledger's
  `JE-2025-005094` (debits 164.46, credits -318.14) moved uncapped. Ruled before review: an entry
  with one side only keeps every reading, its sides' frequencies and its size too (a two-line
  entry of two debit lines is a two-line entry). The review (one reviewer, scratch clone) found
  two important problems and six minor ones. Important: a two-line entry whose line carries both
  a positive debit and a positive credit (`prepare` accepts it) was read by its pairs, which
  changed its JET-08 reason, its size and other entries' frequencies, where comments said no
  two-line entry could move; ruled that only an entry of more than two lines with no such line
  is read by pairs, every other keeping the old reading in full and counting once by its
  string, so the condition holds by construction. And the CHANGELOG and methodology said nothing
  changes on a ledger of one-debit-one-credit entries, which a file listing lines out of order
  contradicts; reworded. Minor: the one-sided bullet's exception (flag order); the per-entry loop
  that built JET-08's reasons, about six times slower on a ledger where most pairs are rare (10.2
  s against 1.7 s for 97,582 flags on 100,000 entries; now 1.3 s, the single-pair reasons built
  for every row at once), and `_entry_pairs` computed twice by `build_features` (now once and
  passed in); the cap's documented reason (the held-out entry takes the one-sided rule now; the
  two-sided case above is cited) and the pair frequency's denominator; a largest-line test whose
  eight equal lines could not tell the largest line from any other or the mean; a test module
  importing another (the 59b12e8 copies are now a conftest fixture, `set_reading`); and the
  flagged total's move missing from the CHANGELOG. All fixed.
  The condition is held by tests that compare with the copies of the old code: JET-08's flags
  at four settings and the four columns, to the last bit, on the default ledger, the measured
  held-out ledger, the held-out ledger of the first development seed and the ordinary ledgers of
  the other three (a session fixture, `two_line_ledgers`); and, on hand-built ledgers, every
  entry not read by pairs (one-sided, both-columns of two and four lines, two-line) beside
  entries that are. A scratch comparison from a worktree of `72c3570` (`test --labels --top 25
  --out`, `score --labels --out`, `summary` in three formats and with a materiality, `report`
  with and without the model, on the default and held-out ledgers, and `test` and `score` on
  the four development-seed ledgers) printed the same bytes on 3.12, as the first commit's had on
  3.9 and 3.12, and the workpapers matched cell for cell but for the time they were prepared. On
  a ledger of 100,569 two-line entries (one run each, 3.12) `test` took 5.48 s where it took 5.46
  s and `score` 8.97 s where it took 8.60 s, with the same bytes printed (`build_features` 1.69 s
  against 1.61 s, JET-08 1.34 s against 1.30 s, `entry_level` 0.062 s against 0.046 s a call; the
  first commit's figures, 5.56 s and 9.18 s against 5.41 s and 8.90 s, were single runs on that
  ledger too, where few pairs are rare, so the loop never showed; the one-sided ruling's commit
  took 11.50 s for `score`, computing `_entry_pairs` twice). On the recorded QuickBooks quarter
  JET-08 flags 75 entries where it flagged 79, and 77 of the 116 entries are flagged where 81
  were: four invoices of four or five lines are no longer flagged, every two-line entry's flag
  is what it was, and 13 reasons changed, all on longer entries. The tier table's "rules only"
  row reads 75 (was 79) and "neither" 39 (was 35); the model's budget holds the same two
  entries, and other entries' model scores moved. `tests/test_cli.py` and the README pin the new
  figures. Ten new tests (five in `test_jets.py`, four in `test_features.py`, one in
  `test_ingest.py`): seven fail on `72c3570`, and the other three (the two equality tests and
  the capped line) pass there, since they pin what may not move; three fail on the one-sided
  ruling's commit (the allocation's pairs, the entries not read by pairs, the rarest pair). Mutants, one at a time on a scratch copy, each
  killed by a named test: 14 of the first commit (one, the pairs ordered by credit account first,
  survived the first run, and the reason test gained a case for it), eight of the one-sided
  ruling's, and 13 of this round's (two-line entries or a both-columns line read by pairs, every
  entry counted by holders in JET-08, a comma between pairs, only the first rare pair named,
  other entries' pair frequency by their rarest pair, other entries counted by their accounts or
  not at all, other entries sized by their largest line, sizing by the mean line or the first
  line, the cap dropped, a share by the reciprocal; two survived their first run, and the tests
  gained a common pair that only the old count keeps rare and shares that differ in the last bit
  from a multiplication). `docs/methodology.md` has a section on entries of more than two lines,
  and `docs/tuning.md` a paragraph under JET-08's sweep. Version unchanged (1.3.0).
- **The stopping-rule review (week 7, PR B, `week7/multi-line-reading`, after v1.3.0)** — every
  test and model feature read against the design's rule (a different answer for an entry only
  because it has more than two lines), on the realistic ledgers of the four development seeds
  only; the measurement seed was not generated. None misreads a multi-line entry beyond JET-08
  and the four features already fixed in this branch: nine of the twelve tests and fifteen of
  the sixteen features read the entry; JET-05, JET-09, JET-11 and `amount_z_in_account` read
  lines by design. A high flag rate is a finding: JET-11 flags a third of the allocations and
  the entries then typed as sales invoices, 23 on three seeds and 24 on seed 202 (on every
  seed 23 of them were the monthly sales tax remittances, which #51 had typed as invoices:
  corrected in the pre-freeze review below, where they became a kind of their own; the 24th, on
  seed 202, is a real invoice), JET-12 a few manual entries, and the other tests none of the
  realistic entries; changed nothing. (Until the measurement's PR this bullet said 23 on every
  seed, all of them remittances, and that this PR had typed them.) `docs/realistic.md` holds the rule, one row per
  test and feature, the development figures (labelled as not the measurement) and the known
  simplifications of the realistic ledger. Three tests pin the page (every verdict says no misreading or names the earlier fix; the figures carry
  their label, caveat and four seeds) and two differential tests show JET-05 and JET-11 flag a
  line alike in a two-line and a longer entry; no change to `src/`. Version
  unchanged (1.3.0).
- **The registration of the realistic measurement (week 7, PR C, `week7/realistic-registration`,
  after v1.3.0)** — `docs/realistic.md` gains a Registration section written before anything is
  measured: the seed (`REALISTIC_SEED`, 20261202, never generated with), the two ledgers
  (the realistic and the ordinary of the same seed), the `generate`, `test` and `score`
  commands, every figure to be reported and how it is read (flags on the realistic activity as
  false positives of two kinds, from multi-line handling and from ordinary keying patterns),
  the environment (a worktree of `realistic-freeze`, both Pythons, byte-identical outputs,
  sha256 recorded), and the caveat that travels with each figure. CLAUDE.md has rule 11, the
  parallel of rule 10; the README's limitation points at the registration. One test,
  `test_the_registration_is_complete`, fails on the page without the section and passes with it;
  no change to `src/`. Version unchanged (1.3.0).
- **The pre-freeze review (week 7, PR C, `week7/realistic-registration`, after v1.3.0)** — one
  round of fixes before the `realistic-freeze` tag, after which `src/` cannot change until the
  measurement is merged. Nine findings, each ruled on before it was fixed.
  1. JET-08 and the pair features on a mixed ledger (important). An entry kept on the old
  reading counted its pair by whole-account-set strings, so a two-line entry ignored the
  longer entries holding its pair while those counted it: a hand-built two-line `1200>4000`
  sale was flagged "occurs only 1 time(s)" while eleven entries held the pair, and on the
  recorded QuickBooks quarter `QBO-Invoice-16` and `-34` read "occurs only 2 time(s)" where four
  entries hold it. Ruled: an entry with one account on each side (`jets._one_account`) is
  counted, and judged, by the pair's holders, longer entries included, and a side of one
  account in `debit_account_freq` and `credit_account_freq` by the entries whose side holds it;
  only a one-sided entry's pair and a side of several accounts (a two-line entry with a line on
  both sides) keep whole-string counting. Read here: a one-sided entry's one-account side is
  such a side too (the share of entries whose side holds it), and its missing side keeps the
  share with none there. On a two-line ledger the holders are the whole-string count, so the
  two equality tests against the copies of the old code pass unchanged. On the recorded quarter
  JET-08 now flags 73 entries (75 after #52, 79 before it) and 75 of the 116 are flagged (77,
  81): `QBO-Invoice-16` and `-34` are no longer flagged, two two-line invoices' reasons give 2
  and 3 where they gave 1 (`-27`, `-69`), the tier table reads "rules only" 73 and "neither" 41,
  eight two-line entries' pair frequency moved, and the model's budget holds the same two
  entries. On the four development seeds' realistic ledgers every rule flag is what it was
  (the whole flag frame), while `account_pair_freq` moved on 1,643 to 1,730 entries a seed
  (1,657 on seed 101) and each side's frequency on 941 to 2,722, so the model's scores move
  there. Three new tests: the hand-built sale and the model's shares for the same shape, both
  failing on `b6b64e5`, and a two-line entry with a line on both sides whose whole string an
  entry read by pairs shares, which passes there (it pins the whole-string count that stays).
  Two mixed-ledger tests that pinned the old count were rewritten to the ruling. Mutants, one at
  a time on a scratch copy, each killed by a named test: one-pair entries counted by their
  string in JET-08; every entry counted by holders, in JET-08, in the pair share and in the
  side shares; a side of any number of accounts taken as one; and the pair and the side shares
  each by their strings again (the every-entry-by-holders mutant survived the first run, and
  the third test was added for it). `tests/test_cli.py`, the README, the CHANGELOG (old and new
  values) and `docs/methodology.md` say the new count.
  2. Remittances typed as invoices and payroll (important). `realistic.py` typed the monthly
  sales tax remittances `sales_invoice` and the payroll remittances `payroll`, and
  `docs/realistic.md` and this log (the bullet above) called the 23 JET-11 flags on them
  sales invoices. Now `RealisticActivity.REMITTANCE` (`remittance`), placed in `ALL` after the
  documents whose liabilities it pays and before the partial payments; `REALISTIC_MIX` gives
  payroll 48, sales invoices 900 and remittances 46; a remittance is posted from the source of
  the kind it pays (`_post`'s `pays`), and the recipes are run in `_RECIPES`' order, the order
  they always ran in. Only the label moved: on seeds 101 and 202 the generated ledger's digest,
  its lines and labels written as CSV, and the activity file's entry ids are what they were. A
  range that ends before a month's remittance falls due leaves it owed, with no warning, as
  before. `test_remittances_are_their_own_kind` is new and the realistic tests that read
  remittances read them by their kind; mutants (either remittance typed as before, a
  remittance keyed as a manual entry, the kind placed after the partial payments, the recipes
  run in another order) are each killed by a named test.
  3. The registration's grouping of JET-11 (important). The registration filed JET-11 under
  "multi-line handling" while the findings said its flags would be the same in a two-line
  entry. Kept the design's two groups and their tests; the registration now says plainly that
  a group names which tests raised a flag, not why, and that a cause is claimed only with the
  stopping rule's evidence; the development seeds' JET-11 flags (the insurance allocations'
  credit against account 6300's itemised bill lines, and the sales tax remittances) are recorded
  as a development observation. `test_the_registration_is_complete` pins the new sentences.
  4 to 8 (minor). Rule 11, in CLAUDE.md and the registration, excepts the version string the
  measurement's pull request raises in `src/ledgerlens/__init__.py`; the registration says the
  measurement's commit deletes `test_the_measurement_seed_is_guarded` with the guard, and that
  every command runs from the root of the tag's worktree; the README says the measurement is
  registered; the JET-12 finding names the allocations (4 or 5 on each seed).
  9. A dress rehearsal (recommendation, ruled in).
  `test_a_rehearsal_of_the_measurement_prints_what_it_printed_on_a_mac` generates the realistic
  ledger of development seed 101 over the default range through the CLI and pins its
  `ledger_digest`, the activity file's sha256, and the sha256 of the exact text `test` and
  `score` print with `--labels` and `--activity`, run in process as `tests/test_limitations.py`
  runs the held-out measurement; the values were computed on the Mac in both venvs, which
  printed the same bytes, and CI's Linux jobs run it on every push, so a tie ordered
  differently there shows before the freeze. The default range takes under two seconds.
  The development figures in `docs/realistic.md` were recomputed from the four development
  seeds: item 2 moves the payroll, sales invoice and remittance rows, item 1 no row. From a
  worktree of `6174a46`, `test --labels --top 25 --out`, `score --labels --out`, `summary` in
  three formats and without labels, and `report` with and without the model, on the default
  and held-out ledgers, printed the same bytes as this branch on 3.9 and 3.12 (the output
  folder's name aside), the generated CSVs were identical, and the workpapers matched cell for
  cell. Version unchanged (1.3.0).
- **The realistic measurement, and version 1.4.0 (week 7, PR D, `week7/realistic-measurement`,
  after v1.3.0)** — the measurement `docs/realistic.md` registered, made once, and the release of
  week 7. On 2026-12-02 at 16:55 UTC, from a git worktree of `realistic-freeze` (`23429c3`) in a
  scratch directory, with `PYTHONPATH` set to its `src`, in one shell for each Python: the
  environment recorded (`which ledgerlens`, the worktree clean and at the tag, `ledgerlens`
  imported from it, Python 3.12.0 with numpy 2.5.3, pandas 3.0.6, scikit-learn 1.9.1 and pyarrow
  25.0.1; Python 3.9.6 with 2.0.2, 2.3.3, 1.6.1 and 21.0.0), `out/` confirmed ignored, each
  ledger generated once in 3.12 (the realistic ledger M by `generate --realistic`, the ordinary
  ledger O of the same seed by `generate --seed 20261202`), the five files' sha256 and both
  `ledger_digest`s recorded, the strip-and-compare run on the two files as written (M without
  its 2,262 added entries is O, row for row, byte for byte and digest for digest), and `test`
  and `score` run on both in 3.12 and then in 3.9, which checked the files' sha256 first and
  generated nothing. All four outputs were byte-identical across the two Pythons, stderr empty,
  exit status 0. The records (both shells' logs, every output, the hashes and the scripts) are
  kept outside the repository. Read as registered, each figure with the caveat registered for
  it, "The realistic activity is multi-line business a company's books hold (payroll,
  allocations, invoices, bills, payments, accruals, corrections, suspense and intercompany
  amounts), drawn by one generator. These figures are one seed of patterns written for this
  project: not real books, and no evidence about any company's.": M has 7,471
  entries, 20,836 lines and 2.79 lines per entry, O 5,209, 10,418 and 2.00; the rule tier's
  precision is 0.487 on M and 0.839 on O, recall 1.000 on both and 1.0 for each archetype; on
  the ordinary entries JET-09 flags 2 on M where it flags 4 on O and JET-11 21 where 8, the other
  ten tests as many; on the added activity JET-11 flags 24 allocations and 23 remittances and
  JET-12 5 allocations, 1 accrual, 3 corrections, 1 suspense and 3 intercompany entries, no other
  test any, and no cause is claimed; on M the model drops neither `n_lines` nor
  `posting_lag_days`; the tier segments sit beside budgets of 149 entries on M and 104 on O; and
  the model's top 25, 50, 100 and 200 hold 0, 1, 5 and 11 anomalies on M against 18, 23, 27 and
  36 on O. `docs/realistic.md` gains the measurement (the reading, the environment with machine
  paths rendered generically, and every output pasted whole, trailing spaces kept) and
  disclosures: the comment above `REALISTIC_SEED` in `src/ledgerlens/realistic.py` still says the
  tests fail if anything generates with the seed, untrue once the guard went, and left as it is
  because `src/` is frozen until the measurement is merged (the same sentence above
  `HELD_OUT_SEED` has stood since the held-out measurement). The README gains "The realistic
  ledger" after the held-out ledger, its figures in tables beside the realistic caveat and the
  detection and model-tier caveats in their one wording; its Quickstart paragraph, the second
  tier's sentence on the two constant features, the roadmap (week 7 done, packaging next) and
  the two-line limitation are rewritten, and the first screen is unchanged. Tests: the conftest
  guard and `test_the_measurement_seed_is_guarded` are removed, as registered, and the
  measured ledgers are the session fixtures `realistic_raw` and `realistic_ordinary_raw`.
  `tests/test_realistic_measurement.py` (ten tests) pins both `ledger_digest`s and the sha256 of
  the activity file and the two labels files, repeats the strip-and-compare, runs the two
  `generate` commands and the four `test` and `score` commands again in process from a folder
  laid out as the worktree was, checks that they print nothing on stderr, compares what they
  print with the paste whole, and pins every figure the README quotes and the document's
  reading of them. Run before the paste, the two tests that compare with it failed
  for want of it and the pin test passed; the six README tests failed before the section was
  written. Two slips the last review found are corrected: the changelog's sentence on the
  entries that keep the whole-set reading, which now says, as `docs/methodology.md` does, that
  an entry not read by pairs (two lines or fewer, lines on one side only, or a line carrying
  both a debit and a credit) keeps it where a side holds several accounts or none, and that a
  side of one account is counted by every entry holding that account there (this PR's first
  wording said it of any entry with several accounts on a side, which is not so of an entry of
  more than two lines with an account on each side: that one is read by pairs; corrected in
  its review), and this log's stopping-rule bullet (24 entries typed as sales invoices on seed 202, one
  of them a real invoice, and #51, not that PR, typed the remittances). A review of the
  measurement's commit found the measurement intact and the paste byte for byte the records,
  and two important and four minor text fixes, all made before the push: the changelog
  sentence above; the README's re-ranker headline and its multi-line limitation, which now give
  the realistic ledger's anomalies at all four cuts beside the ordinary ledger's, as counts,
  with the realistic caveat; the limitation saying what was fixed for longer entries and naming
  all three simplifications; a test comment that said only the fixtures build the measured
  ledgers (the reproduction test's run of `generate` does too); the environment blocks, which
  had dropped the script's `(end of status)` marker, rendered again from the shells' logs with
  only the paths and the tab changed; and the reproduction test, which now checks stderr and the
  labels files' sha256. The release: version
  1.4.0 in `pyproject.toml` and `ledgerlens/__init__.py` (`git diff realistic-freeze -- src
  app.py` shows that line and nothing else), the changelog's `Unreleased` renamed `[1.4.0] -
  2026-12-02` with each line's PR number and a new empty `Unreleased` above it, and CLAUDE.md's
  table, rule 11, `Next` and counts. Everything on `main` since v1.3.0, as `git log
  --first-parent v1.3.0..23429c3` gives it: #51 `72c3570`, the realistic generator and its
  activity report; #52 `6174a46`, the multi-line reading; #53 `23429c3`, the pre-freeze review
  and the registration; and this PR. The lines CLAUDE.md held under "On `main` since v1.3.0",
  moved here at the release:
  - The realistic generator and its activity report (week 7, PR A): `generate --realistic`
    writes `realistic-ledger.csv`, `realistic-labels.csv` and `realistic-activity.csv`, and
    `test` and `score` take `--activity` to print the flags by activity type. The default and
    held-out ledgers and every output without `--activity` are unchanged; the measurement is
    still to come.
  - The multi-line reading (week 7, PR B, `week7/multi-line-reading`): an entry of more than two
    lines, with an account on each side and no line carrying both a debit and a credit, is read
    by its pairs (each debit account against each credit account): JET-08 counts a pair by the
    entries holding it and flags the entry once when any pair is rare, threshold unchanged; the
    model's pair features take its rarest pair or account and `amount_z_in_account` its largest
    line, capped at the entry's amount. Every other entry keeps every reading it had and counts
    once, by its string; `entry_level` takes first fields from the lowest `line_no`. Two-line
    ledgers read as before by construction (tests compare with copies of the old code); on the
    recorded QuickBooks quarter JET-08 flags 75 entries where it flagged 79. `docs/realistic.md`
    reviews every test and feature against the stopping rule on the development seeds: none
    other misreads a multi-line entry.
  - The registration of the realistic measurement (week 7, PR C, `week7/realistic-registration`):
    `docs/realistic.md` says, before anything is measured, which two ledgers are measured on
    `REALISTIC_SEED` (the realistic ledger and the ordinary one of the same seed), the commands,
    every figure reported and how each is read (false positives in two groups on the realistic
    activity, a group naming which tests raised a flag, not why), the environment and the caveat;
    rule 11 below protects it. Nothing has been generated with the seed. With it, the pre-freeze
    review's code changes: JET-08 and the model's pair features count an entry with one account
    on each side by every entry holding its pair, longer entries included, and a side of one
    account by every entry holding it there (on the recorded QuickBooks quarter JET-08 now flags
    73 entries, 75 of the 116 flagged); the monthly payroll and sales tax remittances are their
    own activity kind (`remittance`), with no generated line or label changed; and a test
    rehearses the measurement's `test` and `score` on a development seed's realistic ledger, so
    CI's Linux jobs show any difference before the freeze.
- **The v1.4.0 tag recorded (`docs/record-v1.4.0`, after v1.4.0)** — v1.4.0 is #51 to #53 and
  the measurement with the version bump (#54 `week7/realistic-measurement`, squash-merged
  2026-12-09 as `95b5eb2`, its tree that of `5718877`, the reviewed head), tagged on `95b5eb2`
  (annotated, once `main`'s CI on it was green on all seven checks; the release published
  2026-12-09 22:06 UTC) with the notes reviewed for claims on 2026-12-02. The bump could
  not name its own squash-merge commit or know the day its release would be published:
  CLAUDE.md's row said "to be recorded", and it and the changelog's `[1.4.0]` heading gave
  2026-12-02, the day #54 was opened. This records the commit and corrects the day to
  2026-12-09 in both, as CLAUDE.md's bump recipe says. Documentation only; version unchanged
  (1.4.0).
- **The seed comments corrected (`fix/stale-seed-comments`, after v1.4.0)** — the comments above
  `REALISTIC_SEED` (`realistic.py`) and `HELD_OUT_SEED` (`generate.py`) said the tests "fail if
  anything generates with this one". That stopped being so when each measurement removed its
  guard from `tests/conftest.py`; the realistic one was found while `src/` was frozen (rule 11),
  so it was disclosed in `docs/realistic.md` and in the v1.4.0 release notes and left, and
  CLAUDE.md listed both under "Known and left as they are". Each comment now says the tests
  failed on the seed until its measurement, and that since it session fixtures regenerate the
  measured ledgers from the seed, each pinned by its digest (`held_out_raw`; `realistic_raw` and
  `realistic_ordinary_raw`). The disclosure in `docs/realistic.md` stays as it was written, with
  a note that the comments were corrected; CLAUDE.md's known-and-left entry goes. Comments and
  documentation only: no generated ledger, output or figure changes; version unchanged
  (1.4.0).
- **The public docs corrected (`docs/truth-pass`, after v1.4.0)** — a review of the whole project
  on 2026-12-23 gave `ledgerlens test` a CSV laid out as an accounting system exports one: it was
  refused with all fourteen columns named as missing, and nowhere did the README say what the
  columns are. "Use your own ledger" now lists each with what it holds and which tests read it, an
  example entry, what is refused and what is not. Tests hold the table to `REQUIRED_COLUMNS`,
  `ACCOUNT_TYPES` and `SOURCES`, load the example, and find which columns may be blank from the
  loader itself. Writing it found that `source` and `account_type` are compared exactly and never
  checked: on the default ledger with its sources in lower case JET-05 and JET-12 raise nothing,
  and with `Revenue` written `Income` JET-05 raises nothing, in both cases with no message. That
  is documented and pinned by a test here, not changed: it is the importer's to settle. Also
  corrected: the README still called the held-out measurement "the explicit goal of the next
  milestone" beside the section that reports it (made in v1.1.0); its introduction to the
  narrative layer was not about what the layer does; and `schema.py`'s docstring said
  a CSV "only has to be mapped once, in the ingest layer", where nothing maps one. No
  detection code, output or figure changes; version unchanged (1.4.0).
- **Verify before done** (#55, `.cursor/skills/verify-before-done/`, no product change) — a
  coding agent cannot call a change done from a unit test or a description of the page.
  The skill's `scripts/verify.py prove` generates the ordinary synthetic ledger (default
  seed, no `--held-out`, no `--realistic`, no `--seed`) into a home outside the checkout,
  starts Streamlit there so the sidebar defaults are that ledger, and drives the review
  loop in headless Chrome: the entry the queue opens, the flag reason, Escalate under
  `verify.reviewer`, the append-only history, and a read-only read of the one `decisions`
  row. It also saves `ledgerlens test --labels` and screenshots of the tier, Benford and
  detection-quality tabs. Write narrative and QuickBooks are not driven: both need a
  credential, and none is invented.
  The first draft was written and run on Linux, and its review before the merge found what
  follows, each fixed and, but for the screenshots, held by `tests/test_verify_skill.py`, which
  opens no browser and starts no dashboard. Cleanup with no run recorded ran `rm -rf` on
  whatever `LEDGERLENS_VERIFY_HOME` named, a home folder included, checking only that it was
  outside the checkout: launch now takes a new or an empty folder and marks it, and
  cleanup deletes only a marked one, never the home folder, the root, a link, the checkout or a
  folder that holds one of them. On macOS it could not recognise its own server, because it read
  `/proc`, so it left the dashboard running: `ps` and `lsof` answer there, and when the
  system will not say whose process it is, nothing is stopped and nothing deleted. A `prove`
  refused because another run was live went on to clean that run up. An evidence folder
  with an earlier run's files could supply this run's proof, so it must be empty. Nothing said
  which checkout's `ledgerlens` was under test, so in a worktree a shared virtualenv's editable
  install could have proved other code: doctor names the file and fails on one outside
  this checkout. The first run on macOS passed with blank tables, no Benford chart and
  no choice visible in the form, since each picture was taken before the page had drawn:
  a screenshot now waits for every table on the tab to be painted, for the chart, and for
  two identical pictures in a row, in a window tall enough for the entry, its reasons and the form.
  Proof goes to `~/.cache/ledgerlens-verify` (a Cursor agent's artifacts folder where there is
  one), and Playwright is the `verify` extra. The dashboard, the CLI and detection are
  untouched. The pictures show one thing to fix apart from this: the Benford tab's chart
  stacks the expected share on the observed one, so the two cannot be compared by eye.
  The reworked `prove` was run on macOS; on Linux only its tests have run, in CI. Version
  unchanged (1.4.0).
- **The Benford chart, side by side** (`fix/benford-chart`) — the dashboard's chart gave
  `st.bar_chart` an observed and an expected column and left its default, which stacks them:
  the bar for a first digit of 1 read about 0.6, the sum of the two shares, and neither could be
  compared with the other by eye. `stack=False` draws them side by side; a test reads it
  from the chart's own specification under Streamlit 1.50 and 1.67. Seen in the first pictures
  the verification skill took (#55) that waited for the chart to be drawn. The figures above
  the chart, the CLI, the workpaper and the MCP tool never used it and are unchanged. Version
  unchanged (1.4.0).
- **A test that could not run says so** (`feat/tests-not-run`) — the first of three pull requests
  that load a ledger as an accounting system exports it (`docs/import-ledger.md`). A test that
  judged nothing raises nothing, and every output read that as clean: on the default ledger with
  noon standing in for the entry times JET-03 raised 0 flags where it raises 9; with the user
  unknown JET-12 raised 396 where it raises 43; and with `manual` for `Manual` or `Income` for
  `Revenue` JET-05 (and JET-12, for the first) raised none, with no message. `jets.coverage` now
  counts, for the five tests that turn on a value a source may not record, the entries each looks
  at and the ones it could not judge, and `run_all` drops its flags on those. An entry with one credit
  known to be manual and to revenue is decided for JET-05, whatever its other lines lack.
  What was not recorded is marked in the ledger itself (`entered_at_basis`, `created_by_known`),
  not in a file beside it, because a file can be lost when the ledger moves; the marks are not
  in the digest, so a ledger's review history does not change with them. They are read strictly:
  one that cannot be read is refused, since taking it for "recorded" is what they are there to
  prevent. In the model tier the affected features stand at the median of the entries that have
  a value, so an entry that lacks one is ranked on the rest and the others keep theirs. The
  JSON summary and the MCP server give `null`, not 0, for a test that did not run. A pull writes
  the marks; one made earlier says only that a time was estimated, so its estimated entries are
  left out of all three keying tests. Review found that JET-05 counted a credit on any day of the
  month, where a date away from the close settles the answer whatever the source is, so it could
  read "not run" with nothing in doubt; it now looks at the credits near a close. It also found that
  `narrate` said nothing of the gaps and sent the stand-in noon and user to the model as facts: the
  prompt now says "not recorded" and names the tests that could not judge the entry, and the
  workpaper's Exceptions sheet says it in place of the time. Left as it is: an unknown source
  counts as a gap for JET-12 even where the user is on the approver list, as the design has it, and
  a recall table over labels still shows 0 for an archetype whose test did not run, below the
  notice that says so. The default, held-out and realistic figures, their digests
  and the stored eval prompts are unchanged, by the tests that pin them. Version unchanged (1.4.0).
- **A ledger as an accounting system exports it** (`feat/import-ledger`) — the second of the three pull
  requests in `docs/import-ledger.md`: `ledgerlens import-ledger EXPORT --map FILE --out LEDGER`, in a
  new module, `importer.py`. A mapping file, read as strictly as a controls file, says which of the
  export's columns is which; `read_rows` takes a CSV or a workbook as it is, and `import_rows` loads
  every row or counts it by kind, compares each total the export prints with the rows above it, writes a
  stand-in with its mark for what the export lacks, and hands the result to `prepare`. The output
  guard is `pull-qbo`'s, plus two reasons of its own: a file the import reads, and a path that has a
  QuickBooks identity beside it. The default ledger, written out in an export's layout and imported
  again, has the same digest and raises the same flags.
  An independent review ran twenty-one inputs that loaded wrong, crashed or were refused for no good
  reason, after the first version's own tests passed. The ones that loaded wrong and said nothing: a
  subtotal labelled in the account column became a line and doubled the ledger, still in balance; a
  day-first file saved by a US spreadsheet had half its dates swapped once `date_format` was given; an
  entry with no number joined the one above it; `1122025` read as 2 November; `1.500` read as
  1.50; ids cut short by a spreadsheet merged; and a memo with a carriage return was written as a
  ledger nothing could open. Each has a test that failed first, and each now stops the import, is read
  right, or is named in the output (the table in the design says which). The ledger is read back and
  compared before it is moved into place. Left as it is: a sign that stands in a column of its own, or a
  credit column printed as negatives, is refused and not read; an entry with no number, on the same
  date as the one above it and with nothing else of its own printed, still joins that entry; and
  `pull-qbo` writes its CSV directly, as before. No detection code changed, so no published figure
  moves. Version unchanged (1.4.0).
- **The dashboard in the package** (`feat/dashboard-command`): the first piece of the packaging.
  `ledgerlens dashboard [LEDGER] [--labels] [--db]` opens the page from an installed copy, where the
  dashboard was a script at the root of the repository that no wheel held. The script became
  `ledgerlens.dashboard.page()`, and a function for each tab; the root `app.py` calls it, so
  `streamlit run app.py` and the verification skill work as before. A script's names are made
  again at every click, and a module's are not: what one run keeps of itself (the controls it has
  drawn, the placeholder its stop is said in) moved into an object made at each call, because the
  sessions of one server share the module. Shared on purpose in a copy, it failed seven of the
  dashboard's tests. The script Streamlit is given stands in a folder with no other module, since that
  folder goes first on the import path. The command sets three of Streamlit's defaults the other way
  (all interfaces, usage statistics, an email prompt at the first start), each only where the
  environment does not already say; `streamlit run app.py` leaves them as they are, and the README
  says so. Labels are never guessed for a ledger that is named.
  The test jobs install no Streamlit, so there the dashboard would count as 373 untested statements
  and take the total under its floor: `coverage report` leaves it out, neither floor moves, and the
  dashboard job counts it for the first time, with a floor of 97. mypy checks it too. What the page
  shows is unchanged, and so is detection. Version unchanged (1.4.0).
- **The package made fit to publish** (`feat/publishable-package`): the second piece of the packaging.
  The distribution is `rio-ledger-lens`, the name decided on 2026-12-23; the command and the import
  stay `ledgerlens`. That name on PyPI is another project's (0.3.0, read on 2026-12-24), with an import
  and a command of the same name, so its page says not to install the two together, and `ledgerlens
  --version`, new, prints which one answers. The page is `docs/pypi.md`, not the README: PyPI draws
  neither the README's Mermaid diagram nor its relative links, and a short page of absolute links goes
  stale less than a rewritten README. It quotes no detection figure. The metadata gained links,
  classifiers (the Pythons CI runs, held to its matrix by a test) and an SPDX license, which needs
  setuptools 77.
  An install has no checkout, so what assumed one changed: the messages for a missing Streamlit or
  Anthropic package name the package, not `-e '.[app]'`, and `ledgerlens-mcp`, which every install has and
  only the `mcp` extra can run, says what it needs where it was a traceback.
  `.github/check_package.py` is run by CI's new `package` job and by `publish.yml` on the very files it
  uploads: every file in the wheel and the source archive must be on a list (a ledger, a database or a
  key in a published package cannot be taken back), then the wheel is installed with the `app` extra in a
  folder with no checkout, and generates, tests, writes a workpaper and draws the dashboard there.
  setuptools adds `tests/test*.py` to a source archive by itself, without the fixtures they need, so
  `MANIFEST.in` leaves the tests out.
  `publish.yml` runs by hand only. PyPI takes only the tag that names the version in `pyproject.toml`; a
  rehearsal on TestPyPI is numbered after its run (`.devN`), so it uses up no version. No token is
  stored: each index trusts this repository, the file's name and an environment (trusted
  publishing). The job that may ask for that key runs nothing from this repository or a dependency; it
  uploads what the build job checked, through one action pinned by commit. The step that settles the
  version is run by the tests for each case; the upload itself is unproven until the first rehearsal,
  which needs the workflow on `main` and the maintainer's accounts. Nothing has been published.
  Detection is unchanged. Version unchanged (1.4.0).
- **The live demo's script** (`feat/live-demo`): the third piece of the packaging, under the decision of
  2026-12-23 that a hosted demo runs on synthetic data only and holds no API key. `demo/app.py` makes
  the default ledger once per server and calls the dashboard's own page with `demo=`, the text of its
  banner, so the demo is the product and not a copy of it. That page draws no path box (a visitor could
  otherwise open the server's files through them), does not read `.env`, and has no button that asks
  Claude for a note: the tests run it on a server that does hold a key. Each visit gets its own review
  database, copied at its first run and cleared a day later, so nobody reads what another visitor typed;
  a reload starts a new one, and the banner says so and asks for nothing private.
  The notes on show are the narrative eval's committed ones, inserted with the time of their run (the
  store's own `save_narrative` would date them the day the server started). One is left out: the eval had
  replaced its entry's description, so it answers a text this ledger does not hold.
  The package is read from the checkout and not installed, because an installed copy would stay as it was
  when a push changes the code the host serves; `demo/requirements.txt` repeats the package's floors and
  the `app` extra's, held to `pyproject.toml` by a test. Run from an environment holding only those, the
  first visit showed a blank page for some twenty seconds while the libraries were first loaded, so the
  script says that it is starting before it imports them.
  Checked in a browser: a decision recorded in one tab, and none in the other. ruff covers `demo/` too.
  It is not hosted yet: that takes the maintainer's account. The dashboard as it was is unchanged, and so
  is detection. Version unchanged (1.4.0).
- **Version 1.5.0 (`release/v1.5.0`, after v1.4.0)** — the release of everything on `main` since v1.4.0:
  #55, #57, #58 and #61 to #67, as `git log --first-parent v1.4.0..a19b981` gives them. The design in
  `docs/import-ledger.md` had it follow the importer's third pull request, the `qbo-journal` preset; on
  the maintainer's word (2026-12-24) it goes out without it, because the preset waits for two exports
  from a sandbox company, and PyPI takes a release's tag only. It is a minor version: it adds commands,
  and what a script may have to change for is in the changelog (the distribution's name, and
  `flags_by_test` being null for a test that did not run). It bumps the version in `pyproject.toml` and
  `ledgerlens/__init__.py`, renames the changelog's `Unreleased` to `[1.5.0] - 2026-12-25` with each
  line's PR number and a new empty `Unreleased` above it, checks off the README's roadmap, and records
  the release in CLAUDE.md's table (the tag's commit is recorded by the next PR that touches that file).
  An independent review read #65 to #67 and the release before it went out, because a version on PyPI
  is never replaced. Fixed on its findings: the PyPI page said that two features send data out, and the
  MCP server is a third (what a tool returns reaches Anthropic through Claude Desktop; the README says
  so too); the package claimed to be independent of the operating system, and it is run on macOS and
  Linux only (`connectors/tokens.py` refuses a folder whose mode it cannot trust, which on Windows is
  every folder); `ledgerlens dashboard` ran a `calendar.py` lying in the folder it was started in, as
  `python -m` does; an old Streamlit or MCP SDK was a traceback; a file cleared in between could stop a
  new visit to the demo, whose banner also said that a reload clears what the server keeps for a day;
  and `publish.yml` sets the built files aside before the check runs other packages' code beside them.
  Left to the maintainer: a `pypi` environment on GitHub that asks for approval, made before the first
  upload, since GitHub otherwise makes it unprotected. Detection is unchanged. CLAUDE.md's lines since
  v1.4.0, moved here at the release:

  - The v1.4.0 tag recorded (#57, `docs/record-v1.4.0`): the table above names its commit, `95b5eb2`,
    and the release's day is corrected to 2026-12-09 there and in the changelog.
  - The seed comments corrected (#58, `fix/stale-seed-comments`): above `REALISTIC_SEED` and
    `HELD_OUT_SEED` they no longer say the tests fail if anything generates with the seed, which
    stopped being so when each measurement removed its guard; they say what the tests do since.
    Comments only.
  - The public docs corrected (#61, `docs/truth-pass`): the README lists the ledger's fourteen columns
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
  - The live demo's script (#67), the third: `demo/app.py` calls `dashboard.page(demo=...)`,
    which draws no path box, reads no `.env` and asks for no note whatever key the server holds. It
    makes the default ledger, shows the eval's committed notes, and gives each visit its own review
    database. It is not hosted yet. The dashboard as it was is unchanged.
- **The narrative eval on `claude-opus-5-6`, and the v1.5.0 tag recorded (`eval/opus-5-6`, after
  v1.5.0)**: the seventeen cases narrated once each on 2026-12-25 (00:46 to 00:47 UTC), 17 requests,
  no API error. What would move the default was written into the report's new "Model notes" and
  pushed first (`1920f72`): every note holds the contract, asserts nothing and invents no number, the
  injection case passes, and at least 16 of 17 pass every check. The result is 16 of 17, the total
  `claude-opus-5` has, with every confidence in its band. The one miss is $49.56 on JE-2024-005043,
  the distance from its amount to the $10,000 limit: right, and not in the entry, so by the rule the
  default stays `claude-opus-5`. The grader, the cases and the prompt are unchanged. All seventeen notes
  were read beside their entries; nothing else in them was found that the entry does not support.
  Found on the way: sixteen of the `claude-opus-5` notes predate the system prompt's sixth rule (added
  in #4, merged about five hours after they were written), which nothing had said. The registration had called
  the prompts the same, so the outcome note corrects it, and `docs/limitations.md` says it too. The
  first run was not repeated under today's prompt. `check_stop_reason` refuses
  `schema_enforcement_failed`, which the API returns from Claude Opus 5.6 on. `other_runs` sets runs
  side by side only where cases, prompts, ledger, grader and case file all match. The demo shows the
  default model's notes only; it had read every committed run, so this one would have replaced the
  notes on show. The tag: v1.5.0 is on `8aff539` (annotated, once `main`'s CI on it was green on all
  eight checks; released 2026-12-25 00:20 UTC, the day the changelog already gave). Detection is
  unchanged.
- **A note's model and time in the workpaper and the MCP entry rows
  (`feature/note-model-and-time`, after v1.5.0)**: until now a workpaper showed a note's text with
  nothing to say what wrote it, and an MCP client had to ask for one entry at a time to learn it.
  `ReviewStore.review_state` gained `narrative_model` and `narrative_generated_at`, read from the row
  of the version it shows, so a note rewritten after a decision never lends its model or its time to the
  text the reviewer read. Both outputs take them from there. In a workpaper a note stored with no
  model reads "unknown model", the dashboard's words, because a blank cell reads as no note; over MCP
  the field stays as stored. A workpaper that shows at least one note says on its Methodology sheet
  that an AI model wrote it (`report.NOTES_NOTE`), and the MCP instructions tell the client to say so
  when it quotes one. The stored rows and the review schema are unchanged, so an older note still
  gives the id requested, not the model the response named (`docs/limitations.md`). Tried on seven of
  the eval's committed notes in a workpaper of the default ledger. Detection is unchanged.
