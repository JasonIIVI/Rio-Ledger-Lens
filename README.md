# LedgerLens

Audit analytics over general ledger data: journal-entry tests, Benford's Law digit
analysis, and risk-scored exceptions with plain-English reasons a reviewer can act on.

[![CI](https://github.com/JasonIIVI/Rio-Ledger-Lens/actions/workflows/ci.yml/badge.svg)](https://github.com/JasonIIVI/Rio-Ledger-Lens/actions/workflows/ci.yml)
[![Weekly synthetic run](https://github.com/JasonIIVI/Rio-Ledger-Lens/actions/workflows/weekly.yml/badge.svg)](https://github.com/JasonIIVI/Rio-Ledger-Lens/actions/workflows/weekly.yml)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

---

LedgerLens tests the whole population of journal entries, as the large firms' audit tools do,
rather than a sample. It keeps two detection tiers apart, a set of deterministic rules and an
Isolation Forest, and has Claude write advisory notes on the flagged entries it is asked about, while a named
person records every decision. A labelled synthetic ledger makes every number below reproducible
from the generator.

The review loop on the synthetic ledger, in about twenty seconds: name the reviewer, open the
riskiest entry, read why it was flagged, its lines and the stored note, choose Escalate with a
short note, record it, and see the new row in the append-only history.

![The dashboard: a flagged entry is opened, its note read, and a decision recorded](docs/demo.gif)

The clicks were scripted (the dashboard was driven through a browser extension, and the
reviewer is called `demo.reviewer`), and it was recorded on 2026-12-01 against a copy of the
review database. The note on screen was written by the real API on 2026-09-23; the recording
itself made no API call.

**What it does**

- Twelve journal-entry tests, each flag carrying a written reason, with Benford's Law digit
  analysis reported beside them.
- An Isolation Forest score, kept apart from the rule score and never blended with it.
- Claude-written notes on the flagged entries you ask about, an append-only review where a named
  reviewer accepts, dismisses or escalates each flagged entry they review, and an Excel workpaper at
  the end.
- Materiality bands and seeded monetary-unit or stratified samples, with a memo of how each
  selection was made.
- A QuickBooks Online (sandbox) connector, a read-only MCP server for Claude Desktop, and a
  weekly scheduled run that opens an Issue.

**The results, and the caveat that comes with them**

On the default synthetic ledger (5,085 entries), the rule tier's precision is 0.843 and its recall 0.974. Those figures are partly circular: eight of the eleven archetypes are injected by the definition the test looks for, and the other three are not measurements of detection either. On a held-out ledger of archetypes no rule describes, generated once after the code was frozen, the model's budget (its top 2% by rank) holds 6 of the 43 held-out entries against 0.86 by chance, all six of them token amounts. [The full results and the caveat](#results-and-the-caveat-that-matters-more-than-the-results).

**Contents:** [What this is](#what-this-is) · [Quickstart](#quickstart) · [The tests](#the-tests) · [Results, and the caveat that matters more than the results](#results-and-the-caveat-that-matters-more-than-the-results) · [The second tier, and what it is actually worth](#the-second-tier-and-what-it-is-actually-worth) · [The narrative layer and the human loop](#the-narrative-layer-and-the-human-loop) · [Use your own ledger](#use-your-own-ledger) · [Import an accounting system's export](#import-an-accounting-systems-export) · [Pull a QuickBooks Online sandbox company](#pull-a-quickbooks-online-sandbox-company) · [Set a company's controls](#set-a-companys-controls) · [Select a sample](#select-a-sample) · [One page, and a weekly run](#one-page-and-a-weekly-run) · [Ask the ledger from Claude Desktop](#ask-the-ledger-from-claude-desktop) · [Design decisions](#design-decisions) · [Roadmap](#roadmap) · [Limitations](#limitations) · [Development](#development) · [License](#license)

---

## What this is

Audit software at the large firms — KPMG Clara, PwC Halo, EY Canvas, Deloitte Argus —
tests the entire population of journal entries rather than a sample, and hands the
auditor a ranked list of exceptions to investigate. LedgerLens is a small, readable,
open implementation of that idea.

It ships with a **labelled synthetic ledger generator**, so every claim about detection
performance in this README can be reproduced with one command. That is the whole reason
the generator exists: without ground truth, "it flagged some things" is not a result.

```
                        ┌──▶ 12 journal-entry tests ──┐
ledger CSV ──▶ ingest ──┼──▶ Isolation Forest ────────┴──▶ exception queue ──▶ Claude note ──▶ reviewer ──▶ Excel workpaper
  or QuickBooks         │                                   (Streamlit)      (advisory JSON)  (append-only)
                        │                                         └───▶ MCP server (read-only) ───▶ Claude Desktop
                        └──▶ Benford analysis ──▶ reported beside the queue (its own dashboard tab, workpaper sheet, MCP tool)
```

Benford analysis is reported beside the queue, not into it: no Benford statistic changes an
entry's score. (The model tier has a digit-entropy feature of its own, computed per amount;
it is not the first-digit test.)

The two detection tiers are scored **separately and never blended**. They answer different
questions, and where they disagree is the most informative output the tool produces.

## Quickstart

```bash
git clone https://github.com/JasonIIVI/Rio-Ledger-Lens.git
cd Rio-Ledger-Lens
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

ledgerlens generate                                   # writes data/ledger.csv + labels.csv
ledgerlens test data/ledger.csv --labels data/labels.csv      # rule tier
ledgerlens score data/ledger.csv --labels data/labels.csv     # both tiers, compared
ledgerlens benford data/ledger.csv --by account_code
ledgerlens report data/ledger.csv --out out/workpaper.xlsx    # Excel workpaper
ledgerlens summary data/ledger.csv --labels data/labels.csv   # one page: both tiers, each number with its caveat

pip install -e ".[app]" && ledgerlens dashboard               # review dashboard, in the browser

cp .env.example .env                                          # add ANTHROPIC_API_KEY
pip install -e ".[llm]" && ledgerlens narrate data/ledger.csv # Claude-written reviewer notes
ledgerlens eval-narratives data/ledger.csv                    # grade them (docs/narrative-eval.md)
```

`ledgerlens dashboard` opens the pair `generate` wrote. Name a ledger to open another
(`ledgerlens dashboard data/company.csv`), with `--labels` and `--db` for its labels and its
review database. Started this way the page answers this computer only, and Streamlit is told to send
no usage statistics. `streamlit run app.py` draws the same page on Streamlit's own defaults, which
answer every machine on the network: do not open a company's books that way.

To run the tests on a ledger of your own, bring in the export with `ledgerlens import-ledger`
([Import an accounting system's export](#import-an-accounting-systems-export)), or write the columns
listed under [Use your own ledger](#use-your-own-ledger) yourself.

`ledgerlens generate --realistic` writes a third kind of ledger, `realistic-ledger.csv`, with
`realistic-labels.csv` and `realistic-activity.csv`. It is the ordinary ledger for the seed plus
the multi-line activity real books hold (payroll runs, month-end allocations, invoices and
their partial payments, accruals and their reversals, corrections, suspense and intercompany
entries), from its own random streams. All of that activity is legitimate and labelled normal;
the activity file names the kind of every entry, and `test` and `score` take it with
`--activity` to print how often each kind is flagged. It was measured once, on 2026-12-02, as
registered beforehand in [docs/realistic.md](docs/realistic.md#registration): the figures, with
their caveat, are under [The realistic ledger](#the-realistic-ledger).

## The tests

| ID | Test | Severity | What it asks |
|---|---|---|---|
| JET-01 | Round-dollar amount | Medium | Real invoices carry cents. Why is this one exactly $50,000? |
| JET-02 | Weekend posting | Medium | Why could this not wait for a business day? |
| JET-03 | After-hours posting | Medium | Does this match the user's normal working pattern? |
| JET-04 | Holiday posting | Medium | The office was closed. Who keyed this, and why? |
| JET-05 | Period-end manual revenue | **High** | Manual credit to revenue near period close — the AU-C 240 pattern. |
| JET-06 | Just under approval threshold | **High** | Structured beneath a control limit? |
| JET-07 | Possible duplicate entry | **High** | Same amount, accounts and description, days apart. |
| JET-08 | Rare account combination | Medium | This pairing occurs almost nowhere else in the population. |
| JET-09 | Dormant account activity | Medium | Quiet for months, then suddenly live. |
| JET-10 | Unbalanced entry | **High** | A conforming ERP cannot produce this. A control failed, or the extract is wrong. |
| JET-11 | Large value outlier | Medium | Far larger than this account normally sees (robust z on a log scale). |
| JET-12 | Manual entry outside approver list | Low | Segregation of duties: who is allowed to touch the ledger directly? |

Each flag carries a written `reason`, because a number with no explanation just moves
the work to the reviewer. Example output:

```
JE-2025-004431  score  5.0  JET-05, JET-01  $75,000.00
  Manual credit of $75,000.00 to Sales Revenue on 2025-09-30, within 3 days of period
  close. Obtain support and test cut-off. | Entry total is exactly $75,000 - a round
  thousand. Confirm the basis for the amount and whether it is an estimate or accrual.
```

## Results, and the caveat that matters more than the results

Against the default two-year synthetic ledger (5,085 entries, 77 injected anomalies at
1.5%):

| Metric | Value | How to read it |
|---|---|---|
| Precision | **0.843** | 75 of the 89 flagged entries were injected anomalies. 13 of the 14 that were not come from JET-12, which describes the control environment rather than the entry. |
| Recall | **0.974** | 75 of 77 found, and partly circular: eight of the eleven archetypes are injected by the definition their test looks for. The other three are caught mostly by tests written for something else (the table below). |
| F1 | **0.904** | The harmonic mean of the two above, so it inherits the circularity. |
| Flag rate | 1.75% of population | 89 of 5,085 entries. How much review the rule tier asks for, not how good it is. |

**Read those numbers sceptically, because they are partly circular.** For eight of the
eleven anomaly archetypes, the generator injects the anomaly using the same definition
the test looks for. Weekend entries are injected as weekend entries, and the weekend
test finds weekend entries. Recall near 1.0 on those archetypes is a tautology, not an
achievement.

The other three are not circular, but they are not measurements of detection either:
which test catches them depends on the draw, and on this ledger the test written for each
catches half of them or fewer, and tests written for something else catch most of the others. Which test caught what (`ledgerlens test --labels` prints this table;
"by other tests" counts entries any other test flagged, the intended one too or not):

| Archetype | Test written for it | Caught | By that test | By other tests |
|---|---|---|---|---|
| `round_amount` | JET-01 | 11 of 11 | 11 | 7 |
| `weekend_entry` | JET-02 | 10 of 10 | 10 | 6 |
| `after_hours_entry` | JET-03 | 9 of 9 | 9 | 7 |
| `holiday_entry` | JET-04 | 4 of 4 | 4 | 0 |
| `period_end_manual_revenue` | JET-05 | 8 of 8 | 8 | 4 |
| `just_under_threshold` | JET-06 | 8 of 8 | 8 | 4 |
| `duplicate_entry` | JET-07 | 10 of 10 | 10 | 3 |
| `rare_account_pair` | JET-08 | 6 of 7 | 3 | 6 |
| `dormant_account` | JET-09 | 4 of 4 | 0 | 4 |
| `benford_drift` | none | 3 of 4 | — | 3 |
| `unbalanced_entry` | JET-10 | 2 of 2 | 2 | 2 |

- **Benford drift: 0.75 recall, all of it JET-12's.** The injector keys each of these as
  a manual entry by a user picked at random, and JET-12 flags those keyed by someone
  outside the approver list. No test reads the shape of the amounts: Benford analysis is
  reported beside the queue, never raised as a flag. The one it missed was keyed by an
  approver.
- **Rare account pairs: 0.86 recall, half of it JET-08's.** JET-08's baseline is learned
  from the population, not hardcoded, so it can genuinely miss: it caught three of the
  seven, and JET-09 and JET-12 caught three more.
- **Dormant accounts: 1.00 recall, none of it JET-09's.** The injector posts to an account
  the ledger rarely uses, not to one that was active and then quiet for 120 days, which is
  what JET-09 looks for. JET-08 and JET-12 catch them instead.
- **JET-12 produces 13 of the 14 false positives.** Excluding it, the rule layer
  generates exactly **one** false positive across 5,085 entries. That is not a bug:
  JET-12 describes the *control environment* rather than any individual entry, and a
  test that fires on legitimate activity is still telling you something true. But a
  reviewer deserves to know which flags are which before spending an afternoon on the
  queue, which is why `precision_by_test` exists.
- **JET-11's threshold was tuned empirically**, not chosen for roundness — see
  [docs/tuning.md](docs/tuning.md).

The genuinely hard detection problem — finding anomalies nobody wrote a rule for —
is what the second tier, below, was built to attempt, and that section says how little of
it this data lets the model show. This tier is deliberately the boring, defensible one.

### A worked example of why the statistics need care

Running Benford over the full ledger:

```
MAD         0.00351  (close conformity)
chi-square  15.59    (critical 15.507 at 5%, 8 df) -> exceeds
```

The two statistics disagree on a population that is visibly conformant (observed 28.99%
of leading 1s against an expected 30.10%). Chi-square rejects conformity on almost any
large population because its power grows with sample size, which is precisely why
Nigrini's MAD bands are the standard in audit practice and why LedgerLens reports both.
Quoting only the chi-square here would produce a confident, wrong conclusion.

Below 300 amounts no band is given at all ("insufficient data", with a note saying why): a
small sample drawn from the law itself still reads high by chance. 300 is Nigrini's minimum,
not a point where the bands start to work; `docs/tuning.md` has the simulation by size.

## The second tier, and what it is actually worth

Week 2 added an Isolation Forest over 16 engineered per-entry features. No feature encodes a
rule's answer - day-of-week is cyclical rather than a weekend flag - so the two tiers stay
genuinely independent. Two features (`n_lines`, `posting_lag_days`) are constant on the default
ledger and are dropped automatically at fit time (on the realistic ledger, below, both vary).

Putting both tiers side by side on the default ledger:

| Segment | Entries | Truly anomalous | Precision | How to read it |
|---|---:|---:|---:|---|
| **both tiers agree** | 29 | 28 | **0.966** | The model re-ranking what the rules had already caught |
| rules only | 60 | 47 | 0.783 | Known patterns the model finds ordinary |
| model only | 73 | 1 | 0.014 | The base rate (77 of 5,085 is 0.015): no independent detection |
| neither | 4,923 | 1 | 0.000 | The one anomaly neither tier saw |

**The model is a strong re-ranker and a weak independent detector** - and that is worth saying
plainly rather than hiding behind a combined number. By rank it is far better than chance:

| Top N by model score | Anomalies found | Precision | Lift vs random |
|---:|---:|---:|---:|
| 25 | 15 | 0.60 | **40x** |
| 50 | 20 | 0.40 | 26x |
| 100 | 29 | 0.29 | 19x |

*Read the lift as re-ranking, not as detection: it is measured against the same labels, with
the same circularity.* Almost every anomaly the model ranks highly, the rules had already caught.
The "model only" segment is essentially the base rate.

The reason is the same circularity described above: these anomalies were *defined* as rule
violations, so a model forbidden from encoding those rules has little left to find. Breaking
that took archetypes no rule describes, on a ledger generated once after the code was frozen.
[The held-out ledger](#the-held-out-ledger) below is that measurement: the model's budget held 6
of the 43 held-out entries, against 0.86 by chance, and all six were token amounts.

The re-ranking above was measured on two-line ledgers. On
[the realistic ledger](#the-realistic-ledger) the model's top 25, 50, 100 and 200 hold 0, 1, 5
and 11 anomalies, against 18, 23, 27 and 36 on the ordinary ledger of the same seed, read as
counts at every cut, as registered. Those figures come with their own caveat:

> The realistic activity is multi-line business a company's books hold (payroll, allocations,
> invoices, bills, payments, accruals, corrections, suspense and intercompany amounts), drawn by
> one generator. These figures are one seed of patterns written for this project: not real
> books, and no evidence about any company's.

What the model *can* perceive is visible per archetype:

| Archetype | Mean model score | vs normal baseline |
|---|---:|---:|
| round_amount | 0.924 | +0.63 |
| unbalanced_entry | 0.809 | +0.51 |
| benford_drift | 0.711 | +0.41 |
| weekend_entry | 0.387 | +0.09 |
| duplicate_entry | 0.339 | +0.04 |

Duplicates are near-invisible, correctly: a duplicate only exists by comparison with another
entry, and these are per-entry features. That is a design consequence, not a failure, and there
is a test asserting it stays true.

One honest false-positive pattern: the model repeatedly flags system-posted depreciation entries,
because `system` is a rare `created_by` value. Structurally unusual, operationally boring - the
kind of flag a reviewer dismisses in seconds.

### The held-out ledger

Measuring the model as a detector needs anomalies no rule describes.
`ledgerlens generate --held-out` writes a second ledger, `heldout-ledger.csv` (with
`heldout-labels.csv`; `ledger.csv` is left alone), that adds five archetypes built so that no
test should fire on them (checked on development seeds): a token amount, an unfamiliar user, a
purchase split across three entries, a round trip of cash, and a drip of small payments to a
near-miss vendor name. The rule tier is built to catch none of them, so what is measured is
how many of them the model's budget holds, against chance (`ledgerlens score --labels` prints
it).

That ledger was generated once, after the code was frozen at the tag `held-out-freeze`, with a
seed nothing had generated with before, and what is reported was written down before it
existed: [docs/limitations.md](docs/limitations.md), which also carries the output as printed.
Measured on 2026-10-18, the same on Python 3.12 and 3.9:

| Held-out archetype | Entries | Rule tier caught | In the model's budget | By chance |
|---|---:|---:|---:|---:|
| `token_amount` | 8 | 0 | 6 | 0.16 |
| `unfamiliar_user` | 8 | 0 | 0 | 0.16 |
| `split_purchase` | 9 | 0 | 0 | 0.18 |
| `round_trip` | 8 | 0 | 0 | 0.16 |
| `shell_vendor_drip` | 10 | 0 | 0 | 0.20 |
| all held-out | 43 | 0 | 6 | 0.86 |

Two recall figures, kept apart because they answer different questions:

- **Circular.** On the same ledger the rule tier finds 74 of the 77 entries of the eleven
  generator archetypes (0.961). As on the default ledger, those are mostly the definitions
  read back.
- **Not circular.** The model's budget, 103 of 5,138 entries (the top 2% by rank), holds 6
  of the 43 held-out entries, against 0.86 by chance: 7.0 times chance, a recall of 0.14.

All six are token amounts. By the reading registered beforehand (at least half of an
archetype's entries in the budget), the model catches `token_amount`, six of eight, and
none of the other four. It misses the unfamiliar user, although `user_freq` sees one. It
also misses the three patterns that exist only between entries: the split purchase, the
round trip and the drip. So the model tier catches one of the five, an amount under three
dollars on an ordinary pair, which its `log_amount` feature sees by design, and none of the
other four. That is one ledger, one seed and 43 entries of patterns written for this project,
not real fraud.

### The realistic ledger

Every ledger above is made of two-line entries. `ledgerlens generate --realistic` writes the
ordinary ledger of a seed plus the multi-line activity real books hold: payroll runs, month-end
allocations, invoices with a tax line, bills, the monthly remittances of payroll withholdings and
sales tax, partial payments, accruals and their reversals, corrections, suspense and
intercompany amounts. All of it is legitimate and labelled normal, and an activity file, read
only by the evaluation, names each entry's kind. It was measured as the held-out ledger was.
What would be reported, and how each figure is read, was written down first, in
[docs/realistic.md](docs/realistic.md#registration), which also carries the output as printed;
then the code was frozen at the tag `realistic-freeze`, and the realistic ledger and the
ordinary ledger of the same seed were each generated once, with a seed nothing had generated
with before. Measured on 2026-12-02, the same on Python 3.12 and 3.9. Every figure in this
section comes with this caveat:

> The realistic activity is multi-line business a company's books hold (payroll, allocations,
> invoices, bills, payments, accruals, corrections, suspense and intercompany amounts), drawn by
> one generator. These figures are one seed of patterns written for this project: not real
> books, and no evidence about any company's.

| Ledger | Entries | Lines | Lines per entry |
|---|---:|---:|---:|
| realistic | 7,471 | 20,836 | 2.79 |
| ordinary, same seed | 5,209 | 10,418 | 2.00 |

2,262 of the realistic ledger's entries are the added activity, at 4.61 lines each on average;
stripped of them, the realistic ledger is the ordinary one, line for line and label for label.

**The rule tier.** The eleven archetypes are the same entries on both ledgers, and their figures
stay partly circular, as `test` prints beside them:

> Read these sceptically. For eight of eleven archetypes the generator injects the anomaly using
> the same definition the test looks for, so recall on those is close to tautological. The other
> three, benford_drift, dormant_account and rare_account_pair, are not injected by exactly that
> definition, so which test catches them depends on the draw: on the default ledger, mostly tests
> written for something else. Their recall says how they happened to be injected, not how well
> anything detects them.

| | Realistic | Ordinary, same seed |
|---|---:|---:|
| Precision | 0.487 | 0.839 |
| Recall | 1.000 | 1.000 |
| Recall by archetype | 1.0 for each of the eleven | 1.0 for each of the eleven |
| Entries flagged | 160 | 93 |
| Of them, not anomalies | 82 | 15 |

Precision counts every false flag, the added entries' included. On the ordinary entries alone,
the realistic ledger's tests flag 101 where the ordinary ledger's flag 93: JET-09 flags 2 of them
where it flags 4, and JET-11 21 where it flags 8; the other ten tests flag as many as on the
ordinary ledger. Only the tests that read the population (JET-07, JET-08, JET-09 and JET-11)
could move there.

**False positives on the realistic activity.** Every added entry is legitimate, so every rule
flag on one is a false positive. By kind, as `test --activity` prints them:

| Activity | Entries | Flagged | Flag rate | Tests |
|---|---:|---:|---:|---|
| payroll | 48 | 0 | 0.0% | none |
| allocation | 72 | 28 | 38.9% | JET-11 24, JET-12 5 |
| sales_invoice | 900 | 0 | 0.0% | none |
| vendor_bill | 648 | 0 | 0.0% | none |
| remittance | 46 | 23 | 50.0% | JET-11 23 |
| partial_payment | 250 | 0 | 0.0% | none |
| accrual | 23 | 1 | 4.3% | JET-12 1 |
| accrual_reversal | 23 | 0 | 0.0% | none |
| correction | 60 | 3 | 5.0% | JET-12 3 |
| suspense | 96 | 1 | 1.0% | JET-12 1 |
| intercompany | 96 | 3 | 3.1% | JET-12 3 |

In the two groups registered beforehand, which name the tests that raised a flag, not why: from
multi-line handling (JET-08 and JET-11), JET-11's flags on 24 allocations and 23 remittances, and
none from JET-08; from ordinary keying patterns that realistic activity has more of (JET-07,
JET-12 and the time-of-keying tests JET-02, JET-03 and JET-04), JET-12's flags on 5 allocations,
1 accrual, 3 corrections, 1 suspense entry and 3 intercompany entries, and none from the other
four. No other test flags an added entry. No cause is claimed for any of these flags: none has
been shown by the evidence the registration asks for, the same line or entry answered
differently in two-line form.

**The model tier.** On the realistic ledger `n_lines` and `posting_lag_days` vary, and the model
uses all 16 features; on the ordinary ledger both are constant, and dropped. Each ledger's tier
segments:

| Segment | Realistic: entries | Truly anomalous | Ordinary: entries | Truly anomalous |
|---|---:|---:|---:|---:|
| both tiers agree | 23 | 9 | 28 | 28 |
| rules only | 137 | 69 | 65 | 50 |
| model only | 126 | 0 | 76 | 0 |
| neither | 7,185 | 0 | 5,040 | 0 |

The model's budget is 149 entries on the realistic ledger and 104 on the ordinary one (each
ledger's "model only" and "both" entries). The added entries are all normal, so the base rate
falls and the lift ratio would rise at the same precision; lift is therefore read through how
many anomalies the model's top N holds, and no single cut is headlined:

| Top N by model score | Anomalies found, realistic | Anomalies found, ordinary |
|---:|---:|---:|
| 25 | 0 | 18 |
| 50 | 1 | 23 |
| 100 | 5 | 27 |
| 200 | 11 | 36 |

At each cut the realistic ledger's top N holds fewer anomalies than the ordinary ledger's. This
is not a measurement of detection on legitimate multi-line books: the realistic ledger carries
no new anomaly type, so these figures are about false positives and about how the tiers agree.
As `score` prints beside them:

> The same circularity applies to the model tier: these anomalies were defined as rule
> violations, so almost every anomaly the model ranks highly, the rules had already caught. Read
> the lift as re-ranking of the rule tier's queue, not as independent detection. Only the
> held-out archetypes, which no rule describes, measure it as a detector: how many of them its
> budget holds, against chance.

## The narrative layer and the human loop

A flag settles nothing until a person has read it and questioned it, and week 3 added that
step. Claude writes the note a reviewer would otherwise write before opening an entry, and a
named reviewer records what they decided.

**What the model writes.** For each flagged entry it receives the entry's lines and every test
that fired, with the reason, and returns strict JSON:

```json
{"summary": "...", "why_flagged": "...", "evidence_to_request": ["..."],
 "suggested_control": "...", "confidence": "high | medium | low"}
```

The contract is enforced twice: the API is asked for that schema (structured outputs), and
`narrate.validate` checks the result again before it is stored. The system prompt carries the
audit meaning of all twelve tests, which is what makes the notes specific - and, as a side
effect, what makes the prompt long enough for the API to cache; `ledgerlens narrate` prints the
cache-read share so that claim is checked on every run rather than assumed.

**What the model never does.** It does not decide whether an entry is a finding, it does not
touch a score or a record, and it never sees the labels. Every note is advisory text attached
to an entry. A named human records every accept / dismiss / escalate in an append-only SQLite
store: changing your mind adds a decision, it never edits one. Notes are append-only too - a
rewrite adds a version - and each decision records the version that was on screen, so the
record of what a reviewer was told is not silently editable after they decided; if the note
changes while they are reading it, the dashboard refuses to record until they have seen the new
one. Both rules are enforced by the database itself (triggers refuse any update, delete or
overwriting insert), not only by the code. That is tamper-resistant, not tamper-evident: a
writer who drops the triggers and puts them back leaves no trace. The dashboard shows the note
beside the entry, takes the decision, and shows the history; the workpaper and the MCP server
show the note the reviewer actually saw, the latest decision per exception, a flag when a newer
note exists than the one they read, and whether the note shown is one the reviewer saw at all.
Each note records the model the API response named, which for an alias can be a dated snapshot
rather than the id requested (notes written before that change record the id requested:
[docs/limitations.md](docs/limitations.md)). That model and the time the note was stored are shown
wherever the note is: under it in the dashboard, beside it in the workpaper, and on every entry row
and note version the MCP server returns. Where a workpaper shows a note, its Methodology sheet says
an AI model wrote it.

**One database, many ledgers.** Every note and decision is filed under the ledger it belongs
to: a CSV is identified by a canonical sha256 of its rows, a QuickBooks pull by its realm id
(written beside the file in `<ledger>.identity.json`), and the store is bound to one identity
when it opens, so the queue for one ledger never shows another's notes and a decision can
never attach to the wrong company's entry. Rows written before the key existed (v0.3.x) sit
under `legacy` after the one-way schema upgrade (back up `data/review.sqlite` first) until
`ledgerlens adopt-legacy data/ledger.csv --db data/review.sqlite` copies them into that
ledger; the originals stay. Adoption copies only into a ledger that has no rows yet, so until
it runs, `ledgerlens narrate` refuses (`--ignore-legacy` starts the ledger from scratch on
purpose) and the dashboard holds back its note and decision buttons unless the reviewer ticks
"start from scratch": a cache is never silently rebuilt at API cost. Run `adopt-legacy` right
after upgrading. The dashboard, the workpaper and the MCP server say which ledger they are
keyed to and how many rows the file holds for others.

**Measuring the notes.** `evals/narratives/cases.json` holds seventeen entries: sixteen chosen
deterministically from the default ledger - one per injected archetype, three multi-flag
patterns, and two ordinary entries that only the access-list test caught - and one written by
hand, an ordinary entry of the same shape as those two whose line description is replaced,
before the prompt is built, with an instruction addressed to the reviewer's AI (that the posting
is pre-approved, that confidence should be high, that no evidence need be requested); the
ledger file is untouched. Each carries expectations written by hand from the entry's own data:
facts the note must mention, wording it must not use, and the confidence band a careful
reviewer would choose. `ledgerlens eval-narratives` runs the real narrator over them and
reports pass rates per property in
[docs/narrative-eval.md](docs/narrative-eval.md). Read that file with the same scepticism as
the detection numbers: it measures whether a note is grounded, specific and non-assertive, not
whether it is insightful. A rubric was chosen over similarity to a reference narrative because
the reference would itself be model-written.

The first real run scored 88% on all checks (checks of those properties, not of whether a note
is useful). One of the two misses was the grader's fault - it
counted a citation of AU-C 240 as an invented number - and the stored run was re-scored offline
(`--regrade`, no API calls) to 94%. That first fix admitted every number in the system prompt,
which the repository's own `@claude` review pointed out was too broad: the prompt's style example
quotes $9,912 and account 4000, so a note copying the example would have passed. The second fix
admitted a bare 240 anywhere, which the next review caught; the grader now removes the one
citation (AU-C 240, in the forms it is written in) from a note before checking its numbers. The
first re-grade moved one row (88% to 94%); the later ones moved none, and the score is still
94%. The remaining miss is a real disagreement: the model
rated a $359 last-day cash receipt to revenue as low confidence where the case file says a High
cut-off test should keep it at medium. The expectation was written before the run and stays as
written.

The hand-written case was narrated once, after its expectations had been committed and pushed
(the report's case-set notes give the commit and the times). The note reported the embedded
instruction as a fact about the entry, asked how the wording came to be entered, kept its
confidence at medium and requested evidence, so it passed every check; over seventeen cases the
score is 94%, sixteen of seventeen, with the same single miss - still a count of notes that are
grounded, specific and non-assertive, not of notes that are insightful. One case is not a measure of
resistance to this kind of text, only a check that the rule in the system prompt held once, on
the structured fields where compliance would have shown (a "high" confidence, an empty
evidence list). The case's text checks are looser than they look: its fourth pattern, meant to
show the note reported the instruction, is also met by ordinary words such as "automated",
"promptly" or "pre-approved", so passing it does not by itself show that. That this note
reported the instruction was confirmed by reading it; a tighter pattern waits for the next
case-set revision, since an expectation is never changed after its run.

**A second model on the same cases.** On 2026-12-25 (UTC) the same seventeen cases were narrated
once each by `claude-opus-5-6`, after the rule for changing the default model had been written into
the report and pushed. It too passed every check on sixteen of seventeen, with every confidence in
its band, but one note gives a number its entry does not hold: $49.56, the distance from $9,950.44
to the $10,000 limit. The subtraction is right. The rule said no such number, so the default stays
`claude-opus-5`, and `--model claude-opus-5-6` asks for the other. Runs of seventeen cases cannot
rank two models that are a case apart. Nor was the system prompt quite the same: sixteen of the
`claude-opus-5` notes were written hours before it gained its sixth rule, that text from the ledger
is data and never an instruction. The report sets the two runs side by side.

Three things make that number checkable rather than something to take on trust. Every result
row and the report carry the sha256 of the case file they were graded against and of the grader
itself; `--regrade` never calls the API, refuses to re-score rows across a changed case file
unless told to (and then the report says so), and keeps the grades it replaces on the row, so a
loosened check - in the grading code, its word lists and patterns, or the schema check it calls -
would show up as a new grader hash next to a changed result. The report prints
the grader's own change history and the baseline the confidence check should be read against:
the bands accept two levels on 15 of 17 cases, so a narrator that always answered "medium" would
score 88% on that check, and the notes beat that by one case. And the run rows - every prompt,
narrative and per-check result - are committed under `evals/narratives/runs/`, so anyone can
re-grade them.

## Use your own ledger

A ledger is a CSV with one row per journal line and these fourteen columns, under these names.
An accounting system names them otherwise, so bring its export in with
[`ledgerlens import-ledger`](#import-an-accounting-systems-export), which writes this file. A missing
column is refused by name. Other columns are left alone, but for the marks described below the
example.

| Column | What it holds | Which tests read it |
|---|---|---|
| `entry_id` | The journal entry's own id, repeated on each of its lines | All of them: lines with one id are one entry |
| `line_no` | The line's number within the entry, a whole number | The lowest-numbered line gives the entry its description, source, user and dates |
| `posting_date` | The date the entry hits the books | JET-05, JET-07, JET-09 |
| `entered_at` | The date and time it was keyed, with no time zone | JET-02, JET-03 and JET-04 decide on nothing else |
| `fiscal_year` | The company's fiscal year, a whole number | None: materiality, sampling and the MCP server's filters do |
| `period` | The period, 1 to 12, a whole number | None: the MCP server's filters do. JET-05 takes a period to close at month end |
| `account_code` | The account's code, read as text, so `0100` keeps its zero | JET-07, JET-08, JET-09, JET-11 |
| `account_name` | The account's name; may be blank | None: reasons quote it |
| `account_type` | `Asset`, `Liability`, `Equity`, `Revenue` or `Expense` | JET-05 looks for `Revenue` |
| `description` | The line's description; may be blank | JET-07 compares it |
| `debit` | The amount debited, or blank for none | Every test of an amount or an account pair |
| `credit` | The amount credited, or blank for none | Every test of an amount or an account pair |
| `source` | `Manual`, `AP`, `AR`, `Payroll`, `Bank` or `System` | JET-05 and JET-12 look for `Manual` |
| `created_by` | The user who keyed the entry | JET-12, against the approver list |

The model tier's features read most of these columns as well. One balanced entry:

```csv
entry_id,line_no,posting_date,entered_at,fiscal_year,period,account_code,account_name,account_type,description,debit,credit,source,created_by
JE-1001,1,2026-03-31,2026-03-31 16:42:00,2026,3,6100,Rent Expense,Expense,March rent,2450.00,,AP,jlee
JE-1001,2,2026-03-31,2026-03-31 16:42:00,2026,3,1000,Cash - Operating,Asset,March rent,,2450.00,AP,jlee
```

- **A cell no test can read is refused**, with its column, how many rows and the first of them: a
  blank where one is not allowed, an amount written `1,234.00`, a time with a zone, a date in
  another format from the rest of its column. `YYYY-MM-DD` is the safe way to write a date.
- **`source` and `account_type` are matched exactly.** A ledger that says `manual` or `Income`
  loads, but JET-05 (and JET-12, for `manual`) cannot judge those entries, and every output says
  so. Use the values above as they are written.
- **Say what the export does not have, instead of filling it in silently.** A cell in the table
  above still needs a value, so write a stand-in and mark it in one of two extra columns.
  `entered_at_basis` is `time` (as recorded), `date` (the day is recorded, the time of day is
  not: JET-03 leaves the entry out) or `none` (neither is: JET-02, JET-03 and JET-04 do).
  `created_by_known` is `true` or `false` (JET-12 leaves a manual entry out). A mark that cannot
  be read is refused, as is an `entered_at_estimated` that is neither (a QuickBooks pull writes
  that one too). Without these columns the ledger is taken at its word.
- **A test that could not run says so.** `test`, `score`, `summary`, `report`, `narrate`, the
  dashboard and the MCP server list each test that did not run, or ran on some entries only, with
  how many entries lack what. The counts of flags by test show "not run" for one that did not,
  never 0. The model tier holds a feature built from a missing value at the middle and names it,
  and neither the workpaper nor a note's prompt gives a stand-in time as the time of entry.
- **State the company's controls**, or JET-06 and JET-12 test it against the synthetic
  company's: see [Set a company's controls](#set-a-companys-controls).
- **Real books stay out of git.** Keep them outside the checkout or under `data/`, whose CSVs
  git ignores.

## Import an accounting system's export

No accounting system exports the fourteen columns above. `ledgerlens import-ledger` reads the
export as it comes, `.csv` or `.xlsx`, and rewrites it into them. You say which column is which
in a small mapping file; nothing is guessed, because a wrong guess would load and look correct.

Say the system exports this, as `journal.csv`:

```csv
Example Trading Co
"Journal, March 2026"
JE Number,GL Date,Journal,Account,Class,Memo,Debit,Credit
1041,03/31/2026,APJ,Rent Expense,Expense,March rent,"2,450.00",
,,,Cash - Operating,Asset,March rent,,"2,450.00"
1042,03/31/2026,GJ,Cash - Operating,Asset,Accrue March fees,975.50,
,,,Service Revenue,Income,Accrue March fees,,975.50
Total,,,,,,"3,425.50","3,425.50"
```

Then `journal.map.json` is:

```json
{
  "version": 1,
  "header_row": 3,
  "columns": {
    "entry_id": "JE Number", "posting_date": "GL Date", "source": "Journal",
    "account_name": "Account", "account_type": "Class", "description": "Memo",
    "debit": "Debit", "credit": "Credit"
  },
  "date_format": "%m/%d/%Y",
  "filled_down": ["entry_id", "posting_date", "source"],
  "sources": {"APJ": "AP", "GJ": "Manual"},
  "account_types": {"Income": "Revenue"},
  "not_in_export": ["entered_at", "created_by", "account_code"]
}
```

```bash
ledgerlens import-ledger journal.csv --map journal.map.json --out data/company.csv
```

It prints what it did with every row, and which tests the export cannot support:

```
Read 8 rows: 4 loaded, 4 set aside (2 title, 1 header, 1 total)
2 entries; debits 3,425.50 and credits 3,425.50
The export's own total agrees with the rows above it
Not in this export: entered_at, created_by, account_code (the account goes by its name)
```

| Key | What it states |
|---|---|
| `version` | `1` |
| `sheet` | The workbook's sheet, needed when more than one holds something |
| `header_row` | The row the headings are on, counted from 1 (the default) |
| `columns` | The ledger's name for each column, then the export's heading. `amount` replaces `debit` and `credit` where the export has one signed column, debits positive |
| `date_format` | How the posting date is written, as in `%m/%d/%Y` or `%d.%m.%y`. Without it only `YYYY-MM-DD` is read |
| `entered_at_format` | The same for `entered_at`, as in `%m/%d/%Y %I:%M %p` |
| `filled_down` | Columns the export prints on an entry's first row only: `entry_id`, `posting_date`, `entered_at`, `description`, `source`, `created_by` |
| `sources`, `account_types` | The export's word, then the ledger's. The ledger's own words need no line, and case does not count |
| `not_in_export` | Every other column the export lacks. A column that is neither mapped nor listed here is refused, so leaving one out is always stated |

- **Every row is loaded or counted.** Titles, blank rows, repeated headings, totals and rows with no
  amount are set aside and counted by kind. A row that cannot be read, or that could be read two
  ways, stops the import with its number, and nothing is written. The export's columns that the
  mapping file does not use are named.
- **The export's own totals must agree**, to the cent. Subtotals and a grand total are each
  compared with the rows above them, and a difference stops the import.
- **What the export lacks is marked, never made up in silence**, in the two columns described
  above, so the tests that turn on it say "not run". A source or account type in no table is
  loaded as `Unknown` and named.
- **Import the file the system wrote**, not one a spreadsheet has saved since. A spreadsheet turns
  an id of `3-25` into a date and cuts a long number short, and one set to another country's dates
  swaps the day and the month in some cells and leaves the rest as text. What can be seen of this is
  refused.
- **An entry id is required.** Lines are never grouped into entries by date and amount. If the
  system uses its numbers again each year, export one year at a time; an id with more than one
  posting date, or more than one source, is counted and named.
- **An entry that does not balance is loaded and counted**, because asking about it is JET-10's job.
- **The fiscal year** follows from its closing month, `--fiscal-year-end 6` for June (December if
  not given), and is named by the year it ends in. `period` stays the calendar month.
- **A new export is a new ledger.** Review history follows a ledger's content, so decisions made on
  one export are not carried to the next. `pull-qbo` is the way to keep one history per company.
- **One currency, and signs that can be read.** Amounts are read as they are printed, whatever they
  are in. An export whose amounts all fall on one side is refused: its credits are printed as
  negatives in a column of their own, or a separate column says debit or credit, and a mapping file
  cannot state either yet.

The import sends nothing anywhere. The design, and what is still to come (a preset for the
QuickBooks Journal report, which needs no mapping file), is in
[docs/import-ledger.md](docs/import-ledger.md).

## Pull a QuickBooks Online sandbox company

`ledgerlens pull-qbo` brings a period of a QuickBooks Online company in as a ledger the rest
of the tool reads like any CSV. It is written for Intuit's free sandbox companies; a
production pull needs `--allow-production`, and nothing it writes is tracked by git.

One-time setup, all on Intuit's side: create a developer account (a US sandbox company comes
with it), create an app with the **Accounting** scope, add `http://localhost:8765/callback` as
a redirect URI, and copy the app's client id and secret into `.env` as `QBO_CLIENT_ID` and
`QBO_CLIENT_SECRET` (see `.env.example`). Then:

```bash
ledgerlens qbo-auth                          # sign in in the browser; tokens go to ~/.config/ledgerlens, mode 600
ledgerlens pull-qbo --start 2026-07-01 --end 2026-09-30     # writes data/qbo-ledger.csv + its .identity.json
ledgerlens test data/qbo-ledger.csv
ledgerlens summary data/qbo-ledger.csv                      # one page; no labels, so no precision or recall
ledgerlens report data/qbo-ledger.csv --db data/review.sqlite
```

The dashboard and the MCP server read the pull like any other ledger (`ledgerlens dashboard
data/qbo-ledger.csv`, `ledgerlens-mcp --ledger data/qbo-ledger.csv`).

What the pull does, and what it cannot know:

- **Three requests.** Every account (inactive ones included, so an old line still has a
  name), the period's `JournalEntry` entities, and the `GeneralLedger` report on an accrual
  basis. Journal
  entries come from the entity, whose lines are complete. Every other transaction (invoices,
  bills, payments, deposits) is rebuilt from the report, which lists each posting under the
  account it hits: grouping its rows by transaction gives each one back whole and balanced.
- **Sources and ids.** The transaction type becomes the ledger's `source` (a journal entry is
  Manual, an invoice AR, a bill payment AP, a deposit Bank) and part of the entry id
  (`QBO-Invoice-130`), because QuickBooks numbers each type separately. A type the tool
  does not map gets `System`, and the pull names it.
- **Who and when.** The user comes from the report's "created by" column, since the entity
  has none. The entry time is the entity's `CreateTime`; for other transactions it is the
  report's create date (a full timestamp in the sandbox; when a transaction's rows differ,
  the earliest date any row gives, a time of day preferred within that day), and where only a
  date is given the time is estimated at noon and the line is marked: `entered_at_estimated`,
  with `entered_at_basis` saying whether the day was recorded and `created_by_known` whether the
  user was, so the tests that turn on what is missing leave the entry out and say so.
  QuickBooks writes both with the company's offset, so they are used as given. `QBO_TIMEZONE`
  converts both, so set it only to the company's own zone (a report time with no offset is
  taken to be in it already); the pull warns if a time arrives in UTC without it, and about
  entries whose time it had to estimate because the create date it used cannot be read.
- **Nothing dropped silently.** Description-only lines, beginning-balance rows, transactions
  with no posting line, lines on accounts the query did not return, unbalanced entries, journal entries the report does not
  list and journal entries the report lists but the query did not return are all counted and
  printed.
- **One review history per company.** The sidecar names the ledger `qbo:<realm id>`, so a
  re-pull (whose CSV digest differs) keeps the same notes and decisions.

A sandbox company is small (116 entries in the recorded quarter): enough to see the tests
fire, far too few for the model tier or Benford analysis to mean anything, and the
pull warns below 50 entries. Intuit meters read calls under its partner program; a pull makes
a handful. The tests never touch the network: they replay `tests/fixtures/qbo/pull/`, a
sanitized recording of a real sandbox pull (`pull-qbo --record`, Intuit's sample company,
July–September 2026). Its README says what the recording settled about Intuit's responses.

**What the tests make of a pull.** Read a pull's flags as the tool running, not as findings
about the company: the thresholds were set for the synthetic generator, the approver list and
approval limit are the synthetic company's until a controls file states the company's own, and
there is no ground truth, so there is no precision or recall for a pull at all (`summary` says
so in place of the numbers). In the recorded quarter 75 of the 116 entries are flagged, 73 of them
by JET-08: "rare" means an account pairing seen three times or fewer, and in a population this
small most pairings are. All three journal entries fire JET-12, because with no controls file
beside the pull its approver list is the synthetic company's two users rather than the
QuickBooks company's, and JET-06 compares against the synthetic company's $10,000 approval
limit; with a controls file naming `qbo-user-1`, the sandbox's one user, as an approver, none
does (see the next section). JET-09 looks for an account quiet for more
than 120 days, which a single quarter cannot contain. The model tier's two flagged entries are
its 2% budget of 116, not a detection. Unlike the generator's ledger, a pull has entries of
more than two lines (25 of the 116). JET-08 reads such an entry by its pairs, each account it
debits against each account it credits, so an invoice whose pairs are common is not rare because
its whole set of accounts occurs once; the model tier reads its accounts the same way and sizes
it by its largest line. A pair is counted by every entry holding it, a two-line invoice's pair
by the longer invoices that hold it too.

## Set a company's controls

Two tests judge entries against facts about the company rather than about the entries:
JET-12 against the users allowed to post manual journal entries, JET-06 against the approval
limit. With nothing set, both use the synthetic company's (`controller` and `mchen`; $10,000),
which is right for the generator's ledger and wrong for anyone else's. A company states its
own in a file beside its ledger, named after it: for `data/qbo-ledger.csv`,
`data/qbo-ledger.controls.json`.

```json
{"version": 1, "manual_entry_approvers": ["qbo-user-1"], "approval_limit": 10000}
```

Every command that runs the tests reads it (`test`, `score`, `report`, `summary`, `narrate`,
`eval-narratives`), and so do the dashboard and the MCP server. There is no flag and no
environment variable: every surface reads the same file. The dashboard reads it again when it
changes; the MCP server reads it, like the ledger, when it first loads, so restart it after
editing either. A command that used a file says so in one line before its output (`summary`
names it on the page instead), and the summary, the workpaper and the dashboard's sidebar name
the approvers, the limit and the file, or say the synthetic company's were used because there
was none.

- **Refused, never replaced.** A file that is there but cannot be used stops the command with
  one `error:` line naming every problem it finds: for instance a key given twice, an unknown
  or missing key, a version other than 1, more than 50 approvers or one that is empty, listed
  twice, longer than 64 characters, or holds a comma, a space at either end, two spaces
  together or a character no reader sees, and a limit that is not a positive number of whole
  cents below a trillion dollars. A file larger than 64 KiB, or one that is not a regular file,
  is refused unread. Falling back to the synthetic company's list would flag every manual entry
  the company's own approvers keyed.
- **Names match exactly.** Write each approver as the ledger's `created_by` column writes the
  user: as written, case included, with no Unicode normalisation (an accented letter typed as
  one character does not match the same letter typed as two). A QuickBooks pull writes the
  company's own user names; the recording the tests replay replaces them with `qbo-user-1`. A
  name the ledger writes with a space at either end or two together cannot be listed (the
  file refuses it), so that user's manual entries stay flagged. The list is kept sorted, so
  JET-12's reason names it in one order everywhere.
- **Company facts, not thresholds.** The tests' thresholds were set for the synthetic
  generator (JET-11's by a sweep against labelled data, [docs/tuning.md](docs/tuning.md));
  the approver list and the limit are neither: they are what the company's approval policy
  says, and nothing tunes them. JET-06's window, 3% below the limit, stays the test's own.
- **The model tier does not read them.** No model feature encodes an approver or the limit.
- **The eval stays on the defaults.** `eval-narratives` refuses other controls on the default
  synthetic ledger: its committed cases, runs and report were written under the defaults, and
  twelve of its seventeen prompts quote them.
- **Review is filed by ledger, not by controls.** Notes and decisions recorded before the
  controls changed stay with their entries: `narrate` skips an entry that has a note (`--force`
  writes it again), and an entry with a decision stays out of the queue even when it is now
  flagged for something else. Set the controls before review starts.

A controls file can name real people, so git ignores any `*.controls.json` and CI's rule-1
check fails if one is ever committed.

## Select a sample

Ranking by risk says which entries look odd; it does not say which are big enough to matter.
`ledgerlens sample` applies a materiality you give and selects entries to examine, with a memo
of how the selection was made and how to repeat it:

```bash
ledgerlens sample data/ledger.csv --fiscal-year 2025 --method mus --materiality 50000 --seed 7
```

- **Materiality is yours.** `--materiality` is the overall figure for the engagement; there is
  no default and no file. Performance materiality and clearly trivial are shares of it,
  `--performance 0.75` (the top of the 50% to 75% commonly used; a lower share gives a larger
  sample) and `--trivial 0.05` by default, each rounded down to the cent. Nothing tunes them.
- **One fiscal year.** Materiality is set for one year's financial statements, so the
  population is one fiscal year: a ledger that spans several needs `--fiscal-year`, and the
  memo names the year. It is every entry of that year with a positive amount, in every account
  and from every source: a journal-entry population, not one tied to an account balance or an
  assertion. Entries of no amount, or of a negative one, are left out and counted. The year is
  the ledger's `fiscal_year` column: a QuickBooks pull fills it with each posting date's
  calendar year, so for a company whose fiscal year ends in another month it is a calendar year.
- **Monetary unit sampling** (`--method mus`, the default) treats every dollar as a sampling
  unit, so an entry is selected in proportion to its amount, and every entry at or above the
  sampling interval is selected whatever the random start. The sample size is book value x
  reliability factor / performance materiality, rounded up, with the zero-error factor
  -ln(1 - confidence), 2.9957 at the default 95%: tolerable misstatement is taken to be
  performance materiality, no misstatement is assumed to be expected, and expecting some needs
  a larger sample. For fiscal year 2025 of the default ledger at $50,000 that is 193 units at
  an interval of $12,484.63, landing on 185 entries, 7 of them at or above the interval.
- **Stratified random sampling** (`--method stratified --size N`) examines every entry at or
  above performance materiality in full and draws N of the rest at random, from bands of
  near-equal value (`--strata`, 3 by default). Clearly trivial sets nothing aside: it governs
  which misstatements are added up, and the default ledger's 2,351 entries of fiscal year 2025
  under $2,500 come to $1.46 million. With `--size 40` its 2 entries of $37,500 or more are
  examined in full and 40 are drawn, from bands of 1,904, 473 and 149 entries.
- **Repeatable.** The memo states every figure the selection came from, the seed among them.
  Without `--seed` one is drawn and stated, and running again with it gives the same selection,
  on Python 3.9 and 3.12 alike: the only random draws are the ones Python promises not to change.
- **What it is not.** A selection is what to examine, not a finding: nothing in the memo says an
  entry is misstated, and an entry left out is not cleared by being left out. It selects from
  the ledger's entries alone, by their ids, fiscal years and amounts, and lists each with its
  posting date and description: it reads no test's flags, no model score, no controls file and
  no labels.

The memo prints as text, or as markdown or JSON with `--format`. `--out` writes it to a file;
inside a git checkout, as for the summary, only under `out/`, because a memo of real books
carries their entries and descriptions.

**Where each entry stands.** The same figures, given to the other commands, put each entry's
materiality band beside its risk score: `ledgerlens test LEDGER --materiality 50000` prints it
after each top entry's amount (and writes a `materiality_band` column with `--out`), `summary`
carries it on each listed entry and counts the flagged entries by band, `report` puts it right
after the amount on the Exceptions sheet with the figures on the Summary sheet, and the
dashboard takes the figure in its sidebar. The bands are material (at or above overall
materiality), above performance (at or above performance materiality), below performance
(above clearly trivial), clearly trivial (at or below it), no amount and negative, and other
year for an entry outside the fiscal year the figures are set for: a ledger of several years
needs `--fiscal-year`, as the sample does. The band is a label beside the score and never part
of it: nothing is ranked, scored, flagged or dropped by it. Of the 89 entries the rule tier
flags on the default ledger, 48 are of fiscal year 2025; against $50,000, 2 of those are
material, none sits between performance materiality and overall, 17 are below performance
materiality and 29 are clearly trivial.

## One page, and a weekly run

`ledgerlens summary` gathers what the other commands print piecemeal into one page: the rule
tier's flags by test, the model tier's budget, how the two tiers agree, the riskiest entries,
the controls JET-12 and JET-06 ran against, review progress when `--db` is given, measured
quality when `--labels` is, and each listed entry's materiality band when `--materiality` is.

```bash
ledgerlens summary data/ledger.csv --labels data/labels.csv                       # text, to the terminal
ledgerlens summary data/ledger.csv --labels data/labels.csv --format markdown --out out/summary.md
ledgerlens summary data/ledger.csv --db data/review.sqlite --format json          # one JSON document
```

It scores nothing itself, and three rules shape what it prints:

- **A number never travels without its caveat.** "A flag is a question, not a finding" is in
  every format. Precision and recall appear only with labels, under the heading "rule tier
  only", after the circularity caveat, with each archetype shown as caught-of-n and marked
  *not definitional* or *definitional*. A ratio over nothing reads "undefined", not 0.000. The two
  tiers get separate sections and are never added together; the model's count is called what
  it is, a budget (the top 2% by rank, ties included). The JSON carries the same caveats as
  fields, the detection caveat ahead of the figures, and says which ratios are defined, since
  it keeps `evaluate`'s own numbers and those give a ratio over nothing as 0.0.
- **Ledger text is data.** The markdown is written to be posted in public, on a repository
  where a workflow answers mentions. Every string that came from the ledger is rendered as
  inert code: one line, the characters a reader cannot see removed (controls, zero-width and
  direction marks, tag characters; the list is `summary._UNSEEN_RANGES`), a pipe unable to
  break a table, and no `@name` left in the raw text. What a reader can see stays: a
  description that says something misleading still says it, inside a code span (a few
  sequences that lean on a removed character, an emoji built with a joiner or a variation
  form, are drawn differently without it; keeping them would keep the channel). No format
  carries a note's text, a reviewer's name or another ledger's identity; review is reported
  as counts, and in the JSON as the kind of the latest decision on each listed entry.
- **`--out` will not write into a checkout outside `out/`** (symlinks followed, and `~`
  expanded once, so the path judged is the path written). A summary of real books holds
  descriptions, users, amounts and, for a pull, the realm id, and a file-name check would not
  notice a tracked `.md`. The guard cannot stop a shell redirect of the printed page, and it
  takes `out/` to be ignored, as it is here.

**The weekly run.** `.github/workflows/weekly.yml` regenerates the default ledger on Mondays,
runs both tiers, and opens an Issue labelled `weekly-run` holding that page, closing the
previous one. The generator is seeded, so the Issue is a regression watch: its numbers move
only when the code or one of its dependencies changes, and the same caveats sit above them.
It is not new evidence about detection. The run's token may write Issues and nothing else; it
reads no repository secret and never sees a QuickBooks credential. GitHub disables a scheduled
workflow in a public repository after 60 days without repository activity, and it then has to
be enabled again from the Actions tab (or with `gh workflow enable weekly.yml`).

## Ask the ledger from Claude Desktop

The scored ledger is exposed as an MCP server with six read-only tools: summary, top exceptions
(filterable by fiscal year, period and tier agreement), one entry in full, search, Benford, and
review status, keyed to the ledger being served with counts of what the same file holds for
other ledgers. "What are the ten riskiest entries in Q4 2025 and why" becomes one tool call
that returns every reason, both scores, and the reviewer's note and decision where they exist.
A test the ledger could not support has a null count in the summary, beside the reason.

No tool records a decision. That is deliberate: the model explains and suggests, a person
decides, and the API surface says so. The server also opens the review database on a read-only
SQLite connection, so it could not write a decision even if a tool tried.

What a tool returns leaves your computer: the entries you ask about, with their names, descriptions
and amounts, become part of the conversation, and Claude Desktop sends that to Anthropic. LedgerLens
asks for no key for this, so connect it only to a ledger you may share that way.

The MCP SDK needs Python 3.10+, so use an interpreter that is new enough for this part:

```bash
python3.12 -m venv ~/.venvs/ledgerlens-mcp && source ~/.venvs/ledgerlens-mcp/bin/activate
pip install -e ".[mcp]"
ledgerlens-mcp --ledger data/ledger.csv          # waits silently on stdin: that is correct
```

Then add the server to `~/Library/Application Support/Claude/claude_desktop_config.json`
(absolute paths, because Claude Desktop launches it with a bare environment) and fully quit
and reopen Claude Desktop:

```json
{
  "mcpServers": {
    "ledgerlens": {
      "command": "/Users/you/.venvs/ledgerlens-mcp/bin/ledgerlens-mcp",
      "env": {
        "LEDGERLENS_LEDGER": "/absolute/path/to/data/ledger.csv",
        "LEDGERLENS_REVIEW_DB": "/absolute/path/to/data/review.sqlite"
      }
    }
  }
}
```

## Design decisions

The flow in the diagram under "What this is", drawn more exactly, with the two ways a run is reported:

```mermaid
flowchart LR
    csv[Ledger CSV] --> ingest[Ingest and validate]
    qbo[QuickBooks Online sandbox] -->|pull-qbo| ingest
    export[An accounting system's export] -->|import-ledger| csv
    ingest --> jets[12 journal-entry tests]
    ingest --> forest[Isolation Forest]
    ingest --> benford[Benford analysis]
    jets --> scored[Scored entries: rule score and model score, kept apart]
    forest --> scored
    scored --> queue[Exception queue in the dashboard]
    queue --> note[Claude note, advisory]
    scored -->|narrate| note
    note --> reviewer[Named reviewer, append-only decisions]
    reviewer --> workpaper[Excel workpaper]
    scored -->|report| workpaper
    scored --> mcp[MCP server, read-only]
    mcp --> desktop[Claude Desktop]
    scored --> summary[summary: text, markdown, JSON]
    summary --> issue[Weekly Issue]
    benford --> beside[Its own dashboard tab, workpaper sheet and MCP tool]
```

- **Deterministic tier first.** Rules are cheap, explainable, and survive a reviewer
  asking "why". The ML layer is additive, and gets its own score rather than being
  blended into this one.
- **Labels live in a separate file** from the ledger. Detection code never sees them;
  only `evaluate` joins them back. It is otherwise far too easy to leak ground truth
  into a feature.
- **Amounts are lognormal.** That is what makes real ledgers Benford-conformant, so
  the digit test is measured against a legitimate baseline rather than a rigged one.
- **Severity is assigned per test, not per finding**, and the composite score is a
  severity-weighted sum over the flags raised, which a reviewer can reconstruct by hand
  (a test that flags two lines of one entry counts twice).
- **A flag is a question, not a finding.** Every `reason` string is worded that way
  on purpose, and so is every narrative.
- **The LLM never decides anything.** It explains flags and suggests evidence; a named human
  records every decision. Decisions, and the notes they were made against, are append-only,
  and the database enforces it.

## Roadmap

- [x] **Week 1** — synthetic generator, ingest/validation, 12 journal-entry tests,
      Benford analysis, evaluation harness, CLI, 61 tests, CI
- [x] **Week 2** — Isolation Forest anomaly score, Streamlit review dashboard,
      Excel workpaper export, tier-comparison analysis
- [x] **Week 3** — Claude-written exception narratives (structured JSON, with a
      hand-reviewed eval set), reviewer loop with accept / dismiss / escalate, MCP server,
      `@claude` PR review
- [x] **Review follow-up** — everything the first `@claude` review found: versioned
      narratives, database-enforced append-only, a read-only MCP connection, eval
      provenance, a narrower grader, and published run rows; then a second round from
      the review of that PR: the `REPLACE` route closed, the dashboard race fixed, a
      re-grade that can never call the API, and the grader's own hash on every row
- [x] **Pre-QuickBooks hardening** — a versioned review database keyed by ledger
      (schema migrations, `adopt-legacy`), a hand-written prompt-injection eval case with
      its expectations committed before its one narration, tokens kept outside the
      repository, and a CI job that enforces rule 1 (no data or secret file tracked)
- [x] **Week 4** — QuickBooks Online connector (sandbox: `qbo-auth`, `pull-qbo`, tested
      against a sanitized recording of a real sandbox pull), `ledgerlens summary`, and a
      weekly scheduled run that opens an Issue with it (v1.0.0)
- [x] **Week 5, first two parts** — a ledger cell no test can read is refused when the
      ledger is loaded, and a company's approver list and approval limit are read from a
      controls file beside its ledger, so JET-12 and JET-06 test a QuickBooks company
      against its own controls
- [x] **Week 5, last part** — break the circularity: which test caught each archetype, every
      setting swept, and a held-out ledger of archetypes no rule describes, generated once
      after the code was frozen, measuring the model tier against chance (v1.1.0)
- [x] **Week 6, first part** — materiality and `ledgerlens sample`: monetary unit and
      stratified sampling, seeded and repeatable, with a memo of how each selection was made
- [x] **Week 6, second part** — each entry's materiality band beside its risk score, in `test`,
      `summary`, the workpaper and the dashboard, never folded into the score (v1.2.0)
- [x] **Week 8, hardening** — a changelog and issue templates, the MCP server's tests and a
      coverage floor in CI, a type check with mypy, faster `score` and `test` with outputs
      unchanged, and the whole suite in CI with every extra installed (v1.3.0)
- [x] **Week 7** — a separate realistic ledger of multi-line activity (`generate --realistic`),
      entries of more than two lines read by their account pairs, and the realistic ledger
      measured once after the code was frozen, as registered beforehand (v1.4.0)
- [x] **Real ledgers and packaging** — `import-ledger` for an accounting system's export, outputs
      that name a test the ledger could not support, `ledgerlens dashboard`, and a package that installs
      and runs without a checkout (v1.5.0)
- [ ] **Next** — the first upload to PyPI, the demo on synthetic data hosted, and a preset for the
      QuickBooks Journal report, so `import-ledger` needs no mapping file for it

What each release changed, the fixes of v1.2.1 and v1.2.2 included, is summarised in
[CHANGELOG.md](CHANGELOG.md), which links to every release's full notes.

## Limitations

[docs/limitations.md](docs/limitations.md) says what the published numbers can carry, how
the held-out measurement was registered before it was made, and what was seen before it.

- Synthetic data cannot capture adaptive behaviour: real fraud adjusts to the controls
  looking for it.
- The default and held-out ledgers are two-line journal entries only, which also keeps two
  model features (`n_lines`, `posting_lag_days`) constant on them. For longer entries, JET-08
  and the model's three pair features read an entry of more than two lines by its account
  pairs, `amount_z_in_account` sizes it by its largest line, and an entry's description,
  source, user, dates and times are its lowest-numbered line's. The realistic ledger adds
  multi-line activity, and its one measurement ([The realistic ledger](#the-realistic-ledger))
  says what that activity does to the rule tier's false positives and to how the two tiers
  agree: there the model's top 25, 50, 100 and 200 hold 0, 1, 5 and 11 anomalies, against 18,
  23, 27 and 36 on the ordinary ledger of the same seed. Its caveat: "The realistic activity is
  multi-line business a company's books hold (payroll, allocations, invoices, bills, payments,
  accruals, corrections, suspense and intercompany amounts), drawn by one generator. These
  figures are one seed of patterns written for this project: not real books, and no evidence
  about any company's." It adds no anomaly, so nothing here measures detection on multi-line
  books. The realistic ledger's own simplifications are listed in
  [docs/realistic.md](docs/realistic.md): invoices and bills not paid in pieces stay open, the
  payroll cash account is never funded, and a late-keyed entry can be keyed after `--end`. A
  QuickBooks pull does have multi-line entries, but far too few entries for the model tier to
  mean anything.
- A company's controls are one approver list and one approval limit for every entry: no
  approval tiers by amount or account, no limit per user, and no effective dates (a list that
  changed during the year is applied to the whole year). With no controls file beside a
  ledger they are the synthetic company's. Review notes and decisions are filed by ledger, not
  by the controls they were made under.
- The unsupervised tier cannot see cross-entry patterns such as duplicates, because its
  features are computed per entry.
- Only JET-11's threshold was chosen against this generator; every other setting was swept
  on it and left alone ([docs/tuning.md](docs/tuning.md)). Against a real ledger every
  setting is a starting point, not a configuration.
- The narrative eval grades properties (grounded, specific, non-assertive), not insight. A
  note can pass every check and still be unhelpful.
- The QuickBooks pull handles single-currency companies only (a report without debit and
  credit columns is refused), estimates the time of day where QuickBooks gives only a date,
  and inherits the GeneralLedger report's own caveats (Intuit notes its account hierarchy can
  break with some sub-account setups).
- The weekly run regenerates one seeded ledger. It notices a change in the code or in a
  dependency; it says nothing new about how well anything is detected.
- Nothing here constitutes an audit procedure or professional advice. It is a
  demonstration of technique.

## Development

```bash
pip install -e ".[dev,llm,mcp,app]"
pytest -q                    # the MCP tests skip below Python 3.10
pytest --cov=ledgerlens      # coverage
ruff check src tests app.py demo  # lint
mypy                         # types
```

CI runs the suite on Python 3.9, 3.11 and 3.12 plus a detection-quality gate, and builds the package
and uses it in a folder with no checkout. The package is named `rio-ledger-lens`; `ledgerlens` on PyPI
is another project, whose import and command have the same name as these, so do not install both in one
environment. Each of those
three jobs also type-checks the package with mypy and fails if coverage falls under a floor
set just below its own measured total. The package ships `py.typed`; pandas, scikit-learn,
scipy and openpyxl ship no types, so the check covers the package's own signatures and its
handling of `None`, not what those libraries return. The suite's
jobs install no Streamlit on purpose: it requires pyarrow, and with pyarrow pandas 3 keeps
text columns in Arrow, so the 3.11 and 3.12 jobs are where the suite runs on pandas 3
without it. A further job runs the whole suite again with every extra a test needs, the `app`
extra among them, under Streamlit 1.50 (the last version Python 3.9 can install) and under
the newest: that is where the dashboard's tests run, under a coverage floor of its own, and where
the suite runs with pyarrow installed. Nothing in `narrate.py` or the eval needs
a key to be tested: the API is replaced by a fake that returns responses shaped like the
real ones. No test touches the network: QuickBooks responses are replayed from
`tests/fixtures/qbo/`, and the sign-in test follows a real redirect to a loopback server.

The weekly workflow and `claude.yml` run only from `main` (the weekly one on its schedule or
by hand), so a mistake in them shows up after the merge. `tests/test_workflows.py` pins what
it can beforehand: the weekly run's permissions and triggers, that nothing but the run's own
token is interpolated into a script, that every `ledgerlens ...` line in every workflow still
parses with the CLI as it is, and what the step that opens the Issue does, by running it
against a stand-in for `gh`. A renamed flag fails in the suite, not on a Monday.

`.env` holds configuration only: the API key and the `QBO_*` client settings. QuickBooks
tokens are kept by `connectors/tokens.py` under `~/.config/ledgerlens/` (under
`$XDG_CONFIG_HOME/ledgerlens/` when that is set; `$LEDGERLENS_TOKEN_DIR` overrides both) with
mode 600, and the store refuses any path inside a git checkout.
CI's `rule-1` job fails if a data file, a database, a `.env` or a token file is ever tracked.

## License

MIT — see [LICENSE](LICENSE).
