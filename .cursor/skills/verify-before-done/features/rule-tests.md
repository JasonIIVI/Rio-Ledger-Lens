# Journal-entry tests

`ledgerlens test` runs the twelve journal-entry tests on a ledger and, when labels are passed, prints precision and recall with the detection caveat. The dashboard's queue is those tests. This flow is the command itself.

## Sub-features

- `test-run` runs every registered test and prints how many flags were raised.
- `test-reason` prints the top entries with a test id and a score, each flag's reason living on the dashboard for the same ledger.
- `test-caveat` prints the detection caveat ahead of the labelled figures.

## How to get to it (user POV)

- From a terminal, after the synthetic ledger exists: `ledgerlens test <ledger.csv> --labels <labels.csv>`.
- The same flags are what the Exception queue shows for that file. The command does not open the dashboard.

## Driving it with verify.py

Preconditions:

- `verify.py launch` has written the disposable `ledger.csv` and `labels.csv`.
- Doctor reports those paths. Do not pass a QuickBooks extract or the checkout's `data/` directory.

- **Run the tests.** `verify.py cli test` runs `ledgerlens test` on the disposable ledger and labels, with the disposable home as the working directory, and writes `test.log`.
- **Command result.** `test.log` contains `exit: 0`, a line beginning `Ran `, and `Read these sceptically`. Non-zero is a failure. The log is the proof: stdout, stderr and the exit code.
- **What the number is.** The figures in the log are the labelled synthetic ledger's, and the caveat in the same log is how they are read. The drive does not copy them into a changelog or a new measurement.

## Gotchas

- `--labels` is what makes the caveat and the figures print. Omitting it still runs the tests and is a different, weaker check. `prove` passes labels.
- The CLI top 10 is not the dashboard Inspect entry order. See the review-decision gotcha.
- This command does not write the review database and does not call the network.
- `verify.py` has no `narrate` or `pull-qbo` target. Those need credentials. Do not add a key so a log exists.
