# The realistic ledger

`ledgerlens generate --realistic` writes the ordinary ledger for a seed plus the multi-line
activity real books hold (payroll runs, allocations, invoices with a tax line, bills, the
monthly remittances of payroll withholdings and sales tax, partial payments, accruals and their
reversals, corrections, suspense and intercompany amounts), all of it labelled normal. This
page records what was reviewed on the development seeds before the realistic ledger is
measured.

## Multi-line reading, reviewed on the development seeds

Every test and model feature was read against one rule, written into the design before any flag
on a realistic ledger was looked at:

> a test or feature misreads an entry when it gives a different answer for that entry only
> because the entry has more than two lines, for example by reading one line where its question
> is about the entry. A high flag rate is a finding, not a defect, and is never a reason to
> change a test. JET-07 gets no reversal-aware change: a same-amount re-post is exactly what it
> is meant to question, and JET-09's per-line counting stays as documented.

The review looked at the code of each, and at its flags on the realistic ledgers of the four
development seeds (20260922, 101, 202 and 303) only. The measurement seed was not generated,
here or in a test. Verdict: **no test or feature misreads a multi-line entry by that rule.**
JET-08 and four features did before the fixes in this branch (they are marked "fixed"); the rest
did not, and nothing was changed in this review.

"Reads the entry" means the question is about the entry as a whole (its total, its accounts, its
header); "reads lines" means the question is about a line, so an entry is judged by what its
lines say.

### The twelve tests

| Test | Reads | With an entry of more than two lines | Misreads it? |
|---|---|---|---|
| `JET-01` | reads the entry | Its total (the larger of total debits and total credits) is tested for a round thousand. | No. The question is about the total, and a two-line entry's total is read the same way. No realistic entry was flagged on any seed. |
| `JET-02` | reads the entry | The entry's weekend flag, from its first line (lowest `line_no`). | No. On the development seeds every line of an entry shares its posting date and entry time (checked once by a script on all four ledgers, not by a test), so the first line is the entry. |
| `JET-03` | reads the entry | The entry's keying hour, from its first line. | No, as JET-02. |
| `JET-04` | reads the entry | The entry's holiday flag, from its first line. | No, as JET-02. |
| `JET-05` | reads lines | A manual credit to a revenue account, near month end, is a question about that line; the entry is flagged once, and the reason quotes the first such line. | No. The line is the question: a test builds the same revenue credit inside a two-line and a four-line entry and gets the same flag and reason. An entry that both credits and debits the same revenue account is flagged for its credit line, once; none occurred on the development seeds. No realistic entry was flagged on any seed. |
| `JET-06` | reads the entry | Its total against the approval limit. | No. The limit is on the entry, and the total is what an approver saw. No realistic entry was flagged on any seed. |
| `JET-07` | reads the entry | Amount, the whole set of debit accounts against the whole set of credit accounts, and the entry's description (its first line's): a re-post repeats all of them. | No. Matching on the whole entry is the question; a multi-line re-post matches itself exactly. No realistic entry was flagged on any seed. |
| `JET-08` | reads the entry | Read by its pairs (each debit account against each credit account), flagged once when any pair is rare, the reason naming each rare pair. | Fixed. Read as one string of every account, each payroll run and allocation was a combination seen once. After the fix no realistic entry is flagged on any seed. |
| `JET-09` | reads lines | Counts the quiet days of each account's lines, so an entry is flagged when any of its lines wakes an account. | No. Documented, and kept per line by design. Its only realistic flag on the development seeds is one intercompany entry on seed 303. |
| `JET-10` | reads the entry | Its total debits against its total credits. | No. Balance is a property of the entry; the generator rounds the cents onto a line, so no realistic entry is unbalanced. |
| `JET-11` | reads lines | Each line against the lines of its own account; the entry is flagged for any line over the threshold, and the reason quotes the line. | No, by design: the test's own docstring says "It judges lines". A test puts the same line in a two-line and a four-line entry of one ledger and both are flagged with the same reason. A high rate on allocations and the sales tax remittances is a finding (below). |
| `JET-12` | reads the entry | Source and keyer from the entry's first line against the approver list. | No. Header fields, constant across an entry's lines on the development seeds. |

### The sixteen model features

| Feature | Reads | With an entry of more than two lines | Misreads it? |
|---|---|---|---|
| `log_amount` | reads the entry | Log of the entry's total. | No. |
| `n_lines` | reads the entry | The entry's line count: the multi-line information itself, no longer constant on the realistic ledger. | No. |
| `hour_sin` | reads the entry | The entry's keying hour, first line. | No. |
| `hour_cos` | reads the entry | As `hour_sin`. | No. |
| `dow_sin` | reads the entry | The entry's weekday, first line. | No. |
| `dow_cos` | reads the entry | As `dow_sin`. | No. |
| `days_to_period_end` | reads the entry | Days from the posting date, first line, to month end. | No. |
| `posting_lag_days` | reads the entry | Posting date less keying date, first line; varies on the realistic ledger and is constant on the ordinary one. | No. |
| `account_pair_freq` | reads the entry | The share of entries holding the entry's rarest pair. | Fixed. It was the frequency of the whole account set as one string. |
| `user_freq` | reads the entry | The keyer's frequency, first line. | No. |
| `source_freq` | reads the entry | The source's frequency, first line. | No. |
| `debit_account_freq` | reads the entry | The share of entries holding the entry's rarest debit account. | Fixed, as `account_pair_freq`. |
| `credit_account_freq` | reads the entry | The share of entries holding the entry's rarest credit account. | Fixed, as `account_pair_freq`. |
| `amount_z_in_account` | reads lines | The entry's largest line (capped at the entry's amount) against the lines of that line's account. | Fixed. It measured the entry's total against a baseline of lines. |
| `round_1000_remainder` | reads the entry | The entry's total modulo 1,000. | No. |
| `digit_entropy` | reads the entry | The digits of the entry's total. | No. |

What the review checked, by a script run once on the four development ledgers (no test enforces it): within an entry no line differs in
posting date, entry time, fiscal year, period, source or keyer; the lines' descriptions do differ
(1,893 entries), which is why an entry's description is its lowest-numbered line's (JET-07 reads
that one).

### Findings that are not misreadings

By the rule a high flag rate is a finding, and nothing was changed for these. On every
development seed:

- JET-11 flags about a third of the allocations (24 of 72 on each seed, on the Insurance line)
  and half the remittances (23 of 46 on each seed: every monthly sales tax remittance, on the
  Sales Tax Payable line, and none of the payroll remittances); of the 900 sales invoices it
  flags one, on seed 202, on Sales Revenue. Until the pre-freeze review this page said the 23
  were sales invoices: the sales tax remittances were typed as invoices then, and are now a kind
  of their own (`remittance`).
  A development observation, not a reading of the measurement: each of these is a line large
  for the baseline of an account the realistic activity itself draws on. An insurance
  allocation credits a month's premium to account 6300 in one line, where the month's bill
  debits it there in four itemised lines; a remittance debits a month's sales tax to Sales Tax
  Payable in one line, where each invoice credits its own tax there. JET-11 judges each line
  against its account's lines, so the same line in a two-line entry would be flagged alike (a
  test shows it), and a remittance is two lines already. They are the false positives the
  measurement will report by activity type.
- JET-12 flags a few allocations (4 or 5 on each seed), accruals, reversals, corrections,
  suspense and intercompany entries (none to 6 of a kind on a seed): manual entries keyed by
  someone outside the approver list, as ordinary manual entries are.
- JET-08, JET-07, JET-01, JET-05, JET-06 and JET-10 flag none of the realistic entries on any
  seed, and payroll runs, vendor bills and partial payments are not flagged by any test.

### Development figures

The realistic activity is multi-line business a company's books hold (payroll, allocations,
invoices, bills, payments, accruals, corrections, suspense and intercompany amounts), drawn by one
generator. These figures are four seeds of that one generator's patterns, written for this project:
not real books, and not the measurement. They are the four development seeds' ledgers, read while
the fixes were developed; they say nothing about what a ledger no one has looked at will show, and
they are not quoted anywhere else. The activity file is evaluation-only and no test reads it.

| Seed | Entries | Realistic entries added | Lines per entry (whole ledger) | Lines per added entry |
|---|---|---|---|---|
| 20260922 | 7,342 | 2,257 | 2.82 | 4.66 |
| 101 | 7,260 | 2,255 | 2.81 | 4.62 |
| 202 | 7,401 | 2,266 | 2.81 | 4.63 |
| 303 | 7,340 | 2,263 | 2.81 | 4.64 |

Flagged entries by activity type, as `ledgerlens test --labels --activity` prints them (the tests
column is the count of flagged entries per test; an entry can be flagged by more than one).
Recomputed in the pre-freeze review, once the remittances were a kind of their own and an entry
of one pair was counted by every entry holding it: the first moved the payroll, sales invoice
and remittance rows, and the second no row:

| Activity | Seed | Entries | Flagged | Tests |
|---|---|---|---|---|
| ordinary | 20260922 | 5,085 | 91 | JET-01 11, JET-02 17, JET-03 9, JET-04 4, JET-05 9, JET-06 8, JET-07 10, JET-08 5, JET-09 4, JET-10 2, JET-11 13, JET-12 43 |
| ordinary | 101 | 5,005 | 94 | JET-01 10, JET-02 17, JET-03 9, JET-04 4, JET-05 8, JET-06 7, JET-07 11, JET-08 10, JET-09 2, JET-10 1, JET-11 13, JET-12 42 |
| ordinary | 202 | 5,135 | 93 | JET-01 11, JET-02 13, JET-03 9, JET-04 6, JET-05 8, JET-06 9, JET-07 10, JET-08 10, JET-09 4, JET-10 2, JET-11 19, JET-12 43 |
| ordinary | 303 | 5,077 | 93 | JET-01 11, JET-02 14, JET-03 9, JET-04 5, JET-05 8, JET-06 10, JET-07 10, JET-08 8, JET-09 2, JET-10 2, JET-11 16, JET-12 48 |
| payroll | all four | 48 | 0 | none |
| allocation | 20260922 | 72 | 29 | JET-11 24, JET-12 5 |
| allocation | 101 | 72 | 27 | JET-11 24, JET-12 5 |
| allocation | 202 | 72 | 28 | JET-11 24, JET-12 5 |
| allocation | 303 | 72 | 27 | JET-11 24, JET-12 4 |
| sales_invoice | 20260922 | 900 | 0 | none |
| sales_invoice | 101 | 900 | 0 | none |
| sales_invoice | 202 | 900 | 1 | JET-11 1 |
| sales_invoice | 303 | 900 | 0 | none |
| vendor_bill | all four | 648 | 0 | none |
| remittance | all four | 46 | 23 | JET-11 23 |
| partial_payment | 20260922 | 245 | 0 | none |
| partial_payment | 101 | 243 | 0 | none |
| partial_payment | 202 | 254 | 0 | none |
| partial_payment | 303 | 251 | 0 | none |
| accrual | 20260922 | 23 | 0 | none |
| accrual | 101 | 23 | 1 | JET-12 1 |
| accrual | 202 | 23 | 1 | JET-12 1 |
| accrual | 303 | 23 | 1 | JET-12 1 |
| accrual_reversal | 20260922 | 23 | 3 | JET-12 3 |
| accrual_reversal | 101 | 23 | 0 | none |
| accrual_reversal | 202 | 23 | 1 | JET-12 1 |
| accrual_reversal | 303 | 23 | 0 | none |
| correction | 20260922 | 60 | 2 | JET-12 2 |
| correction | 101 | 60 | 2 | JET-12 2 |
| correction | 202 | 60 | 2 | JET-12 2 |
| correction | 303 | 60 | 3 | JET-12 3 |
| suspense | 20260922 | 96 | 6 | JET-12 6 |
| suspense | 101 | 96 | 5 | JET-12 5 |
| suspense | 202 | 96 | 3 | JET-12 3 |
| suspense | 303 | 96 | 2 | JET-12 2 |
| intercompany | 20260922 | 96 | 2 | JET-12 2 |
| intercompany | 101 | 96 | 4 | JET-12 4 |
| intercompany | 202 | 96 | 4 | JET-12 4 |
| intercompany | 303 | 96 | 2 | JET-09 1, JET-12 1 |

## Known simplifications of the realistic ledger

Earlier reviews of the generator found these; none was changed, and none matters to a test or a
feature, because no test or feature reads an account balance.

- Invoices and bills that are not paid in pieces stay open, so receivables and payables grow over
  the range.
- The payroll cash account is never funded.
- A late-keyed entry can be keyed after `--end`.

No test or feature reads an account balance: the twelve tests read an entry's amounts, accounts
and header, and a line's amount within its account, and the model's features read the same.

## Registration

This section is written before the measurement and fixes what will be reported and how, so the
figures cannot be shaped after they are seen. The realistic ledger is measured once, on the
held-back seed `REALISTIC_SEED`, which is 20261202. Nothing has been generated with it: no
test, no command, no review. Until the measurement a guard in `tests/conftest.py` fails any
test that generates with it, and the guard is removed in the measurement's commit. The code is
frozen first, under the annotated tag `realistic-freeze`; after the tag no commit touches `src/`
or `app.py` until the measurement is merged, but for the version string in
`src/ledgerlens/__init__.py` that the measurement's own pull request raises, and a defect found
then is disclosed here, not fixed. Whatever the measurement shows, everything registered here
is reported and nothing is regenerated.

### The two ledgers measured

Both are generated once, from the tag, into directories that git ignores (`out/` is in
`.gitignore`; `git check-ignore -v out/realistic-measurement/M` confirms it before anything is
written). Every command on this page is run from the root of the tag's worktree (see The
environment), so its relative paths (`out/...`) are inside that worktree:

- **The realistic ledger (M):**
  `ledgerlens generate --realistic --out-dir out/realistic-measurement/M`. It uses
  `REALISTIC_SEED` by default, and writes `realistic-ledger.csv`, `realistic-labels.csv` and
  `realistic-activity.csv`.
- **The ordinary ledger of the same seed (O):**
  `ledgerlens generate --seed 20261202 --out-dir out/realistic-measurement/O`. Taking the
  realistic activity out of M gives back O, entry for entry, so a difference between the two is
  the activity's alone. That is checked once, on the two files already written, with no third
  generation: M's ordinary entries (everything the activity file marks `ordinary`), stripped of
  the added ones, are compared with O's file, line for line and label for label, as the
  development seeds' test compares them. If they differ, that is reported as found and nothing
  is regenerated: the figures stand, with the difference stated.

Of what `generate` prints, these are quoted as printed (the labels line is not used): from each
of M and O, the `Wrote N lines / M entries to ...` line (the whole ledger's lines and entries),
and from M only, the `Wrote ... activity rows ...: N realistic entries added, X lines per added
entry (the whole ledger: Y)` line. M's mean lines per entry is the
printed `Y`; O's is its lines divided by its entries, both from its own `Wrote` line, stated to
two decimals. No `.controls.json` sits beside either ledger, so both are measured against the
synthetic company's controls. Nothing is tuned on either.

### The commands

On the realistic ledger, with the activity file (evaluation only; detection never reads it):

```
ledgerlens test out/realistic-measurement/M/realistic-ledger.csv --labels out/realistic-measurement/M/realistic-labels.csv --activity out/realistic-measurement/M/realistic-activity.csv
ledgerlens score out/realistic-measurement/M/realistic-ledger.csv --labels out/realistic-measurement/M/realistic-labels.csv --activity out/realistic-measurement/M/realistic-activity.csv
```

On the ordinary ledger, with no activity file (it has none):

```
ledgerlens test out/realistic-measurement/O/ledger.csv --labels out/realistic-measurement/O/labels.csv
ledgerlens score out/realistic-measurement/O/ledger.csv --labels out/realistic-measurement/O/labels.csv
```

### What is reported

Every figure below is reported whatever it is, with the ordinary ledger's beside it.

- **Entries, lines and mean lines per entry** of each ledger, from the two `Wrote` lines above,
  with the count of realistic entries added and their mean lines. The mean is expected to be
  above two, since the realistic ledger is meant to be of multi-line books; whatever it is,
  it is reported and nothing is regenerated.
- **Rule tier:** precision, recall and recall by archetype for the eleven anomaly types, on the
  realistic ledger beside the ordinary ledger's. The eleven archetypes are the old ones, and their
  figures stay partly circular as before (`evaluate.DETECTION_CAVEAT` prints beside them). What
  the added activity does to the tests' answers on the ordinary entries is read from two named
  pairs of figures: M's `ordinary` row of the activity table (entries flagged, per test) against
  O's flagged-entries count and O's `Precision by test` entries column, both printed by
  `test --labels`. The tests that read the population (JET-07, JET-08, JET-09, JET-11) and the
  model can move on those entries; the others cannot. Precision counts every false flag, the
  added entries' included.
- **Flags on the realistic activity by type**, as `test --activity` prints them, read as false
  positives, since every added entry is legitimate and labelled normal. Both `--activity` tables,
  of `test` and of `score`, count rule flags only: the model's flags on the added activity are
  read through the tier comparison below, never by type. The per-type counts are reported as they
  fall, with no judgement of whether a count is high or acceptable. They are reported as rule
  false positives in two groups, the design's two kinds, named before the measurement by the
  tests in them:
  - false positives from **multi-line handling**: JET-08 and JET-11.
  - false positives from **ordinary keying patterns that realistic activity has more of**:
    JET-07, JET-12 and the time-of-keying tests (JET-02, JET-03 and JET-04).
  The groups name which tests raised a flag, not why it was raised: a group's name is no claim
  about the cause of a flag in it. A cause is claimed only with the stopping rule's evidence
  (the same line or entry, in two-line form, answered differently, shown by a test), never from
  a count or from the group a test sits in; without that evidence a flag is reported by its
  test and its activity type only. Any other test that flags an added entry is reported under
  its own name and placed in neither group. What the development seeds showed of JET-11's flags
  (Findings that are not misreadings, above) is a development observation, not how the
  measured flags are read.
- **Model tier:** the tier comparison (flagged by the rules, by the model, by both, by neither)
  and lift on the realistic ledger beside the ordinary ledger's, and whether `n_lines` and
  `posting_lag_days` are still dropped as constant (the model's report lists what it drops). On
  the ordinary ledger both are constant; on the realistic one they are expected to vary. The
  added entries are all normal, so the base rate falls and lift rises at the same precision, and
  the model's budget (the top 2% of entries) grows with the population. So lift is read through
  the `true_anomalies` count at each printed cut (25, 50, 100 and 200), compared as counts
  between the two ledgers, and no single cut is headlined; the tier segments are read against
  each ledger's own budget, which is that ledger's `model only` plus `both` entries from its own
  tier comparison (ties at the cut included, as the model makes them); "read against" means the
  segment counts are reported beside that budget, as printed counts, with no further arithmetic.
- The model tier is not a measurement of detection on legitimate multi-line books: the realistic
  ledger carries no new anomaly type, so its figures are about false positives and about the
  tiers' agreement.

### The caveat that travels with every realistic figure

> The realistic activity is multi-line business a company's books hold (payroll, allocations,
> invoices, bills, payments, accruals, corrections, suspense and intercompany amounts), drawn by
> one generator. These figures are one seed of patterns written for this project: not real
> books, and no evidence about any company's.

That is its one wording, quoted wherever a measured realistic figure appears (the Development
figures above keep their own, different, four-seed wording), and the measurement's README
section will quote it. The existing detection and model-tier caveats print beside the figures
they qualify, as they do everywhere else.

### The environment

Everything runs in one shell, after the tag is checked out as a git worktree and
`export PYTHONPATH=<that worktree>/src` is set (the venvs' editable install is another
checkout's code), with the root of that worktree as the working directory: every relative path
on this page (`out/...`) is inside it, and `git check-ignore` reads its `.gitignore`.
Before anything else the shell records, in each of the two environments, `which ledgerlens`,
and once `git -C <that worktree> status --porcelain` (which must print nothing) and
`git -C <that worktree> rev-parse HEAD`; and one `python -c` line in each environment prints `ledgerlens.__file__`,
`ledgerlens.__version__`, Python, numpy, pandas, scikit-learn and pyarrow's version. There are
two environments, Python 3.9 and Python 3.12. Each ledger is generated once, in the 3.12
environment; the sha256 of every generated file is recorded at generation, and both ledgers'
`ledger_digest` are recorded: the reproduction test rebuilds both ledgers and pins both. Then
`test` and `score` run on those same files in both environments, and their outputs must be
byte-identical across the two Pythons. If any figure differs, that is said, and neither is
chosen.

### After the measurement

The outputs of the commands above are pasted below this registration, as printed and dated, in
the measurement's commit, which also removes the conftest guard and, with it, the test of the
guard (`test_the_measurement_seed_is_guarded` in `tests/test_realistic.py`). The measured
ledgers become session fixtures pinned by their digests, and a test runs the commands again and
compares with what was printed, so a different platform reproduces the figures or fails. Nothing
is tuned on `REALISTIC_SEED`: a threshold, a test or the generator is never changed for what it
shows. A later change that moves the realistic figures labels the new ones "re-measured", never
the figures measured at the freeze. The README's two-line limitation stays as written until
then, and is rewritten once, in the release that carries the measurement.
