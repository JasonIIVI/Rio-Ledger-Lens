# Benford

Benford's Law on the ledger's amounts is reported beside the queue. It does not change an entry's score. The dashboard has a tab. The CLI has `ledgerlens benford`.

## Sub-features

- `benford-tab` shows MAD, conformity and chi-square for the whole population.
- `benford-cli` runs the same analysis from the terminal, grouped by account when `--by account_code` is passed.

## How to get to it (user POV)

- In the dashboard, choose the Benford tab.
- In a terminal: `ledgerlens benford <ledger.csv> --by account_code`.

## Driving it with verify.py

Preconditions:

- Doctor reports `problems: none` and the disposable `ledger.csv`.
- The default synthetic ledger is large enough for a conformity band. A ledger under 300 amounts is a different screen (the small-sample note) and is not this recipe.

- **Open the tab.** `verify.py drive benford` clicks the tab named `Benford` and waits for `Conformity` and `MAD`. It saves `tab-benford.png`. `prove` runs this.
- **CLI, when the change is the command.** `verify.py cli benford` runs `ledgerlens benford` with `--by account_code` and writes `benford.log` (command, stdout, stderr, exit code). `prove` does not run this command. A change to the CLI's Benford output is not proved by the tab screenshot. Run `cli benford` as well and keep `benford.log`.
- **Proof.** The tab screenshot shows MAD, Conformity and the chart. The CLI proof is `benford.log` with `exit: 0`.

## Gotchas

- Non-conformity on the tab is a pointer. The caption on the tab says so. A proof that calls it a finding is wrong even if the number is on screen.
- `--by` on a column the ledger does not have is one `error:` line and a non-zero exit. `account_code` is a real column of the generated ledger. Do not point `--by` at a column to make the command fail unless that error is the change under test.
- The tab does not prove the CLI flags, and the CLI log does not prove the chart. Drive the one the change touched.
