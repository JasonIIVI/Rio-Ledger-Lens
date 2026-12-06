# Tier comparison

The Tier comparison tab puts the rule score and the model score side by side and says where they disagree. The scores are not combined into one number. With labels, the caveat is on the tab.

## Sub-features

- `tiers-open` shows the explanation that the two tiers answer different questions.
- `tiers-caveat` shows the detection caveat when labels are loaded.
- `tiers-table` shows the comparison table and the model-lift section.

## How to get to it (user POV)

- Open the dashboard and choose the Tier comparison tab. The page opens on Exception queue, so the tab is a click, not the first screen.

## Driving it with verify.py

Preconditions:

- Doctor reports `problems: none`.
- The disposable labels file is in the sidebar's default path, which launch arranged. Without labels the tab still draws, and it does not show the caveat. That is a failed precondition for this recipe, not a pass.

- **Open the tab.** `verify.py drive tiers` opens the instance, waits for the queue so the script has finished, clicks the tab named `Tier comparison`, and waits for `The rule tier and the model tier`.
- **Caveat.** The page text contains `Read these sceptically`. The drive saves `tab-tiers.png`.
- **Proof.** The screenshot shows the tab selected and the caveat visible. A shot of the queue does not prove this tab.

## Gotchas

- The model fit happens on the first load. Drive only after launch has reached `Why it was flagged`, which `drive tiers` waits for again.
- Do not average the two scores, in the proof or in a write-up of it. The tab's point is that they stay apart.
- The agreement counts are a small table. The screenshot is the proof of what the tab drew.
