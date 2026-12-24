# Loading a real ledger: design

Status: approved by the maintainer on 2026-12-23. The first pull request ("not run" in every
output) and the second (the command, with a mapping file) are built; the `qbo-journal` preset is not.

## What this is for

LedgerLens reads one layout, the fourteen columns in the README. No accounting system exports
it, so today a real ledger has to be reshaped by hand. This adds a command that reads an export
as it comes, and makes every output say which tests the export could not support.

The second half matters as much as the first. On the default synthetic ledger:

| What the ledger lacks | What happens today |
|---|---|
| Entry times (noon on the posting date stands in) | JET-03, after hours, raises 0 flags instead of 9 and looks clean |
| The user who keyed the entry | JET-12, approver list, flags 396 entries instead of 43 |
| The expected spelling (`manual`, `Income`) | JET-05 and JET-12 raise 0 flags, with no message |

## Three decisions that shape it

1. **No preset for the General Ledger report.** That report lists rows by account, and its
   export does not carry the transaction id the API gives. In the recorded sandbox quarter,
   grouping its rows by date, type, number and name joins 10 of 117 transactions to another one,
   and every joined group still balances, so no check would reveal it. The Journal report lists
   each entry as its own block, so it is the source.
2. **What is missing is marked in the ledger, not in a file beside it.** A file beside a ledger
   can be lost when the ledger is moved, and the tests would then run on invented values. Extra
   columns travel with the rows, handle a ledger where only some entries lack a time, and leave
   the ledger's digest unchanged (checked).
3. **The "not run" reporting comes first, in its own pull request.** It also corrects ledgers
   loaded today, QuickBooks pulls included.

## The command

```bash
ledgerlens import-ledger journal.xlsx --preset qbo-journal --accounts accounts.xlsx --out data/company.csv
ledgerlens import-ledger export.csv --map company.map.json --out data/company.csv
```

It reads CSV and Excel, writes a ledger CSV, and passes the result through `ingest.prepare`
before saving it. It uses the same output guard as `pull-qbo`: inside a git checkout it writes
only to `data/`, and never over the synthetic ledger. What it prints (made-up numbers):

```
Read 418 rows: 297 loaded, 121 set aside (3 title, 1 header, 117 total)
116 entries; debits 48,210.55 and credits 48,210.55
The export's 117 totals agree with the rows above them
Not in this export: entered_at, created_by
Assumed: the fiscal year ends in December (change it with --fiscal-year-end)
```

## Rules

1. **Every row is accounted for.** Loaded rows plus set-aside rows equal the rows read, each kind
   counted. A row the reader does not recognise is an error, not a skipped row.
2. **Totals must agree.** Where the export prints subtotals or a total, they are compared to the
   cent with what was loaded. A difference stops the import and names the first entry.
3. **An entry id is required.** With `qbo-journal` it comes from the blocks. With a mapping file
   it must be a column. Entries are never guessed from dates and amounts.
4. **Nothing is invented without a mark.** See the next section.
5. **An unbalanced entry is loaded and counted**, because finding it is JET-10's job.
6. **Sources and account types are translated by stated tables**, ignoring case. A value in no
   table becomes `Unknown` and is named in the output.
7. **A negative debit is a credit**, and the reverse. The number of such lines is printed.
8. **A date that could be read two ways is refused** unless the mapping file states the format.

## When a test cannot run

| Not known | Written to the ledger | Tests that leave the entry out |
|---|---|---|
| Time of day, date known | noon, `entered_at_basis` = `date` | JET-03 |
| Keying date and time | posting date at noon, `entered_at_basis` = `none` | JET-02, JET-03, JET-04 |
| User | `unknown`, `created_by_known` = false | JET-12 |
| Source | `Unknown` | JET-05, JET-12 |
| Account type | `Unknown` | JET-05 |

Each test then has one of three states: ran, ran on some entries (with the count), or not run
(with the reason). `test`, `score`, `summary`, the workpaper, the dashboard and the MCP server all
show it, from one function in `jets.py`. A test that did not run shows "not run", never 0.

The same function reads ledgers that did not come from the importer. A `source` or `account_type`
outside the lists in `schema.py` counts as unknown, which ends the silent `manual` and `Income`
case. A pull made before this change marks estimated times without saying whether the date was
real, so its estimated entries are left out of all three keying tests until it is pulled again.

The model tier still runs. A feature built from an unknown value is held constant, so no entry is
ranked on something nobody recorded, and the output names those features.

When everything is known nothing extra is printed. The default, held-out and realistic ledgers
carry only known values, so their figures, digests and stored prompts do not move.

## The mapping file

```json
{
  "version": 1,
  "header_row": 5,
  "columns": {
    "entry_id": "JE Number", "posting_date": "GL Date", "account_code": "Acct",
    "account_name": "Account", "account_type": "Class", "description": "Memo",
    "amount": "Net", "source": "Journal"
  },
  "date_format": "%m/%d/%Y",
  "sources": {"GJ": "Manual", "APJ": "AP"},
  "account_types": {"Income": "Revenue"},
  "not_in_export": ["entered_at", "created_by"]
}
```

`amount` is one signed column, debits positive; `debit` and `credit` replace it where the export
has two. A column that is neither mapped nor listed in `not_in_export` is an error, so leaving
something out is always a stated choice. The file is read as strictly as a controls file: an
unknown key, a repeated key or a column the export lacks is refused.

Required: the entry id, the posting date, an account code or name, and the amounts. Worked out:
line numbers, the period (the calendar month), and the fiscal year from its closing month.

Three keys and these checks were added while the command was built and reviewed, so that nothing is
guessed. Each check stops the import, because what it catches would load and look correct:

| Added | Why |
|---|---|
| `sheet` | A workbook with more than one filled sheet does not say which is the ledger |
| `entered_at_format` | `date_format` is for the posting date; the date of keying is often written another way |
| `filled_down` | An export that prints the entry's id once leaves the lines below it blank, and so does a line that lost its id. Only the first may be carried down |
| One heading for `posting_date` and `entered_at` | The keying tests would judge the posting date and look as if they had run |
| A row with both a debit and a credit, and no total label | It is a subtotal, which would double the ledger, or `1,200.00` without its quotes, read as 1 and 200 |
| A row longer than the heading row | The same comma, where the row does have a cell too many |
| Dates and text in one date column | A spreadsheet set to another country's dates made other dates of some cells and left the rest |
| A blank id on a row with its own date, source or user, under `filled_down` | An entry the system gave no number would join the one above, and still balance |
| An id or account that is a date, or a number cut short (`2.02503E+11`) | Two entries could share what is left of their ids |
| Every amount on one side | The credits are printed as negatives in their own column, or the sign is in another column |
| `1.500` | 1.50, or a European fifteen hundred |

A total is recognised by its label or by holding nothing but amounts. An export does not say what a
total covers, so it agrees when it equals the rows above it from the top, or from just below any
earlier total.

## What it will not do

1. Guess which column is which. A wrong guess would load and look correct.
2. Carry decisions from one export to the next. Review history follows a ledger's content, so a
   new export starts a new history. `pull-qbo` remains the way to keep one history per company.
3. Handle more than one currency, or a sign that stands in a column of its own. The columns it does not
   use are named, so a currency column is not passed over in silence.
4. Send anything anywhere. The import is local. `narrate` still sends entry text to the API, and
   the import says so in one line.

## Ways it could be built

| Way | Trade-off |
|---|---|
| **Presets and a mapping file into the existing columns (chosen)** | One new module. Everything after `ingest.prepare` keeps one format |
| Detect the columns automatically | Easier to start, but a wrong match is silent |
| Let every module accept missing columns | No invented values at all, but it touches every module and the ledger digest that review history depends on |

## Order of work

| Pull request | Content | Waits for |
|---|---|---|
| 1 | "Not run" in every output, for every ledger | approval of this design |
| 2 | `import-ledger` with a mapping file, CSV and Excel | pull request 1 |
| 3 | The `qbo-journal` preset and the account list | a Journal and an Account List export from a QuickBooks sandbox company |

v1.5.0 carries the first two. The third follows in a later release.

The ledger is written beside its destination, read back and compared, and only then moved into place.

## How it will be checked

1. The pinned tests for the three published ledgers pass unchanged.
2. The default ledger, written out in an export's layout and imported again, raises the same
   flags as the original.
3. Each missing value, alone and on some entries only, gives the state in the table above on
   every output.
4. The sandbox Journal export loads with every row accounted for and its total matched to the
   cent.
5. Test data is synthetic or from the sandbox, as rule 1 in `CLAUDE.md` requires.

## Not confirmed yet

The Journal export's exact layout (title rows, blank repeated cells, subtotal rows), its column
names, and whether it can include "Create Date" and "Created By". Intuit publishes no
description of it that a search found. The preset is written from the sandbox export, not from
an assumption.
