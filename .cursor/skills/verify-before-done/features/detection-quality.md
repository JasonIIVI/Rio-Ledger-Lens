# Detection quality

The Detection quality tab shows precision, recall and F1 for the labelled ledger, then the caveat, then recall by archetype. Without a labels file it says so and shows no figures.

## Sub-features

- `quality-figures` shows Precision, Recall and F1 when labels cover the ledger.
- `quality-caveat` shows the detection caveat with those figures.
- `quality-archetype` shows the recall-by-archetype table.

## How to get to it (user POV)

- Open the dashboard and choose the Detection quality tab.
- The labels path in the sidebar is what decides whether figures appear. Launch points it at the generated `labels.csv`.

## Driving it with verify.py

Preconditions:

- Doctor reports `problems: none`.
- The labels file from launch is the sidebar default. If the page says `Provide a labels CSV to see measured detection quality.`, the precondition failed. Do not pass the recipe by hiding that sentence.

- **Open the tab.** `verify.py drive quality` clicks the tab named `Detection quality` and waits for `Recall by archetype`.
- **Labels held.** The page does not say `Provide a labels CSV`. It does say `Read these sceptically`. The drive saves `tab-quality.png`.
- **Proof.** The screenshot shows the three figures and the caveat. The figures are the synthetic ledger's. They are already qualified by the caveat on the same screen.

## Gotchas

- A labels file that does not cover the ledger's entries is set aside, and the sidebar says the detection quality is not shown. That is a failed drive, not a different success.
- Do not quote the three figures without the caveat that is on the screenshot.
- This tab reads the same flags as `ledgerlens test`. The tab screenshot does not replace `test.log`, and `test.log` does not show that the tab rendered.
