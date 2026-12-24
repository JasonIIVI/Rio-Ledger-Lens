# LedgerLens

Audit analytics over general ledger data: twelve journal-entry tests, Benford's Law digit
analysis, an anomaly score, and a review dashboard. Each flag carries its reason in plain
English. A flag is a question for a reviewer, not a finding.

```bash
pip install "rio-ledger-lens[app]"

ledgerlens generate                                           # a synthetic ledger, with labels
ledgerlens test data/ledger.csv --labels data/labels.csv      # the journal-entry tests
ledgerlens report data/ledger.csv --out workpaper.xlsx        # an Excel workpaper
ledgerlens dashboard                                          # the review dashboard, in the browser
```

**Do not install it beside the package called `ledgerlens`.** That is another project, with an
import and a command of the same name, and the two overwrite each other. Give this one a virtual
environment of its own. `ledgerlens --version` says which one you have.

## Your own ledger

`ledgerlens import-ledger` reads a CSV or Excel export through a small mapping file that says which
column is which. It loads or counts every row, and compares the export's own totals to the cent.
When an export lacks what a test needs, such as the time of entry, every output says that the test
did not run. The
[README](https://github.com/JasonIIVI/Rio-Ledger-Lens#import-an-accounting-systems-export) has a
worked example.

## What leaves your computer

Nothing, unless you ask for it. The tests, the workpaper and the dashboard run on your machine.
Three features send data out:

1. A Claude note sends the text of the entry it explains to the Claude API, with your API key.
2. A QuickBooks Online pull talks to Intuit, with your sign-in.
3. The MCP server gives Claude Desktop the entries you ask about: names, descriptions and amounts.
   Claude Desktop sends them to Anthropic as part of your conversation. LedgerLens asks for no key
   for this, so connect it only to a ledger you may share that way.

## Where it runs

Python 3.9 or later, on macOS and Linux. It is not tested on Windows, and the QuickBooks Online pull
is refused there, because its sign-in is kept in a folder that only your account can read.

## Extras

| Extra | Adds |
|---|---|
| `app` | the review dashboard (Streamlit) |
| `llm` | reviewer notes written by Claude, advisory only |
| `mcp` | a read-only server, so that Claude Desktop can answer questions about a ledger (Python 3.10 or later) |

## How well it detects

The [README](https://github.com/JasonIIVI/Rio-Ledger-Lens#readme) gives every measured figure with
its caveat, and
[docs/limitations.md](https://github.com/JasonIIVI/Rio-Ledger-Lens/blob/main/docs/limitations.md)
says what they can carry. The main one: the default figures come from a synthetic ledger whose
anomalies were mostly written to the same definitions the tests look for, so they are partly
circular. Nothing here is an audit procedure or professional advice.
