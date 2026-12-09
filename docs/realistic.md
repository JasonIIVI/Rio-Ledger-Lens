# The realistic ledger

`ledgerlens generate --realistic` writes the ordinary ledger for a seed plus the multi-line
activity real books hold (payroll runs, allocations, invoices with a tax line, bills, the
monthly remittances of payroll withholdings and sales tax, partial payments, accruals and their
reversals, corrections, suspense and intercompany amounts), all of it labelled normal. This
page records what was reviewed on the development seeds before the realistic ledger was
measured, the measurement's registration, written before it was made, and below that the
measurement itself, made once on 2026-12-02, as printed.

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

## The measurement: 2026-12-02, Python 3.12 and 3.9 on macOS (arm64)

Made once, on 2026-12-02 (16:55 UTC), from the commit tagged `realistic-freeze`
(`23429c380e7e10cebfd4fc70a67d7363eea1071c`), as registered above: from the root of a git
worktree of the tag, with `PYTHONPATH` set to its `src`. Each ledger was generated once, in the
Python 3.12 environment. `test` and `score` then ran on those same files in the 3.12 and the 3.9
environments and printed the same output, byte for byte (nothing on stderr, exit status 0 each
time). Nothing was regenerated. The strip-and-compare found the realistic ledger (M), stripped of
the entries the realistic activity added, to be the ordinary ledger of the same seed (O), line
for line and label for label: byte for byte, and with the same `ledger_digest`. The
environments, the files' hashes and every output are below, as printed.

Every figure here is a realistic figure, and comes with its caveat in its one wording:

> The realistic activity is multi-line business a company's books hold (payroll, allocations,
> invoices, bills, payments, accruals, corrections, suspense and intercompany amounts), drawn by
> one generator. These figures are one seed of patterns written for this project: not real
> books, and no evidence about any company's.

**What it says, read as registered.**

- **Entries, lines and mean lines per entry.** M has 7,471 entries and 20,836 lines, 2.79 lines
  per entry (the whole-ledger figure `generate` printed); 2,262 of its entries are the added
  realistic activity, at 4.61 lines per added entry. O has 5,209 entries and 10,418 lines, 2.00
  lines per entry (its lines divided by its entries). M's mean is above two, as the realistic
  ledger was meant to be.
- **The rule tier**, M beside O. `test` prints `evaluate.DETECTION_CAVEAT` beside these figures
  on both ledgers (in the outputs below): the eleven archetypes' figures stay partly circular,
  as everywhere else.
  - Precision: 0.487 on M, 0.839 on O. Precision counts every false flag, the added entries'
    included: M flags 160 entries, 78 of them anomalies and 82 not; O flags 93, 78 of them
    anomalies and 15 not.
  - Recall: 1.000 on both.
  - Recall by archetype: 1.0 for each of the eleven on both ledgers, with the same number of
    entries of each archetype on both.
  - What the added activity does to the tests' answers on the ordinary entries, from the two
    registered pairs: M's `ordinary` row flags 101 entries, against O's 93 flagged entries. By
    test, JET-09 flags 2 of the ordinary entries on M against 4 on O, and JET-11 21 against 8;
    each of the other ten tests flags as many on M as on O (JET-01 11, JET-02 15, JET-03 9,
    JET-04 5, JET-05 10, JET-06 8, JET-07 10, JET-08 12, JET-10 2, JET-12 46). JET-09 and JET-11
    are two of the tests that read the population.
- **Flags on the realistic activity by type**, from `test --activity`'s table (rule flags only),
  read as false positives, since every added entry is legitimate and labelled normal, and given
  as they fell, in the two registered groups:
  - From **multi-line handling** (JET-08 and JET-11): JET-11 flags 24 of the 72 allocations and
    23 of the 46 remittances. JET-08 flags none of the added entries.
  - From **ordinary keying patterns that realistic activity has more of** (JET-07, JET-12 and
    the time-of-keying tests, JET-02, JET-03 and JET-04): JET-12 flags 5 of the 72 allocations,
    1 of the 23 accruals, 3 of the 60 corrections, 1 of the 96 suspense entries and 3 of the 96
    intercompany entries. JET-07, JET-02, JET-03 and JET-04 flag none of the added entries.
  - No other test flags an added entry, so none is reported under its own name. The payroll runs
    (48), sales invoices (900), vendor bills (648), partial payments (250) and accrual reversals
    (23) are flagged by no test.
  - A group names which tests raised a flag, not why. No test here shows the stopping rule's
    evidence for any of these flags (the same line or entry, in two-line form, answered
    differently), so no cause is claimed: each flag is reported by its test and its activity
    type only.
- **The model tier.**
  - On M the model uses all 16 features supplied: `n_lines` and `posting_lag_days` vary, and
    neither is dropped as constant (`score` prints no "dropped (constant)" line). On O it uses
    14, and drops both as constant.
  - The tier comparison, each ledger's segments beside its own budget (its `model only` plus
    `both` entries): M's budget is 149 entries, and its segments are both tiers 23 entries (9
    anomalies), rules only 137 (69), model only 126 (0) and neither 7,185 (0). O's budget is 104
    entries, and its segments are both tiers 28 (28), rules only 65 (50), model only 76 (0) and
    neither 5,040 (0).
  - Lift, read through the anomalies (`true_anomalies`) among the model's top N at each printed
    cut, compared as counts: at 25, 50, 100 and 200, M's top N holds 0, 1, 5 and 11, and O's 18,
    23, 27 and 36. No single cut is headlined.
  - The model's flags on the added activity are read through the tier comparison, never by
    type: `score`'s list of the entries unusual to the model but matching no rule is printed
    below as it came, and is not read here.
  - The model tier is not a measurement of detection on legitimate multi-line books: the
    realistic ledger carries no new anomaly type, so these figures are about false positives and
    about the tiers' agreement. `score` prints `evaluate.MODEL_TIER_CAVEAT` beside them.

That is one ledger, one seed, and activity of patterns written for this project, not real books.
Any later change that moves these figures labels the new ones "re-measured" (CLAUDE.md, rule
11).

**As printed.** The start of each shell's log, as it printed it, with three changes only:
`<tag worktree>` stands for the worktree of the tag (a folder in a scratch directory) and `~` for
the home directory, so that no machine's paths are quoted, and `git check-ignore`'s tab, between
the pattern and the path, is shown as spaces. The lines that begin `==` or `$` are the session
script's own labels (it printed `<that worktree>` in them itself), and `(end of status)` is the
script's marker after `status --porcelain`, which printed nothing. The Python 3.12 shell, up to
the first generation:

```text
== session 3.12, 2026-12-02 16:55:48 UTC, cwd <tag worktree>, PYTHONPATH <tag worktree>/src
$ which ledgerlens
~/.venvs/ledgerlens312/bin/ledgerlens
$ git -C <that worktree> status --porcelain
(end of status)
$ git -C <that worktree> rev-parse HEAD
23429c380e7e10cebfd4fc70a67d7363eea1071c
$ python -c ...
ledgerlens 1.3.0 <tag worktree>/src/ledgerlens/__init__.py
python 3.12.0 numpy 2.5.3 pandas 3.0.6 scikit-learn 1.9.1 pyarrow 25.0.1
$ git check-ignore -v out/realistic-measurement/M
.gitignore:27:out/    out/realistic-measurement/M
$ git check-ignore -v out/realistic-measurement/O
.gitignore:27:out/    out/realistic-measurement/O
```

The Python 3.9 shell, which generated nothing, up to its first command:

```text
== session 3.9, 2026-12-02 16:56:02 UTC, cwd <tag worktree>, PYTHONPATH <tag worktree>/src
$ which ledgerlens
~/.venvs/ledgerlens/bin/ledgerlens
$ git -C <that worktree> status --porcelain
(end of status)
$ git -C <that worktree> rev-parse HEAD
23429c380e7e10cebfd4fc70a67d7363eea1071c
$ python -c ...
ledgerlens 1.3.0 <tag worktree>/src/ledgerlens/__init__.py
python 3.9.6 numpy 2.0.2 pandas 2.3.3 scikit-learn 1.6.1 pyarrow 21.0.0
== the files the 3.12 session wrote, unchanged (no generation here)
f94dfdb3f53c1ba3b8d4cce52a6fd9e1beb3fe4f13b9f0b210b99e59e00f5dda  out/realistic-measurement/M/realistic-ledger.csv
0cdf1fa81e29c578509758f3094947bb7f30d330a7628e61e3b34dc1cafefb88  out/realistic-measurement/M/realistic-labels.csv
1f6f008b243f29a5484ea31c34df2ff4f9459e9165cd0fb369d0eb8a40a77cdd  out/realistic-measurement/M/realistic-activity.csv
5c24a331ce873199fefe999fdcc48189d7593e2990a615b11ac18ade082d9ee0  out/realistic-measurement/O/ledger.csv
a79dee098396a4eb1c3a7c866429a5a752e290e880b8f10d3f564f8288fd558d  out/realistic-measurement/O/labels.csv
same sha256 as at generation
```

`ledgerlens generate --realistic --out-dir out/realistic-measurement/M`
(once, Python 3.12, 16:55:49 UTC):

```text
Wrote 20,836 lines / 7,471 entries to out/realistic-measurement/M/realistic-ledger.csv
Wrote 7,471 labels (78 anomalies, 1.04%) to out/realistic-measurement/M/realistic-labels.csv
Wrote 7,471 activity rows to out/realistic-measurement/M/realistic-activity.csv: 2,262 realistic entries added, 4.61 lines per added entry (the whole ledger: 2.79)
```

`ledgerlens generate --seed 20261202 --out-dir out/realistic-measurement/O`
(once, Python 3.12, 16:55:51 UTC):

```text
Wrote 10,418 lines / 5,209 entries to out/realistic-measurement/O/ledger.csv
Wrote 5,209 labels (78 anomalies, 1.50%) to out/realistic-measurement/O/labels.csv
```

The sha256 of every generated file, recorded at generation (`shasum -a 256`; the 3.9 shell found
the same five before it ran anything), and both ledgers' `ledger_digest`:

```text
f94dfdb3f53c1ba3b8d4cce52a6fd9e1beb3fe4f13b9f0b210b99e59e00f5dda  out/realistic-measurement/M/realistic-ledger.csv
0cdf1fa81e29c578509758f3094947bb7f30d330a7628e61e3b34dc1cafefb88  out/realistic-measurement/M/realistic-labels.csv
1f6f008b243f29a5484ea31c34df2ff4f9459e9165cd0fb369d0eb8a40a77cdd  out/realistic-measurement/M/realistic-activity.csv
5c24a331ce873199fefe999fdcc48189d7593e2990a615b11ac18ade082d9ee0  out/realistic-measurement/O/ledger.csv
a79dee098396a4eb1c3a7c866429a5a752e290e880b8f10d3f564f8288fd558d  out/realistic-measurement/O/labels.csv
```

```text
ledger_digest f44c414d728a1188dc10ee266e1e9a63ea1418aae29d1b164493c242c7b09da4  out/realistic-measurement/M/realistic-ledger.csv
ledger_digest 9bc643434bdae97e5d8ea2b078fa98e342f38a08ef6301a3e6921b79666cf1a8  out/realistic-measurement/O/ledger.csv
```

The strip-and-compare, on the two files as written, by a short script run once for it (kept with
the measurement's records, not in the repository): M's rows for the entries the activity file
marks `ordinary` against O's file, parsed as CSV rows and as bytes, and the `ledger_digest` of
the stripped lines against O's. That the added entries hold as many lines as the ordinary ones,
10,418 each, is how this seed fell:

```text
activity file: 7471 rows, 5209 ordinary, 2262 added
ledger lines: M 20836 rows, kept 10418, removed 10418; O 10418 rows; header same: True; stripped M equal to O row for row: True; byte for byte: True; M's ids are the activity file's: True
ledger_digest of stripped M: 9bc643434bdae97e5d8ea2b078fa98e342f38a08ef6301a3e6921b79666cf1a8
ledger_digest of O:          9bc643434bdae97e5d8ea2b078fa98e342f38a08ef6301a3e6921b79666cf1a8
digests equal: True
labels: M 7471 rows, kept 5209, removed 2262; O 5209 rows; header same: True; stripped M equal to O row for row: True; byte for byte: True; M's ids are the activity file's: True
STRIP-AND-COMPARE: M stripped of the added entries IS O, line for line and label for label
```

`ledgerlens test out/realistic-measurement/M/realistic-ledger.csv --labels out/realistic-measurement/M/realistic-labels.csv --activity out/realistic-measurement/M/realistic-activity.csv`
(Python 3.12; the 3.9 output is identical, byte for byte). The rows of the activity table that
name no test end in spaces, as printed, and are kept so here, so that the text can be compared
whole:

```text
Ran 12 test(s) over 7,471 entries
Raised 211 flag(s) on 160 entrie(s)

test_id                          test_name severity  flags
 JET-01                Round-dollar amount   Medium     11
 JET-02                    Weekend posting   Medium     15
 JET-03                After-hours posting   Medium      9
 JET-04                    Holiday posting   Medium      5
 JET-05          Period-end manual revenue     High     10
 JET-06      Just under approval threshold     High      8
 JET-07           Possible duplicate entry     High     10
 JET-08           Rare account combination   Medium     12
 JET-09           Dormant account activity   Medium      2
 JET-10                   Unbalanced entry     High      2
 JET-11                Large value outlier   Medium     68
 JET-12 Manual entry outside approver list      Low     59

Top 10 by risk score:
  JE-2025-005150  score  6.0  JET-03, JET-05, JET-12  $876.68
  JE-2025-005180  score  6.0  JET-02, JET-07, JET-12  $604.43
  JE-2024-005159  score  5.0  JET-05, JET-11  $13,743.30
  JE-2025-005162  score  5.0  JET-02, JET-05  $4,964.24
  JE-2025-005160  score  5.0  JET-02, JET-05  $4,302.70
  JE-2025-005197  score  5.0  JET-08, JET-09, JET-12  $751.69
  JE-2024-005176  score  5.0  JET-02, JET-07  $438.97
  JE-2025-005148  score  5.0  JET-03, JET-05  $253.03
  JE-2024-005188  score  5.0  JET-02, JET-07  $186.00
  JE-2024-005208  score  5.0  JET-08, JET-10  $101.33

--- evaluation against ground truth ---
Read these sceptically. For eight of eleven archetypes the generator injects the anomaly using
the same definition the test looks for, so recall on those is close to tautological. The other
three, benford_drift, dormant_account and rare_account_pair, are not injected by exactly that
definition, so which test catches them depends on the draw: on the default ledger, mostly tests
written for something else. Their recall says how they happened to be injected, not how well
anything detects them.
Population           7,471 entries
Injected anomalies   78
Flagged              160 (2.14% of population)
  true positives     78
  false positives    82
  false negatives    0
Precision            0.487
Recall               1.000
F1                   0.655

Recall by archetype:
             anomaly_type  n  caught  missed  recall
        after_hours_entry  9       9       0     1.0
            benford_drift  4       4       0     1.0
          dormant_account  4       4       0     1.0
          duplicate_entry 10      10       0     1.0
            holiday_entry  5       5       0     1.0
     just_under_threshold  8       8       0     1.0
period_end_manual_revenue  8       8       0     1.0
        rare_account_pair  7       7       0     1.0
             round_amount 11      11       0     1.0
         unbalanced_entry  2       2       0     1.0
            weekend_entry 10      10       0     1.0

Caught by the test written for each archetype, or by others:
             anomaly_type intended_test  n  caught  by_intended_test  by_other_tests  only_by_other_tests  missed
             round_amount        JET-01 11      11                11               7                    0       0
            weekend_entry        JET-02 10      10                10               5                    0       0
        after_hours_entry        JET-03  9       9                 9               6                    0       0
            holiday_entry        JET-04  5       5                 5               4                    0       0
period_end_manual_revenue        JET-05  8       8                 8               3                    0       0
     just_under_threshold        JET-06  8       8                 8               5                    0       0
          duplicate_entry        JET-07 10      10                10               3                    0       0
        rare_account_pair        JET-08  7       7                 7               5                    0       0
          dormant_account        JET-09  4       4                 0               4                    4       0
            benford_drift          none  4       4                 0               4                    4       0
         unbalanced_entry        JET-10  2       2                 2               2                    0       0

Precision by test:
test_id                          test_name  entries_flagged  true_positives  precision
 JET-01                Round-dollar amount               11              11     1.0000
 JET-02                    Weekend posting               15              15     1.0000
 JET-03                After-hours posting                9               9     1.0000
 JET-04                    Holiday posting                5               5     1.0000
 JET-05          Period-end manual revenue               10              10     1.0000
 JET-06      Just under approval threshold                8               8     1.0000
 JET-07           Possible duplicate entry               10              10     1.0000
 JET-08           Rare account combination               12              12     1.0000
 JET-09           Dormant account activity                2               2     1.0000
 JET-10                   Unbalanced entry                2               2     1.0000
 JET-12 Manual entry outside approver list               59              32     0.5424
 JET-11                Large value outlier               68              12     0.1765

Flags by activity type:
        activity  entries  flagged flag_rate                                                                                                                         tests
        ordinary     5209      101      1.9% JET-01 11, JET-02 15, JET-03 9, JET-04 5, JET-05 10, JET-06 8, JET-07 10, JET-08 12, JET-09 2, JET-10 2, JET-11 21, JET-12 46
         payroll       48        0      0.0%                                                                                                                              
      allocation       72       28     38.9%                                                                                                           JET-11 24, JET-12 5
   sales_invoice      900        0      0.0%                                                                                                                              
     vendor_bill      648        0      0.0%                                                                                                                              
      remittance       46       23     50.0%                                                                                                                     JET-11 23
 partial_payment      250        0      0.0%                                                                                                                              
         accrual       23        1      4.3%                                                                                                                      JET-12 1
accrual_reversal       23        0      0.0%                                                                                                                              
      correction       60        3      5.0%                                                                                                                      JET-12 3
        suspense       96        1      1.0%                                                                                                                      JET-12 1
    intercompany       96        3      3.1%                                                                                                                      JET-12 3
Every kind but ordinary is legitimate business, labelled normal: a flag there is a question the rules ask of normal books, not a finding.
```

`ledgerlens score out/realistic-measurement/M/realistic-ledger.csv --labels out/realistic-measurement/M/realistic-labels.csv --activity out/realistic-measurement/M/realistic-activity.csv`
(Python 3.12; the 3.9 output is identical, byte for byte):

```text
Isolation Forest fitted on 7,471 entries
  features supplied  16
  features used      16
  contamination      0.020 (sklearn's offset; the 0-1 score does not depend on it)

Tier agreement across 7,471 entries:
agreement
neither       7185
rules only     137
model only     126
both            23

Unusual to the model but matching no rule (top 10):
  JE-2024-005211  model 1.000  $19,453.64  Payroll 2024-01-31 - wages, Warehouse
  JE-2025-005257  model 0.998  $18,445.79  Payroll 2025-12-31 - wages, Warehouse
  JE-2025-005244  model 0.975  $18,521.88  Payroll 2025-06-13 - wages, Warehouse
  JE-2025-005256  model 0.970  $17,900.02  Payroll 2025-12-15 - wages, Warehouse
  JE-2025-005235  model 0.946  $19,193.23  Payroll 2025-01-31 - wages, Warehouse
  JE-2024-005227  model 0.920  $18,002.66  Payroll 2024-09-30 - wages, Warehouse
  JE-2024-005215  model 0.907  $18,948.18  Payroll 2024-03-29 - wages, Warehouse
  JE-2025-005248  model 0.888  $18,900.56  Payroll 2025-08-15 - wages, Warehouse
  JE-2025-005348  model 0.885  $2,118.21  Software allocation 2025-11 - by seats
  JE-2025-005350  model 0.882  $6,117.14  Rent allocation 2025-12 - by floor area

--- tier comparison ---
Read these sceptically. For eight of eleven archetypes the generator injects the anomaly using
the same definition the test looks for, so recall on those is close to tautological. The other
three, benford_drift, dormant_account and rare_account_pair, are not injected by exactly that
definition, so which test catches them depends on the draw: on the default ledger, mostly tests
written for something else. Their recall says how they happened to be injected, not how well
anything detects them.
The same circularity applies to the model tier: these anomalies were defined as rule violations,
so almost every anomaly the model ranks highly, the rules had already caught. Read the lift as
re-ranking of the rule tier's queue, not as independent detection. Only the held-out archetypes,
which no rule describes, measure it as a detector: how many of them its budget holds, against
chance.
   segment  entries  true_anomalies  precision  share_of_all_anomalies
rules only      137              69     0.5036                  0.8846
model only      126               0     0.0000                  0.0000
      both       23               9     0.3913                  0.1154
   neither     7185               0     0.0000                  0.0000

--- model lift over random selection ---
 top_n  true_anomalies  precision  base_rate  lift_vs_random
    25               0      0.000     0.0104             0.0
    50               1      0.020     0.0104             1.9
   100               5      0.050     0.0104             4.8
   200              11      0.055     0.0104             5.3

--- which archetypes the model can perceive ---
             anomaly_type  n  mean_model_score  vs_normal
             round_amount 11            0.7183     0.4099
period_end_manual_revenue  8            0.5671     0.2586
            benford_drift  4            0.5372     0.2288
         unbalanced_entry  2            0.4594     0.1509
     just_under_threshold  8            0.4514     0.1429
        rare_account_pair  7            0.4425     0.1341
          dormant_account  4            0.4384     0.1300
        after_hours_entry  9            0.4304     0.1219
            weekend_entry 10            0.3155     0.0070
            holiday_entry  5            0.3099     0.0014
          duplicate_entry 10            0.2715    -0.0369

--- each archetype against the model's budget ---
             anomaly_type  n  rule_caught  model_in_budget  chance  model_recall
             round_amount 11           11                9    0.22        0.8182
            weekend_entry 10           10                0    0.20        0.0000
        after_hours_entry  9            9                0    0.18        0.0000
            holiday_entry  5            5                0    0.10        0.0000
period_end_manual_revenue  8            8                0    0.16        0.0000
     just_under_threshold  8            8                0    0.16        0.0000
          duplicate_entry 10           10                0    0.20        0.0000
        rare_account_pair  7            7                0    0.14        0.0000
          dormant_account  4            4                0    0.08        0.0000
            benford_drift  4            4                0    0.08        0.0000
         unbalanced_entry  2            2                0    0.04        0.0000

Flags by activity type:
        activity  entries  flagged flag_rate                                                                                                                         tests
        ordinary     5209      101      1.9% JET-01 11, JET-02 15, JET-03 9, JET-04 5, JET-05 10, JET-06 8, JET-07 10, JET-08 12, JET-09 2, JET-10 2, JET-11 21, JET-12 46
         payroll       48        0      0.0%                                                                                                                              
      allocation       72       28     38.9%                                                                                                           JET-11 24, JET-12 5
   sales_invoice      900        0      0.0%                                                                                                                              
     vendor_bill      648        0      0.0%                                                                                                                              
      remittance       46       23     50.0%                                                                                                                     JET-11 23
 partial_payment      250        0      0.0%                                                                                                                              
         accrual       23        1      4.3%                                                                                                                      JET-12 1
accrual_reversal       23        0      0.0%                                                                                                                              
      correction       60        3      5.0%                                                                                                                      JET-12 3
        suspense       96        1      1.0%                                                                                                                      JET-12 1
    intercompany       96        3      3.1%                                                                                                                      JET-12 3
Every kind but ordinary is legitimate business, labelled normal: a flag there is a question the rules ask of normal books, not a finding.
```

`ledgerlens test out/realistic-measurement/O/ledger.csv --labels out/realistic-measurement/O/labels.csv`
(Python 3.12; the 3.9 output is identical, byte for byte):

```text
Ran 12 test(s) over 5,209 entries
Raised 140 flag(s) on 93 entrie(s)

test_id                          test_name severity  flags
 JET-01                Round-dollar amount   Medium     11
 JET-02                    Weekend posting   Medium     15
 JET-03                After-hours posting   Medium      9
 JET-04                    Holiday posting   Medium      5
 JET-05          Period-end manual revenue     High     10
 JET-06      Just under approval threshold     High      8
 JET-07           Possible duplicate entry     High     10
 JET-08           Rare account combination   Medium     12
 JET-09           Dormant account activity   Medium      4
 JET-10                   Unbalanced entry     High      2
 JET-11                Large value outlier   Medium      8
 JET-12 Manual entry outside approver list      Low     46

Top 10 by risk score:
  JE-2025-005150  score  6.0  JET-03, JET-05, JET-12  $876.68
  JE-2025-005180  score  6.0  JET-02, JET-07, JET-12  $604.43
  JE-2025-005162  score  5.0  JET-02, JET-05  $4,964.24
  JE-2025-005160  score  5.0  JET-02, JET-05  $4,302.70
  JE-2025-005197  score  5.0  JET-08, JET-09, JET-12  $751.69
  JE-2024-005176  score  5.0  JET-02, JET-07  $438.97
  JE-2025-005148  score  5.0  JET-03, JET-05  $253.03
  JE-2024-005188  score  5.0  JET-02, JET-07  $186.00
  JE-2024-005208  score  5.0  JET-08, JET-10  $101.33
  JE-2024-005128  score  4.0  JET-01, JET-11  $100,000.00

--- evaluation against ground truth ---
Read these sceptically. For eight of eleven archetypes the generator injects the anomaly using
the same definition the test looks for, so recall on those is close to tautological. The other
three, benford_drift, dormant_account and rare_account_pair, are not injected by exactly that
definition, so which test catches them depends on the draw: on the default ledger, mostly tests
written for something else. Their recall says how they happened to be injected, not how well
anything detects them.
Population           5,209 entries
Injected anomalies   78
Flagged              93 (1.79% of population)
  true positives     78
  false positives    15
  false negatives    0
Precision            0.839
Recall               1.000
F1                   0.912

Recall by archetype:
             anomaly_type  n  caught  missed  recall
        after_hours_entry  9       9       0     1.0
            benford_drift  4       4       0     1.0
          dormant_account  4       4       0     1.0
          duplicate_entry 10      10       0     1.0
            holiday_entry  5       5       0     1.0
     just_under_threshold  8       8       0     1.0
period_end_manual_revenue  8       8       0     1.0
        rare_account_pair  7       7       0     1.0
             round_amount 11      11       0     1.0
         unbalanced_entry  2       2       0     1.0
            weekend_entry 10      10       0     1.0

Caught by the test written for each archetype, or by others:
             anomaly_type intended_test  n  caught  by_intended_test  by_other_tests  only_by_other_tests  missed
             round_amount        JET-01 11      11                11               7                    0       0
            weekend_entry        JET-02 10      10                10               5                    0       0
        after_hours_entry        JET-03  9       9                 9               6                    0       0
            holiday_entry        JET-04  5       5                 5               4                    0       0
period_end_manual_revenue        JET-05  8       8                 8               2                    0       0
     just_under_threshold        JET-06  8       8                 8               5                    0       0
          duplicate_entry        JET-07 10      10                10               3                    0       0
        rare_account_pair        JET-08  7       7                 7               5                    0       0
          dormant_account        JET-09  4       4                 0               4                    4       0
            benford_drift          none  4       4                 0               4                    4       0
         unbalanced_entry        JET-10  2       2                 2               2                    0       0

Precision by test:
test_id                          test_name  entries_flagged  true_positives  precision
 JET-01                Round-dollar amount               11              11     1.0000
 JET-02                    Weekend posting               15              15     1.0000
 JET-03                After-hours posting                9               9     1.0000
 JET-04                    Holiday posting                5               5     1.0000
 JET-05          Period-end manual revenue               10              10     1.0000
 JET-06      Just under approval threshold                8               8     1.0000
 JET-07           Possible duplicate entry               10              10     1.0000
 JET-08           Rare account combination               12              12     1.0000
 JET-09           Dormant account activity                4               4     1.0000
 JET-10                   Unbalanced entry                2               2     1.0000
 JET-11                Large value outlier                8               7     0.8750
 JET-12 Manual entry outside approver list               46              32     0.6957
```

`ledgerlens score out/realistic-measurement/O/ledger.csv --labels out/realistic-measurement/O/labels.csv`
(Python 3.12; the 3.9 output is identical, byte for byte):

```text
Isolation Forest fitted on 5,209 entries
  features supplied  16
  features used      14
  contamination      0.020 (sklearn's offset; the 0-1 score does not depend on it)
  dropped (constant) n_lines, posting_lag_days

Tier agreement across 5,209 entries:
agreement
neither       5040
model only      76
rules only      65
both            28

Unusual to the model but matching no rule (top 10):
  JE-2025-003879  model 0.787  $4,946.44  Monthly depreciation
  JE-2025-004026  model 0.754  $17.00  Monthly depreciation
  JE-2025-003911  model 0.711  $22.53  Monthly depreciation
  JE-2025-005067  model 0.707  $22.20  Payroll accrual - period 2587
  JE-2024-000366  model 0.692  $4,862.66  Monthly depreciation
  JE-2024-001714  model 0.675  $3,694.82  Monthly depreciation
  JE-2024-000852  model 0.674  $53.57  Monthly depreciation
  JE-2024-001607  model 0.660  $25.26  Monthly depreciation
  JE-2025-005025  model 0.659  $18.57  Monthly depreciation
  JE-2025-003278  model 0.659  $88.66  Service revenue - customer Harborview Inc

--- tier comparison ---
Read these sceptically. For eight of eleven archetypes the generator injects the anomaly using
the same definition the test looks for, so recall on those is close to tautological. The other
three, benford_drift, dormant_account and rare_account_pair, are not injected by exactly that
definition, so which test catches them depends on the draw: on the default ledger, mostly tests
written for something else. Their recall says how they happened to be injected, not how well
anything detects them.
The same circularity applies to the model tier: these anomalies were defined as rule violations,
so almost every anomaly the model ranks highly, the rules had already caught. Read the lift as
re-ranking of the rule tier's queue, not as independent detection. Only the held-out archetypes,
which no rule describes, measure it as a detector: how many of them its budget holds, against
chance.
   segment  entries  true_anomalies  precision  share_of_all_anomalies
rules only       65              50     0.7692                   0.641
model only       76               0     0.0000                   0.000
      both       28              28     1.0000                   0.359
   neither     5040               0     0.0000                   0.000

--- model lift over random selection ---
 top_n  true_anomalies  precision  base_rate  lift_vs_random
    25              18       0.72      0.015            48.1
    50              23       0.46      0.015            30.7
   100              27       0.27      0.015            18.0
   200              36       0.18      0.015            12.0

--- which archetypes the model can perceive ---
             anomaly_type  n  mean_model_score  vs_normal
             round_amount 11            0.9197     0.6464
            benford_drift  4            0.6940     0.4208
          dormant_account  4            0.6297     0.3565
         unbalanced_entry  2            0.6166     0.3433
        rare_account_pair  7            0.6112     0.3379
     just_under_threshold  8            0.5122     0.2389
period_end_manual_revenue  8            0.4810     0.2077
        after_hours_entry  9            0.4701     0.1968
            weekend_entry 10            0.3823     0.1090
            holiday_entry  5            0.3650     0.0917
          duplicate_entry 10            0.2772     0.0040

--- each archetype against the model's budget ---
             anomaly_type  n  rule_caught  model_in_budget  chance  model_recall
             round_amount 11           11               11    0.22        1.0000
            weekend_entry 10           10                1    0.20        0.1000
        after_hours_entry  9            9                1    0.18        0.1111
            holiday_entry  5            5                0    0.10        0.0000
period_end_manual_revenue  8            8                0    0.16        0.0000
     just_under_threshold  8            8                1    0.16        0.1250
          duplicate_entry 10           10                0    0.20        0.0000
        rare_account_pair  7            7                4    0.14        0.5714
          dormant_account  4            4                4    0.08        1.0000
            benford_drift  4            4                4    0.08        1.0000
         unbalanced_entry  2            2                2    0.04        1.0000
```

## Disclosures

- **A comment the guard's removal made stale.** Above `REALISTIC_SEED`,
  `src/ledgerlens/realistic.py` says the tests "fail if anything generates with this one". They
  did until the measurement's commit, which removes the guard in `tests/conftest.py`, as
  registered; since then the reproduction test's session fixtures generate with the seed on
  purpose. `src/` cannot change until the measurement is merged (rule 11), so the comment is
  disclosed here and left as it is. The same sentence above `HELD_OUT_SEED` in
  `src/ledgerlens/generate.py` has stood since the held-out measurement removed that guard.
  (Both comments were corrected on 2026-12-09, after this measurement was merged, by
  `fix/stale-seed-comments`; this disclosure is left as it was written.)
- **What ran on the seed.** Each ledger was generated once, by the two `generate` commands
  above. The 3.9 shell generated nothing: it checked the five files' sha256 against the ones
  recorded at generation and read them. Since the measurement's commit,
  `tests/test_realistic_measurement.py` regenerates both ledgers in every test run, which is
  what the pins are for: it checks both `ledger_digest`s and the sha256 of the activity file and
  the two labels files, runs the two `generate` commands and the four `test` and `score` commands
  again, checks that they print nothing on stderr, and compares what they print with the text
  above, whole.
