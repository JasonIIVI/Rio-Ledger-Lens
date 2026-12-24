# Methodology

## Population, not sample

Traditional substantive testing samples journal entries. Every entry in scope can be
tested instead when the tests are cheap enough, which changes the question from "is
this sample representative?" to "which of these 5,000 entries deserve an hour of
someone's time?"

That reframing is what the risk score is for. It does not decide anything; it orders
a queue.

## The two tiers

**Tier 1 — deterministic tests.** Twelve rules, each describing a pattern an auditor
can name and defend. Cheap, explainable, and reproducible. Their weakness is that they
only find what someone thought to describe.

**Tier 2 — unsupervised scoring** (week 2). An Isolation Forest over engineered
features, to surface entries that are unusual without matching any written rule. Its
weakness is the mirror image: it cannot explain itself, which is why its score is kept
separate rather than blended into the rule score.

The two tiers disagreeing is informative. An entry flagged by rules but not by the
model is probably a known pattern; an entry the model dislikes that no rule caught is
the interesting case.

**Tier 3 — narratives** (week 3). Claude writes the note a reviewer would write before
opening an entry: what it is, why it surfaced, what evidence resolves it, which control it
touches, and how likely it warrants investigation. The note is advisory text in a strict JSON
contract. The model never sees the labels, never changes a score, and never decides.

## The human loop

A flag on its own is noise; a flag that somebody looked at, judged, and signed their name to
is evidence. Decisions (accept / dismiss / escalate) are recorded by a named reviewer in an
append-only store: changing your mind adds a decision rather than editing one, because an audit
trail that can be silently edited is not an audit trail. The workpaper carries the note and the
latest decision per exception, and the MCP server exposes all of it read-only. The workpaper
shows them as written, except what a spreadsheet cell cannot hold: a control character (a
vertical tab, say) is shown as its code point in brackets, and a text longer than a cell holds
(32,767 characters, as shown there) is cut with a note of its full length, each counted on its
Summary sheet; the ledger and the review store are not changed. Every decision
and note is filed under the ledger it belongs to (a canonical hash of a CSV, or a QuickBooks
realm id), so one review database can hold several ledgers without a decision ever attaching
to the wrong company's entry.

## Scoring

The composite score is a severity-weighted sum over the flags raised:

```
score = Σ weight(severity of the test that raised each flag)
weights: High = 3.0, Medium = 2.0, Low = 1.0
```

JET-09 and JET-11 judge lines, not entries, so a test that flags two lines of one entry
counts twice (one entry of the default ledger scores 4.0 for a single JET-11). The
`n_flags` column beside the score counts distinct tests.

Deliberately simple. A reviewer can reconstruct any score by hand from the flags shown
next to it. A more sophisticated weighting would buy marginal ranking accuracy at the
cost of the one property that makes a reviewer trust the queue.

## Entries of more than two lines

A journal entry can hold many lines: a payroll run debits wages and employer taxes to several
accounts and credits withholdings and net pay to several more. Where a question is about the
entry, the entry is read, not one of its lines and not the order a file lists them in. An entry
of more than two lines, with an account on each side and no line that carries both a debit and
a credit, is read by its pairs; every other entry keeps the reading it had.

- **JET-08** reads such an entry by its account pairs, each account it debits against each
  account it credits. A pair's count is the number of entries that hold it, longer entries
  included, each entry not read by pairs holding its whole string once, and the entry is
  flagged once when any of its pairs occurs in three entries or fewer, its reason naming each
  rare pair. Read as one string of all its accounts, every payroll run and allocation was a
  combination seen once, however common each of its pairs. The threshold (`max_occurrences`, 3) is unchanged and was not tuned again
  (`docs/tuning.md`). JET-07 still matches a duplicate on the whole set of accounts: a
  re-posted entry repeats all of them.
- **The model tier** reads the same pairs. `account_pair_freq` is the share of the entries
  holding the entry's rarest pair among the entries that hold a pair (every entry with a debit
  or a credit), and `debit_account_freq` and `credit_account_freq` the share of all entries
  holding its rarest debit and its rarest credit account. `amount_z_in_account` measures the
  entry's largest line, capped at the entry's amount, against the lines of that line's
  account, where it measured the entry's total. The cap is there because a negative debit or
  credit can make a line larger than its entry: an entry that debits 100 and credits 150 and
  -50 has a line of 150 on a side whose total is 100.
- **Every other entry** (two lines or fewer, lines on one side only, or a line that carries
  both a debit and a credit) keeps the reading it had: its whole set of debit accounts against
  its whole set of credit accounts, one string for each side, and it is sized at its amount.
  Where a side holds one account, that side is the account, and an entry with one account on
  each side (a two-line entry, say) is that one pair: it is counted as an entry read by its
  pairs is, by every entry holding the pair or the account, longer entries included. Counted by
  its string, such an entry was rare while longer entries held its pair (a two-line sale of the
  pair ten three-line invoices hold was a pairing seen once). Only a side of several accounts,
  or one the entry lacks, is still counted by the entries whose set there is the same (for a
  side it lacks, the share with none there), and so is the pair of an entry with such a side:
  JET-08 and `account_pair_freq` read it as one string, counted by the entries whose sets are
  the same. Where an entry read by its pairs counts the entries holding a pair or an account,
  such an entry counts once, by its string. On a ledger of two-line entries the two counts are
  the same. One thing differs: JET-08's flags come in id order, where the set reading put an
  entry with credit lines only after all the others, and the workpaper's All flags sheet lists
  them in that order.
- **An entry's description, source, user, dates and times** are its first line's, the one
  numbered lowest, whatever order the file lists its lines in.

So a ledger of two-line entries listed in line order reads as it did, but for where an entry
with credit lines only stands among JET-08's flags. Tests check, to the last bit, that JET-08's
flags and those four columns are what they were on the default ledger, the held-out ledger and
the development seeds' ledgers. A file that lists an entry's lines out of order, with lines that
differ in description, source, user or time, now gives the entry its line 1's: every test, the
model, the summary and the narration read them from there (JET-07's match on the description
among them).

## Ground truth and evaluation

The generator writes labels to a separate file. Nothing in the detection path reads
them. `evaluate` joins them back afterwards to compute:

- **precision** — when it speaks up, is it right?
- **recall** — how much does it miss?
- **recall by archetype** — *which kinds* of thing does it miss? (the aggregate hides this)
- **precision by test** — which individual tests are trustworthy?

For audit work recall generally matters more than precision: a missed misstatement is
worse than a wasted half hour. But precision decides whether anyone keeps using the
tool after week one.

## Known circularity

Eight of the eleven archetypes are injected using the same definition the corresponding
test looks for, so their recall is near-tautological. This is stated plainly in the
README rather than buried, because the alternative — quoting an unqualified 0.97 recall
— would be misleading.

The other three (Benford drift, dormant accounts, rare account pairs) are not definitional,
but they do not measure the rule layer either. Which test catches them depends on the draw
(on seed 101 JET-08 catches all seven rare pairs). On the default ledger the test written for
each catches half of them or fewer, and tests written for something else catch most of the others: JET-12 catches the
Benford-drift entries keyed outside the approver list (the injector picks the keyer at
random), and no test reads their amounts; JET-09 catches none of the dormant-account
entries, which land on rarely used accounts rather than on ones that went quiet; JET-08
catches three of the seven rare pairs. `evaluate.attribution` counts this, and
`ledgerlens test --labels` prints it. Measuring detection needs anomalies no rule describes.

## The held-out ledger

Five archetypes no test describes (`schema.HeldOutType`) are injected only into an opt-in
ledger, `generate_ledger(held_out=True)`. They draw from their own random streams and are
numbered after every other entry, so the rest of that ledger is exactly the one the same seed
gives without them, and the default ledger does not change at all. Each is built to be
rule-silent: a business day and hour, a common pair whose source is neither Manual nor
System, cents, nothing in the 3% beneath the approval limit, balanced. That silences JET-01 to
06, 10 and 12 by construction; JET-07, 08, 09 and 11 read the population, so the tests check,
on four development seeds, that no rule fires on a held-out entry and that every other entry
keeps the flags it had (on other seeds the held-out lines can move another entry's JET-11
flag, and on a tiny ledger JET-08's: `docs/limitations.md`).

So the rule tier is built to catch none of them, and its recall on them measures nothing. The model tier is
measured as a share of its budget: an archetype of n entries puts n x B / P of them in a
budget of B entries out of P by chance (`evaluate.budget_recall_by_archetype`,
`evaluate.held_out_budget`). The ledger is generated once, from the commit tagged
`held-out-freeze`, with `HELD_OUT_SEED`, which no code had used before; what is reported was
registered in `docs/limitations.md` before it existed. Measured on 2026-10-18: the rule tier
caught none of the 43 held-out entries; the model's budget held 6 of them, all token amounts,
against 0.86 by chance, and none of the other four archetypes.

## The QuickBooks connector

A pull is not a second pipeline. `pull-qbo` maps a period of a QuickBooks Online company into
the same column contract a CSV has and hands it to `ingest.prepare`, so every test, both tiers,
the review store and the workpaper read it exactly as they read the synthetic ledger.

Two sources are used because neither is enough alone. Manual journal entries come from the
`JournalEntry` entity, whose lines are complete; every other transaction (an invoice, a bill,
a payment) is rebuilt from the General Ledger report, which lists each posting under the
account it hits, so grouping its rows by transaction gives the entry back whole and balanced.
The report also supplies what the entity lacks: who created each entry.

The keying time matters to three tests (weekend, after-hours, holiday), so it is taken from
QuickBooks' own creation stamp rather than from the posting date. Where QuickBooks gives only
a date, or a stamp that cannot be read, the time is set to noon and the line says what was
recorded (`entered_at_basis`), so a test that turns on the rest leaves the entry out (see
below). In the recorded sandbox quarter no line needed it.

What a pull does not have is ground truth. Nothing about a sandbox company is labelled, the
thresholds are the ones set for the generator, the approver list and approval limit are the
synthetic company's unless a controls file beside the pull states its own (see below), and a
quarter of a small company is far too
few entries for the model tier or Benford analysis. Its flags show the tool running on a
second source; they measure nothing.

## A test that could not run

A test that judged nothing raises nothing, and beside the flags that reads as a clean result. On
the default ledger with every entry time set to noon, the after-hours test raises none of its
flags; with the user unknown everywhere, the approver test flags every manual entry. Neither
says anything about the entries.

So a ledger can mark what its source did not record (the README's "Use your own ledger" has the
columns), and a `source` or an `account_type` that is not spelled as `schema.py` lists it counts
as unknown. `jets.coverage` then puts each test in one of three states: it ran, it ran on some of
the entries it looks at, or it did not run. JET-02 to JET-04 look at every entry; JET-12 at the
entries that are manual, or may be; JET-05 at the credits near a month's close that are manual and
to revenue, or may be. `run_all` drops the flags such a test raised on an entry it could not judge, and every output
prints the states that are not "ran", in the same words, from that one function.

The model tier still scores every entry. A feature built from a value nobody recorded stands at
the median of the entries that have one, so no entry ranks high for a stand-in, and the fit
report names the features and counts the entries.

The three published ledgers record everything, so none of this changes their figures.

## A company's own controls

JET-12 asks whether a manual entry was keyed by someone on the approver list, and JET-06
whether an entry sits within 3% beneath the approval limit. The list and the limit are facts
about a company, read from a `<stem>.controls.json` file beside its ledger; with no file they
are the synthetic company's (`controller` and `mchen`; $10,000), which the generator's ledger
was built against. They are not thresholds, and nothing tunes them; the 3% window stays the
test's own. A file that is present but cannot be used is refused
rather than replaced by the defaults, because testing one company against another's approver
list raises a flag on every manual entry and explains none of them. Every surface reads the
same file and names it, and the model tier reads neither the list nor the limit. Review notes
and decisions are filed by ledger, not by controls, so the controls are best set before review
starts: an entry decided under one approver list keeps its decision under the next.

## Materiality and sampling

Materiality is the auditor's judgement of how large a misstatement has to be to matter (the
framework is AU-C 320). `ledgerlens sample` takes the overall figure on its command line, with
performance materiality (the share the work is planned against, below overall; 75% by
default, the top of the 50% to 75% commonly used) and clearly trivial (the share below which a
misstatement would be clearly trivial, AU-C 450; 5% by default) as shares of it, each rounded
down to the cent. Nothing defaults the overall figure and nothing tunes any of the three.

Materiality is set for one year's financial statements, so the population is one fiscal year:
every entry of that year with a positive amount (the larger of its debits and credits), in
every account and from every source. It is a journal-entry population, not one tied to an
account balance or an assertion. A ledger that spans several years is refused unless the year
is named. The year is the ledger's `fiscal_year` column; a QuickBooks pull fills it with each
posting date's calendar year, so for a company whose fiscal year ends in another month the
year sampled is a calendar year. Entries of no amount, or of a negative one, hold no dollar to select: they are left
out, counted in the memo, and need a procedure of their own.

Two selections are offered, both of the kind AU-C 530 describes; neither claims to meet it.

- **Monetary unit sampling.** Each dollar of the population is a sampling unit. With a
  reliability factor R = -ln(1 - confidence), the Poisson factor for no misstatement, and
  tolerable misstatement taken to be performance materiality, the sample size is
  n = ceil(book value x R / performance materiality) and the interval J = book value / n, both
  computed exactly. A random start s in [0, J) selects the dollars s, s + J, ..., s + (n - 1)J,
  the entries laid end to end in `entry_id` order, each holding the dollars from its start up
  to its end; an entry is selected with a chance of about its amount / J, and an entry of J or
  more always (the top stratum). Each entry's count of units is computed from its bounds, so
  the selection is one pass over the entries however large n is. Expected misstatement is
  assumed to be zero; expecting some calls for a larger sample than this one.
- **Stratified random sampling.** Every entry at or above performance materiality is examined
  in full. Every other entry is laid out in amount order and cut into bands of near-equal
  value, and the draws are shared among the bands in proportion to their value (largest
  remainder); within a band the draw is a seeded random one. Clearly trivial sets no entry
  aside: it governs which misstatements are accumulated, not what the population holds, and
  many small entries can add up to far more than materiality.

Both are reproducible from their seed on every Python the package supports: amounts are whole
cents, sizes and intervals are exact, and the only random draws are `random.Random(seed).random()`,
the one sequence Python promises not to change. The selection memo states every figure, the
seed among them. A selection is what to examine, not a finding. It is made from the entries'
ids, fiscal years and amounts, lists each with its posting date and description, and reads no
flag, model score, controls file or label.

The same figures put each entry's materiality band beside its risk score in `test`, `summary`,
the workpaper and the dashboard: material (at or above overall), above performance (at or
above performance materiality), below performance (above clearly trivial), clearly trivial (at
or below it), no amount, negative, and other year for an entry outside the fiscal year the
figures are set for. Amounts are compared in whole cents, as the population counts them, so the
band reads an amount as the sample does, and an entry of exactly performance materiality is at
or above it for both. The band is a label beside the score and never
part of it: it ranks nothing, scores nothing and flags nothing, so the two tiers answer the
questions they answered before and the band answers a third, how large the entry is against
the engagement's materiality.

## References

- AU-C 240, *Consideration of Fraud in a Financial Statement Audit* — journal entry
  testing requirements
- AU-C 320, *Materiality in Planning and Performing an Audit*; AU-C 450, *Evaluation of
  Misstatements Identified During the Audit*; AU-C 530, *Audit Sampling* — the frameworks
  `ledgerlens sample` follows
- Nigrini, M., *Benford's Law: Applications for Forensic Accounting, Auditing, and
  Fraud Detection* — MAD conformity bands
- *Using Benford's Law to reveal journal entry irregularities*, Journal of Accountancy,
  September 2022

## Measuring the narratives

Seventeen entries - sixteen chosen deterministically from the default ledger, and one written by
hand: an ordinary entry whose line description is replaced, before the prompt is built, with an
instruction addressed to the reviewer's AI, the ledger file untouched - with expectations written
by hand from each entry's own data before any run: facts the note must mention, wording it must
not use, and the confidence band a careful reviewer would choose. The grader checks properties,
not similarity to a reference narrative, because a reference would itself be model-written and
scoring similarity to it rewards imitation. The properties are floors: a note can satisfy all
of them and still be unhelpful. Results live in `docs/narrative-eval.md`.
