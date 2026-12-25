"""Command line entry point.

    ledgerlens generate  - build a labelled synthetic ledger
    ledgerlens test      - run the journal-entry tests over a ledger
    ledgerlens benford   - run digit analysis, optionally segmented
    ledgerlens score     - run both tiers and compare them
    ledgerlens report    - write the Excel workpaper
    ledgerlens summary   - one page on a ledger, as text, markdown or JSON
    ledgerlens sample    - select entries to examine against a materiality you give, with a memo
    ledgerlens narrate   - write Claude narratives for the riskiest entries
    ledgerlens eval-narratives - grade the narrative layer against the case set
    ledgerlens adopt-legacy - file review rows from before ledgers were keyed under a ledger
    ledgerlens qbo-auth  - sign in to QuickBooks Online; tokens are kept outside the repo
    ledgerlens pull-qbo  - pull a period from QuickBooks Online into a ledger CSV
    ledgerlens import-ledger - bring in an accounting system's export through a mapping file
    ledgerlens dashboard - open the review dashboard on a ledger, in the browser
"""

from __future__ import annotations

import argparse
import calendar
import os
import sqlite3
import subprocess
import sys
import textwrap
import warnings
import webbrowser
from datetime import date, datetime
from importlib import metadata
from pathlib import Path

import pandas as pd

from . import __version__, evaluate, jets, narrative_eval
from .benford import SMALL_SAMPLE_NOTE, benford_test, segmented_benford
from .connectors import qbo
from .connectors.tokens import (
    Tokens,
    TokenStore,
    TokenStoreError,
    default_token_dir,
    repository_root,
)
from .controls import DEFAULT_CONTROLS, Controls, ControlsError, controls_path, load_controls
from .env import load_dotenv
from .generate import DEFAULT_SEED, HELD_OUT_SEED, ArchetypeSkipped, generate_ledger
from .importer import ExportError, import_rows, load_mapping, read_rows, write_ledger
from .ingest import (
    IdentityError,
    SchemaError,
    identity_path,
    ledger_identity,
    load_activity,
    load_csv,
    load_labels,
    quote,
)
from .ledger_context import LedgerContext
from .materiality import BAND_NOTE, FISCAL_YEAR_NOTE, bands, count_by_band, fiscal_year_for
from .model import combine, score_ledger
from .narrate import (
    DEFAULT_EFFORT,
    DEFAULT_MAX_TOKENS,
    DEFAULT_MODEL,
    NarrativeError,
    Narrator,
    NoteNotKept,
)
from .realistic import REALISTIC_SEED, RealisticActivity, generate_realistic_ledger
from .realistic import ActivitySkipped as RealisticSkipped
from .report import build_workpaper
from .review import CALLER_FAULTS, LEGACY_LEDGER_ID, ReviewStore
from .sampling import (
    DEFAULT_CONFIDENCE,
    DEFAULT_PERFORMANCE_SHARE,
    DEFAULT_STRATA,
    DEFAULT_TRIVIAL_SHARE,
    METHODS,
    Materiality,
    SamplingError,
    collect_memo,
    mus_select,
    render_memo,
    stratified_select,
)
from .sampling import FORMATS as SAMPLE_FORMATS
from .sampling import check_parameters as check_sample_parameters
from .schema import HeldOutType
from .summary import FORMATS as SUMMARY_FORMATS
from .summary import collect as collect_summary
from .summary import one_line
from .summary import render as render_summary


def _parse_date(text: str) -> date:
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"dates must look like YYYY-MM-DD, got {text!r}"
        ) from exc


def cmd_generate(args: argparse.Namespace) -> int:
    if args.realistic and args.held_out:  # two different ledgers: one file set cannot be both
        print("error: --realistic and --held-out build different ledgers; choose one")
        return 2
    # --held-out with no --seed is the held-out ledger itself, generated once, after the freeze;
    # --realistic with none is the realistic ledger's own, the same way.
    if args.seed is not None:
        seed = args.seed
    elif args.held_out:
        seed = HELD_OUT_SEED
    elif args.realistic:
        seed = REALISTIC_SEED
    else:
        seed = DEFAULT_SEED
    activity = None
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ArchetypeSkipped)
        warnings.simplefilter("always", RealisticSkipped)
        try:
            if args.realistic:
                lines, labels, activity = generate_realistic_ledger(
                    start=args.start,
                    end=args.end,
                    entries_per_day=args.entries_per_day,
                    anomaly_rate=args.anomaly_rate,
                    seed=seed,
                )
            else:
                lines, labels = generate_ledger(
                    start=args.start,
                    end=args.end,
                    entries_per_day=args.entries_per_day,
                    anomaly_rate=args.anomaly_rate,
                    seed=seed,
                    held_out=args.held_out,
                )
        except ValueError as exc:  # a range with no business day, or impossible parameters
            print(f"error: {exc}")
            return 2
    ours = (ArchetypeSkipped, RealisticSkipped)
    skipped = [str(w.message) for w in caught if issubclass(w.category, ours)]
    for w in caught:
        if not issubclass(w.category, ours):  # not this command's to word
            warnings.showwarning(w.message, w.category, w.filename, w.lineno)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    # never over the default ledger
    prefix = "heldout-" if args.held_out else "realistic-" if args.realistic else ""
    ledger_path = out / f"{prefix}ledger.csv"
    labels_path = out / f"{prefix}labels.csv"
    lines.to_csv(ledger_path, index=False)
    labels.to_csv(labels_path, index=False)

    print("Wrote {:,} lines / {:,} entries to {}".format(
        len(lines), lines["entry_id"].nunique(), ledger_path))
    held = ", {} of them held out".format(
        int(labels["anomaly_type"].isin(HeldOutType.ALL).sum())) if args.held_out else ""
    print("Wrote {:,} labels ({} anomalies, {:.2%}{}) to {}".format(
        len(labels), int(labels["is_anomaly"].sum()),
        labels["is_anomaly"].mean(), held, labels_path))
    if activity is not None:
        activity_path = out / "realistic-activity.csv"
        activity.to_csv(activity_path, index=False)
        added_ids = set(activity.loc[activity["activity"] != RealisticActivity.ORDINARY,
                                     "entry_id"])
        per_entry = lines.groupby("entry_id").size()
        added_lines = per_entry[per_entry.index.isin(added_ids)]
        print(f"Wrote {len(activity):,} activity rows to {activity_path}: {len(added_ids):,} realistic entries added, {float(added_lines.mean()) if len(added_lines) else 0.0:.2f} lines per "
              f"added entry (the whole ledger: {float(per_entry.mean()):.2f})")
    for note in skipped:
        print(f"Warning: {note}")
    beside = controls_path(ledger_path)
    if os.path.lexists(beside):  # left from an earlier ledger: it applies to this one now
        print(f"Note: {beside} sits beside the new ledger, so every command tests it against "
              "those controls rather than the synthetic company's; remove it to test against "
              "the synthetic company's")
    return 0


def _load_activity(path: str, df: pd.DataFrame) -> tuple[pd.DataFrame | None, str | None]:
    """``(activity, None)``, or ``(None, the line to print)``: the labels' loader, for the kinds.

    Evaluation only, like the labels (rule 2): the file is read here and joined to the flags
    in ``evaluate``, and no detection code sees it.
    """
    try:
        activity = load_activity(path)
        evaluate.check_activity(activity, df["entry_id"].unique())
    except evaluate.LabelsMismatchError as exc:
        return None, f"refused: {path}: {exc}"
    except KeyError as exc:
        return None, f"error: cannot read activity from {path}: missing column {exc}"
    except (OSError, ValueError) as exc:
        return None, f"error: cannot read activity from {path}: {exc}"
    return activity, None


def _print_activity(flags: pd.DataFrame, activity: pd.DataFrame) -> None:
    table = evaluate.flags_by_activity(flags, activity)
    table["activity"] = [one_line(a) for a in table["activity"]]
    table["tests"] = [one_line(t) for t in table["tests"]]
    table["flag_rate"] = [f"{rate:.1%}" for rate in table["flag_rate"]]
    print("\nFlags by activity type:")
    print(table.to_string(index=False))
    print("Every kind but ordinary is legitimate business, labelled normal: a flag there is a "
          "question the rules ask of normal books, not a finding.")


def _load_labels(path: str, df: pd.DataFrame) -> tuple[pd.DataFrame | None, str | None]:
    """``(labels, None)``, or ``(None, the line to print)`` when they cannot be used for ``df``.

    Rule 2 keeps the join inside ``evaluate``. This only turns away a file whose ids
    are not this ledger's, before any number is computed from the pairing.
    """
    try:
        labels = load_labels(path)
        evaluate.check_labels(labels, df["entry_id"].unique())
    except evaluate.LabelsMismatchError as exc:
        return None, f"refused: {path}: {exc}"
    except KeyError as exc:
        return None, f"error: cannot read labels from {path}: missing column {exc}"
    except (OSError, ValueError) as exc:
        return None, f"error: cannot read labels from {path}: {exc}"
    return labels, None


def _load_ledger(path: str) -> tuple[pd.DataFrame | None, str | None]:
    """``(lines, None)``, or ``(None, the line to print)`` when ``path`` is not a ledger.

    No such file, not a ledger, a cell that will not parse. The reason can quote a
    cell of the file: one line, no controls, like every error line that quotes ledger
    text.
    """
    try:
        return load_csv(path), None
    except (OSError, ValueError) as exc:
        return None, f"error: cannot read the ledger {path}: {one_line(exc)}"


def _load_controls(path: str) -> tuple[Controls | None, str | None]:
    """``(controls, None)``, or ``(None, the line to print)`` when the file beside ``path``
    cannot be used.

    No file is the synthetic company's controls. A file that is there is used or refused,
    never replaced by the defaults; the reason can quote the file: one line, no controls.
    """
    try:
        return load_controls(path), None
    except ControlsError as exc:
        return None, f"error: cannot use the controls file {one_line(exc)}"


def _say_controls(controls: Controls) -> None:
    """One line when the controls came from a file, so a run against a company's own
    approvers never reads as a run against the synthetic company's. The defaults print
    nothing, so a default run's output is what it always was."""
    if controls.source is not None:
        print(f"Controls from {one_line(controls.source)}: {one_line(controls.describe())}")


def _say_gaps(found: list[jets.Coverage]) -> None:
    """The tests that did not run, or ran on some entries only, ahead of the flags they did not
    raise. A ledger that records everything prints nothing, so its output is what it always was."""
    if not found:
        return
    print(textwrap.fill(jets.GAPS_NOTE, 96))
    for gap in found:
        print(textwrap.fill(gap.sentence(), 96, initial_indent="  ", subsequent_indent="    ",
                            break_on_hyphens=False))
    print()


def _add_materiality_arguments(parser: argparse.ArgumentParser, required: bool = False) -> None:
    """The flags a materiality is given with, the same on every command that takes one."""
    parser.add_argument("--materiality", required=required, metavar="DOLLARS",
                        help="overall materiality, your judgement for the engagement (no default)")
    parser.add_argument("--performance", metavar="SHARE",
                        help=f"performance materiality as a share of overall (default {DEFAULT_PERFORMANCE_SHARE})")
    parser.add_argument("--trivial", metavar="SHARE",
                        help=f"clearly trivial as a share of overall (default {DEFAULT_TRIVIAL_SHARE})")
    parser.add_argument("--fiscal-year", metavar="YEAR",
                        help="the fiscal year the figures are set for; needed when the ledger spans "
                             "more than one, because materiality is set for one year's financial "
                             "statements")


def _materiality_from(args: argparse.Namespace) -> tuple[Materiality | None, str | None]:
    """``(the figures, None)``; ``(None, None)`` when no materiality was given; or ``(None, the
    line to print)``: a share or a year without the figure it qualifies, or a figure that
    cannot be used. Settled before any ledger is read, as every other refusal of an argument."""
    if args.materiality is None:
        stray = [flag for flag, given in (("--performance", args.performance),
                                          ("--trivial", args.trivial),
                                          ("--fiscal-year", args.fiscal_year)) if given is not None]
        if stray:
            one = len(stray) == 1
            return None, "error: {} {} --materiality, the figure {}".format(
                ", ".join(stray), "needs" if one else "need", "it qualifies" if one else "they qualify")
        return None, None
    try:
        return Materiality(
            args.materiality,
            DEFAULT_PERFORMANCE_SHARE if args.performance is None else args.performance,
            DEFAULT_TRIVIAL_SHARE if args.trivial is None else args.trivial), None
    except SamplingError as exc:
        return None, f"error: {one_line(exc)}"


def _year_for(df: pd.DataFrame, args: argparse.Namespace) -> tuple[int | None, str | None]:
    """The fiscal year the band is given for, once the ledger is read, or the line to print:
    a ledger of several years needs it named, as the sample does."""
    try:
        return fiscal_year_for(df, args.fiscal_year), None
    except SamplingError as exc:
        return None, f"error: {one_line(exc)}"


def _say_bands(banded: pd.Series) -> None:
    """The two notes, then the flagged entries by band, as `test` prints them."""
    for note in (BAND_NOTE, FISCAL_YEAR_NOTE):  # ahead of the counts they qualify
        print(textwrap.fill(note, 96, initial_indent="  ", subsequent_indent="  ",
                            break_on_hyphens=False))
    print("Flagged entries by materiality band: " + ", ".join(
        f"{band} {count:,}" for band, count in count_by_band(banded).items()))


def _inert(table: pd.DataFrame, column: str) -> pd.DataFrame:
    """``table`` with one text column made one line each.

    A label file's archetype names and a ledger's segment keys are printed in the
    archetype and Benford tables as they were typed, control bytes and newlines
    included, otherwise; the ids and descriptions the other lists print already
    go through ``one_line``.
    """
    return table.assign(**{column: table[column].map(one_line)})


def _expand_home(text: str) -> Path:
    """``text`` as a path, ``~`` expanded only when it is the first character.

    A shell passes ``--out=~/x.md`` on as typed, so the tool expands it. But
    ``Path("./~/x.md").expanduser()`` would go to the home directory too, the ``./``
    being gone before expanduser looks, and every shell reads that spelling as the
    directory called ``~`` here. Raises RuntimeError for ``~name`` with no such user.
    """
    return Path(text).expanduser() if text.startswith("~") else Path(text)


def cmd_test(args: argparse.Namespace) -> int:
    only: list[str] | None = None
    if args.only is not None:  # checked before the ledger is read: run_all raised a KeyError
        # once each: a repeated id ran its test twice, doubling every flag and score
        only = list(dict.fromkeys(part.strip() for part in args.only.split(",")))
        unknown = [part for part in only if part not in jets.REGISTRY]
        if unknown:
            known = list(jets.REGISTRY)
            print("error: unknown test id(s): {} (known: {} to {})".format(
                ", ".join(quote(part) for part in unknown), known[0], known[-1]))
            return 2
    materiality, problem = _materiality_from(args)
    if problem:
        print(problem)
        return 2
    df, problem = _load_ledger(args.ledger)
    if df is None:
        print(problem)
        return 2
    controls, problem = _load_controls(args.ledger)
    if controls is None:
        print(problem)
        return 2
    labels = None
    if args.labels:
        labels, problem = _load_labels(args.labels, df)
        if problem:
            print(problem)
            return 2
    activity = None
    if args.activity:
        activity, problem = _load_activity(args.activity, df)
        if problem:
            print(problem)
            return 2
    _say_controls(controls)
    year = None
    if materiality is not None:
        year, problem = _year_for(df, args)
        if problem:
            print(problem)
            return 2
        print(f"Materiality {materiality.describe()}; fiscal year {year}")
    flags = jets.run_all(df, only=only, controls=controls)

    found = jets.gaps(df, only)
    not_run = sum(gap.state == jets.NOT_RUN for gap in found)
    _say_gaps(found)
    print("Ran {} test(s) over {:,} entries{}".format(
        (len(only) if only else len(jets.REGISTRY)) - not_run, df["entry_id"].nunique(),
        f"; {not_run} did not run" if not_run else ""))
    print("Raised {:,} flag(s) on {:,} entrie(s)\n".format(len(flags), flags["entry_id"].nunique()))

    if not flags.empty:
        summary = flags.groupby(["test_id", "test_name", "severity"]).size()
        summary = summary.reset_index(name="flags")
        print(summary.to_string(index=False))

    scored = jets.score_entries(df, flags)
    if materiality is not None:  # beside the score, never in it; the csv gets the column too
        scored = scored.assign(materiality_band=bands(scored, materiality, year))
        if not flags.empty:  # the flags table has no blank line after it; "Raised 0" has one
            print()
        _say_bands(scored.loc[scored["risk_score"] > 0, "materiality_band"])
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        scored.to_csv(args.out, index=False)
        print(f"\nScored entries written to {args.out}")

    top = scored[scored["risk_score"] > 0].head(args.top)
    if not top.empty:
        print(f"\nTop {len(top)} by risk score:")
        for r in top.itertuples():
            print(f"  {one_line(r.entry_id)}  score {r.risk_score:>4.1f}  {r.tests_fired}  "
                  f"${r.entry_amount:,.2f}"
                  + (f"  {r.materiality_band}" if materiality is not None else ""))

    if labels is not None:
        metrics = evaluate.evaluate(flags, labels, df["entry_id"].unique())
        print("\n--- evaluation against ground truth ---")
        # ahead of the numbers it qualifies; a hyphenated word is not split across lines
        print(textwrap.fill(evaluate.DETECTION_CAVEAT, 96, break_on_hyphens=False))
        print(evaluate.format_report(metrics))
        print("\nRecall by archetype:")
        print(_inert(evaluate.recall_by_archetype(flags, labels), "anomaly_type").to_string(index=False))
        print("\nCaught by the test written for each archetype, or by others:")
        shares = evaluate.attribution(flags, labels)
        shares["intended_test"] = shares["intended_test"].replace("", "none")
        print(_inert(shares, "anomaly_type").to_string(index=False))
        print("\nPrecision by test:")
        print(evaluate.precision_by_test(flags, labels).to_string(index=False))
    if activity is not None:
        _print_activity(flags, activity)
    return 0


def cmd_benford(args: argparse.Namespace) -> int:
    df, problem = _load_ledger(args.ledger)
    if df is None:
        print(problem)
        return 2
    if args.by:
        if args.by not in df.columns:
            # The groupby raised a KeyError: a traceback. The name is quoted as typed (a stray
            # space or another case is usually why it missed), and a header is ledger text.
            print("error: cannot segment by {}: not a column of this ledger (its columns: {})".format(
                quote(args.by), ", ".join(one_line(column) for column in df.columns)))
            return 2
        result = segmented_benford(df, by=args.by, min_n=args.min_n)
        if result.empty:
            # Segments are kept by their rows (lines), not by entries.
            print(f"No segment of '{args.by}' had at least {args.min_n} rows.")
            return 0
        print(f"Benford first-digit test, segmented by {args.by} (>= {args.min_n} rows):\n")
        if not result["sufficient_sample"].all():
            print(f"WARNING: {SMALL_SAMPLE_NOTE}\n")
        print(_inert(result, "label").to_string(index=False))
    else:
        r = benford_test(df["abs_amount"], label="ALL")
        print("Benford first-digit test over {:,} amounts".format(r["n"]))
        if not r["sufficient_sample"]:
            print(f"WARNING: {SMALL_SAMPLE_NOTE}")
        print("  MAD         {:.5f}  ({})".format(r["mad"], r["conformity"]))
        print("  chi-square  {:.2f}  (critical 15.507 at 5%, 8 df) -> {}".format(
            r["chi_square"], "exceeds" if r["exceeds_critical"] else "within"))
        print("\n  digit  observed  expected")
        for d in range(1, 10):
            print("    {}      {:>6.2%}    {:>6.2%}".format(
                d, r["observed_prop"][d], r["expected_prop"][d]))
        print("\nNote: non-conformity is a pointer, not a finding. Populations with "
              "price points,\nthresholds or a narrow value range fail this test for "
              "innocent reasons.")
    return 0


def cmd_score(args: argparse.Namespace) -> int:
    """Run both tiers and show how they agree."""
    df, problem = _load_ledger(args.ledger)
    if df is None:
        print(problem)
        return 2
    controls, problem = _load_controls(args.ledger)
    if controls is None:
        print(problem)
        return 2
    labels = None
    if args.labels:
        labels, problem = _load_labels(args.labels, df)
        if problem:
            print(problem)
            return 2
    activity = None
    if args.activity:
        activity, problem = _load_activity(args.activity, df)
        if problem:
            print(problem)
            return 2
    _say_controls(controls)
    flags = jets.run_all(df, controls=controls)
    scored = jets.score_entries(df, flags)
    try:
        model_scores, report = score_ledger(df, contamination=args.contamination)
    except ValueError as exc:  # a population the model cannot be fitted on: said, not raised
        print(f"error: {one_line(exc)}")
        return 2
    combined = combine(scored, model_scores, model_top_pct=args.model_top_pct)

    print(report.describe())
    print()
    _say_gaps(jets.gaps(df))
    print(f"Tier agreement across {len(combined):,} entries:")
    print(combined["agreement"].value_counts().to_string())

    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        combined.to_csv(args.out, index=False)
        print(f"\nCombined scores written to {args.out}")

    interesting = combined[combined["agreement"] == "model only"].head(args.top)
    if not interesting.empty:
        print(f"\nUnusual to the model but matching no rule (top {len(interesting)}):")
        for r in interesting.itertuples():
            print(f"  {one_line(r.entry_id)}  model {r.model_score:.3f}  ${r.entry_amount:,.2f}  "
                  f"{one_line(r.description)}")

    if labels is not None:
        print("\n--- tier comparison ---")
        # The segment table carries the rule tier's figures too ("rules only" and "both"
        # are its flagged entries), so its caveat leads and the model tier's follows it.
        print(textwrap.fill(evaluate.DETECTION_CAVEAT, 96, break_on_hyphens=False))
        print(textwrap.fill(evaluate.MODEL_TIER_CAVEAT, 96, break_on_hyphens=False))
        print(evaluate.compare_tiers(combined, labels).to_string(index=False))
        print("\n--- model lift over random selection ---")
        print(evaluate.model_lift(model_scores, labels).to_string(index=False))
        print("\n--- which archetypes the model can perceive ---")
        print(_inert(evaluate.score_by_archetype(model_scores, labels), "anomaly_type")
              .to_string(index=False))
        print("\n--- each archetype against the model's budget ---")
        print(_inert(evaluate.budget_recall_by_archetype(combined, labels), "anomaly_type")
              .to_string(index=False))
        held = evaluate.held_out_budget(combined, labels)
        if held is not None:
            print("Held-out archetypes, which no test describes: {in_budget} of {n} in the "
                  "budget ({budget:,} of {population:,} entries), against {chance:.2f} by "
                  "chance ({lift:.1f}x).".format(**held))
    if activity is not None:
        _print_activity(flags, activity)
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    """Write the Excel workpaper."""
    materiality, problem = _materiality_from(args)
    if problem:
        print(problem)
        return 2
    df, problem = _load_ledger(args.ledger)
    if df is None:
        print(problem)
        return 2
    controls, problem = _load_controls(args.ledger)
    if controls is None:
        print(problem)
        return 2
    labels = None
    if args.labels:
        labels, problem = _load_labels(args.labels, df)
        if problem:
            print(problem)
            return 2
    _say_controls(controls)
    year = None
    if materiality is not None:
        year, problem = _year_for(df, args)
        if problem:
            print(problem)
            return 2
    flags = jets.run_all(df, controls=controls)
    scored = jets.score_entries(df, flags)

    model_report = None
    if not args.no_model:
        try:
            model_scores, report = score_ledger(df)
        except ValueError as exc:  # a population the model cannot be fitted on
            print(f"error: {one_line(exc)} (--no-model writes the rule tier alone)")
            return 2
        scored = combine(scored, model_scores)
        model_report = report.describe()

    metrics = None
    if labels is not None:
        metrics = evaluate.evaluate(flags, labels, df["entry_id"].unique())

    # Only an existing store is attached, and read-only: a report must never
    # create an empty review database, or migrate one, as a side effect.
    store = None
    if args.db and Path(args.db).exists():
        try:
            store = ReviewStore.read_only(args.db, ledger_identity(df, args.ledger))
        except (RuntimeError, IdentityError) as exc:
            print(f"error: {exc}")
            return 2
    elif args.db:
        print(f"No review database at {args.db}; workpaper written without review columns")

    path = build_workpaper(
        scored, flags, args.out,
        benford=segmented_benford(df, by="account_code"),
        metrics=metrics, model_report=model_report, top_n=args.top, store=store,
        controls=controls, materiality=materiality, fiscal_year=year, ledger=df,
    )
    _say_gaps(jets.gaps(df))
    print(f"Workpaper written to {path}")
    print("  {:,} entries in population, {:,} flagged".format(
        len(scored), int((scored["risk_score"] > 0).sum())))
    return 0


def _refuse_tracked_out(out: Path, noun: str) -> str | None:
    """Why a ``noun`` (a summary, a selection memo) may not be written to ``out``, or None.

    Either, made from real books, carries descriptions, users and amounts, and CI's
    rule-1 check goes by file name: it would not notice a tracked ``.md`` or ``.json``.
    So inside a git checkout it goes under ``out/``, which git ignores, and nowhere
    else; outside one, anywhere. Links are followed first, so the answer is
    about where the bytes would land: an ``out`` that links to ``docs/`` is ``docs/``.
    ``out`` is the path that will be written, ``~`` already expanded by the caller:
    judging one spelling and writing another is how a guard gets walked around.
    What this cannot see: a shell redirect of the printed summary, and a checkout
    whose own ``.gitignore`` does not ignore ``out/``.
    """
    target = out.absolute().resolve()
    root = repository_root(target.parent)  # walks ancestors, existing or not
    if root is None or (root / "out") in target.parents:
        return None
    return (f"{out} is inside the git checkout at {root} but not under its out/ directory, "
            f"which git ignores; a {noun} is never written where it could be committed")


def _checked_out(text: str, noun: str) -> tuple[Path | None, str | None]:
    """``(the path to write to, None)``, or ``(None, the line to print)``.

    Expanded once, here, from a leading "~" only: a shell leaves `--out=~/x.md` as typed,
    and the path the guard judges has to be the path that is written to. The directory
    check comes first (said before any work is done), before the guard would call the
    out/ directory itself "not under out/".
    """
    try:
        out = _expand_home(text)
        is_dir = out.is_dir()
        refusal = None if is_dir else _refuse_tracked_out(out, noun)
    except (OSError, RuntimeError) as exc:
        # ~name with no such user, a link to itself, a parent nobody may search, a name
        # too long: the check and the guard each need a stat, and a stat can fail
        return None, f"error: cannot write the {noun} to {text}: {exc}"
    if is_dir:
        return None, f"error: cannot write the {noun} to {out}: it is a directory"
    if refusal:
        return None, f"refused: {refusal}"
    return out, None


def _write_out(out: Path, text: str, noun: str, fmt: str) -> int:
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
    except OSError as exc:  # a parent that is a file, a directory nobody may write to
        print(f"error: cannot write the {noun} to {out}: {exc}")
        return 2
    print(f"{noun[0].upper()}{noun[1:]} ({fmt}) written to {out}")
    return 0


def cmd_summary(args: argparse.Namespace) -> int:
    """One page on the ledger, for a terminal, a script, or the weekly workflow's Issue."""
    out = None
    if args.out:
        out, problem = _checked_out(args.out, "summary")
        if problem:
            print(problem)
            return 2
    materiality, problem = _materiality_from(args)
    if problem:
        print(problem)
        return 2
    context = None
    try:
        df = load_csv(args.ledger)
        year = None
        if materiality is not None:  # before either tier runs, as the labels are checked
            year, problem = _year_for(df, args)
            if problem:
                print(problem)
                return 2
        ledger_id = ledger_identity(df, args.ledger)
        # Read here, not by the context, which is handed a frame: said as test says it,
        # and not printed when used (the page names them; JSON stays one document).
        controls, problem = _load_controls(args.ledger)
        if controls is None:
            print(problem)
            return 2
        labels = None
        if args.labels:  # checked before either tier runs, as test, score and report do
            labels, problem = _load_labels(args.labels, df)
            if problem:
                print(problem)
                return 2
        context = LedgerContext(df, review_db=args.db, ledger_id=ledger_id,
                                controls=controls).load()
    except (OSError, ValueError) as exc:
        # No such file, not a ledger, a sidecar naming none, or a population the model
        # cannot be fitted on. The reason can quote a cell of the file: one line, no controls.
        print(f"error: cannot summarise the ledger {args.ledger}: {one_line(exc)}")
        return 2
    try:
        payload = collect_summary(context, labels=labels, top=args.top, ledger=args.ledger,
                                  materiality=materiality, fiscal_year=year)
    except RuntimeError as exc:
        # A review database this version cannot read. SQLite's message quotes names
        # stored in the file, and the file is somebody else's: one line, no controls.
        print(f"error: {one_line(exc)}")
        return 2
    # Nothing but the rendering is printed: `--format json` has to stay one JSON
    # document, so anything worth saying about the run is a note inside it.
    text = render_summary(payload, args.format)
    if out is None:
        print(text)
        return 0
    return _write_out(out, text, "summary", args.format)


def cmd_sample(args: argparse.Namespace) -> int:
    """Select entries to examine against the materiality given, and state how in a memo.

    Nothing is printed but the memo, so `--format json` stays one document. A flag that
    does not apply to the method is refused rather than ignored: the memo states what the
    selection was made with, and an ignored flag would be stated nowhere. Every value is
    checked before the ledger is read, and a bad one is one `error:` line: --size, --strata,
    --seed and --fiscal-year are passed on as written for that, not parsed by argparse.
    """
    out = None
    if args.out:
        out, problem = _checked_out(args.out, "selection memo")
        if problem:
            print(problem)
            return 2
    misplaced = [flag for flag, given, method in (
        ("--size", args.size, "stratified"), ("--strata", args.strata, "stratified"),
        ("--confidence", args.confidence, "mus"),
    ) if given is not None and args.method != method]
    if misplaced:
        print(f"error: {', '.join(misplaced)} does not apply to --method {args.method}")
        return 2
    if args.method == "stratified" and args.size is None:
        print("error: --method stratified needs --size, the number of entries to draw below "
              "performance materiality")
        return 2
    materiality, problem = _materiality_from(args)
    if materiality is None:  # the parser requires --materiality here; said again if it ever does not
        print(problem or "error: --materiality is required")
        return 2
    try:
        check_sample_parameters(args.method, confidence=args.confidence, size=args.size,
                                strata=args.strata, seed=args.seed, fiscal_year=args.fiscal_year)
    except SamplingError as exc:
        print(f"error: {one_line(exc)}")
        return 2
    df, problem = _load_ledger(args.ledger)
    if df is None:
        print(problem)
        return 2
    try:
        ledger_id = ledger_identity(df, args.ledger)
        if args.method == "mus":
            selection = mus_select(
                df, materiality, seed=args.seed, fiscal_year=args.fiscal_year,
                confidence=DEFAULT_CONFIDENCE if args.confidence is None else args.confidence)
        else:
            selection = stratified_select(
                df, materiality, size=args.size, seed=args.seed, fiscal_year=args.fiscal_year,
                strata=DEFAULT_STRATA if args.strata is None else args.strata)
    except (OSError, ValueError) as exc:  # the year or the population, or an identity sidecar
        print(f"error: cannot select from the ledger {args.ledger}: {one_line(exc)}")
        return 2
    text = render_memo(collect_memo(selection, ledger=args.ledger, ledger_id=ledger_id), args.format)
    if out is None:
        print(text)
        return 0
    return _write_out(out, text, "selection memo", args.format)


def cmd_narrate(args: argparse.Namespace) -> int:
    """Write Claude narratives for the riskiest entries, each stored in the review store as it
    comes back."""
    df, problem = _load_ledger(args.ledger)
    if df is None:
        print(problem)
        return 2
    controls, problem = _load_controls(args.ledger)
    if controls is None:
        print(problem)
        return 2
    _say_controls(controls)
    _say_gaps(jets.gaps(df))
    flags = jets.run_all(df, controls=controls)
    scored = jets.score_entries(df, flags)
    if not args.no_model:
        try:
            model_scores, _ = score_ledger(df)
        except ValueError as exc:  # a population the model cannot be fitted on
            print(f"error: {one_line(exc)} (--no-model ranks by the rule tier alone)")
            return 2
        scored = combine(scored, model_scores)

    try:
        ledger_id = ledger_identity(df, args.ledger)
        store = ReviewStore(args.db, ledger_id)
    except (RuntimeError, IdentityError) as exc:
        print(f"error: {exc}")
        return 2
    print(f"Review database {args.db}, rows keyed by {ledger_id}")
    # Rows from before ledgers were keyed cannot be told apart from this
    # ledger's by the file alone. Narrating over them would buy every note
    # again, so the choice is made explicit: adopt them, or start from scratch.
    ledgers = store.ledgers()
    legacy = ledgers[ledgers["ledger_id"] == LEGACY_LEDGER_ID]
    if not legacy.empty and ledger_id not in set(ledgers["ledger_id"]) and not args.ignore_legacy:
        print(f"refused: {args.db} holds {int(legacy.iloc[0].narratives)} narrated and "
              f"{int(legacy.iloc[0].decisions)} decided entries from before review rows were "
              f"keyed by ledger, and nothing yet for this ledger ({ledger_id}). If they were "
              f"written for it, run `ledgerlens adopt-legacy {args.ledger} --db {args.db}` first "
              "(no API calls); otherwise pass --ignore-legacy to start this ledger's notes from "
              "scratch.")
        return 2
    skip = set() if args.force else store.narrative_ids()

    def keep(entry_id: str, note: dict, model: str) -> None:
        # Each note is stored as it comes back, so a refused write loses that note alone
        # (and stops the batch), not every paid note still waiting for the batch to end.
        try:
            store.save_narrative(entry_id, note, model=model)
        except CALLER_FAULTS:
            raise  # a value the driver cannot bind is our fault, not the store refusing
        except sqlite3.Error as exc:
            raise NoteNotKept(f"the note came back, but the review database refused to store "
                              f"it ({type(exc).__name__}: {exc})") from exc

    narrator = Narrator(model=args.model, max_tokens=args.max_tokens, effort=args.effort)
    try:
        result = narrator.narrate(scored, flags, df, top_n=args.top, skip=skip, keep=keep)
    except NarrativeError as exc:
        print(f"error: {exc}")
        return 1

    print(result.describe())
    if skip:
        print(f"Skipped {len(skip)} entries already narrated in {args.db} (--force redoes them)")
    # Entry ids are ledger text: one_line keeps a line break in one from forging a line here.
    for entry_id, why in result.failures.items():
        print(f"  FAILED {one_line(entry_id)}: {why}")
    if result.stopped_at is not None:
        left = result.not_requested
        unasked = (f", and the {left} queued entr{'y' if left == 1 else 'ies'} after it "
                   f"{'was' if left == 1 else 'were'} not requested") if left else ""
        print(f"Stopped at {one_line(result.stopped_at)}: the review database refused its "
              f"note{unasked}. Once the database takes writes, run the command again (entries "
              "already narrated are skipped unless --force).")
    if result.narratives:
        print(f"\n{len(result.narratives)} narrative(s) saved to {args.db}")
    elif result.entries_requested == 0:
        print("Nothing to narrate: every flagged entry in range already has a narrative")
    if result.stopped_at is not None:
        return 1  # whatever was stored before it: the store needs attention
    return 0 if result.narratives or result.entries_requested == 0 else 1


def cmd_adopt_legacy(args: argparse.Namespace) -> int:
    """File rows from before review data was keyed by ledger under this ledger."""
    if not Path(args.db).exists():
        print(f"error: no review database at {args.db}")
        return 2
    df, problem = _load_ledger(args.ledger)
    if df is None:
        print(problem)
        return 2
    try:
        ledger_id = ledger_identity(df, args.ledger)
        store = ReviewStore(args.db, ledger_id)  # migrates a schema-3 file on the way
        adopted = store.adopt_legacy(entry_ids=df["entry_id"].unique())
    except (RuntimeError, IdentityError) as exc:  # before ValueError: IdentityError is one
        print(f"error: {exc}")
        return 2
    except ValueError as exc:
        print(f"refused: {exc}")
        return 2
    except CALLER_FAULTS:
        raise  # a statement of ours the driver would not run: a fault, not the file's
    except sqlite3.Error as exc:
        # The file opened and then refused the copy: read-only with rows to adopt, or
        # locked by another program. Nothing was adopted (the copy is one transaction).
        print(f"error: {one_line(str(args.db))} refused the copy, so nothing was adopted "
              f"({type(exc).__name__}: {one_line(str(exc))})")
        return 2
    if not adopted["narratives"] and not adopted["decisions"]:
        print(f"Nothing to adopt: {args.db} holds no legacy rows")
        return 0
    print(f"Adopted {adopted['narratives']} narrative(s) and {adopted['decisions']} decision(s) "
          f"into {ledger_id} in {args.db}. The legacy rows stay as they were.")
    return 0


def cmd_qbo_auth(args: argparse.Namespace) -> int:
    """Sign in to QuickBooks Online in the browser and store the tokens outside the repository."""
    try:
        config = qbo.QboConfig.from_env()
    except qbo.QboConfigError as exc:
        print(f"error: {exc}")
        return 2
    try:  # before the browser: a directory the tokens cannot go into wastes the sign-in
        directory = Path(args.token_dir) if args.token_dir else default_token_dir()
        TokenStore(directory / "qbo-preflight.json").check_writable()  # the store's own refusals
    except TokenStoreError as exc:
        print(f"error: {exc}")
        return 2
    auth = qbo.QboAuth(config, qbo.default_transport())
    state = qbo.new_state()
    try:
        server = qbo.CallbackServer(config.callback_port, config.callback_path)
    except qbo.QboAuthError as exc:
        print(f"error: {exc}")
        return 1
    url = auth.authorization_url(state)
    with server:
        print(f"Sign in to QuickBooks ({config.environment}) and choose the company to connect:")
        print(f"  {url}")
        if not args.no_browser:
            webbrowser.open(url)
        print(f"Waiting up to {args.timeout:g}s for the sign-in to return to {config.redirect_uri}")
        try:
            callback = server.wait(state, args.timeout)
        except qbo.QboAuthError as exc:
            print(f"error: {exc}")
            return 1
    if not qbo.REALM_ID.fullmatch(callback.realm_id):
        print(f"error: the sign-in returned a realm id this tool cannot use: {callback.realm_id!r}")
        return 1
    try:
        # Every check the save makes, before the single-use code is spent.
        store = TokenStore.for_realm(config.environment, callback.realm_id, args.token_dir)
        store.check_writable()
        path = store.save(auth.exchange(callback.code, callback.realm_id))
    except (qbo.QboError, TokenStoreError, OSError, ValueError) as exc:
        print(f"error: {exc}")
        return 1
    print(f"Signed in to {config.environment} company {callback.realm_id}. "
          f"Tokens saved to {path} (mode 600).")
    if config.realm_id != callback.realm_id:
        if config.realm_id:
            print(f"Note: QBO_REALM_ID in the environment is {config.realm_id}, but you signed in "
                  f"to {callback.realm_id}.")
        print(f"Add to .env: QBO_REALM_ID={callback.realm_id}")
    print("Next: ledgerlens pull-qbo --start YYYY-MM-DD --end YYYY-MM-DD")
    return 0


def _stored_realm(environment: str, token_dir: str | None) -> str | None:
    """The realm of the only token file for ``environment``, or None when there are none or several."""
    directory = Path(token_dir).expanduser() if token_dir else default_token_dir()
    found = sorted(directory.glob(f"qbo-{environment}-*.json")) if directory.is_dir() else []
    return found[0].stem[len(f"qbo-{environment}-"):] if len(found) == 1 else None


#: The synthetic ledger the committed eval and the README's numbers are built from.
SYNTHETIC_LEDGER = Path("data/ledger.csv")
FIXTURE_REALM = "sandbox-fixtures"


def _refuse_output(out: Path) -> str | None:
    """Why a pull or an import may not write ``out`` (and its sidecar), or None.

    The sidecar is ``<stem>.identity.json``, so only a ``.csv`` name keeps it one-to-one
    with its ledger (``data/ledger.txt`` would take over ``data/ledger.csv``'s). The
    synthetic ledger is refused however it is spelled (case, ``..``, from another
    directory), by file identity. And a company's books stay in the repository's ignored
    ``data/`` directory, never anywhere git would pick them up.
    """
    if out.suffix != ".csv":  # exactly: on a case-sensitive disk ledger.CSV shares a sidecar
        return (f"--out must be a .csv file: its identity file is {out.stem}.identity.json, "
                "which a ledger with another suffix would share")
    root = repository_root(out.absolute().parent)  # walks ancestors, existing or not
    synthetic = [Path.cwd() / SYNTHETIC_LEDGER] + ([root / SYNTHETIC_LEDGER] if root else [])
    if out.exists() and any(s.exists() and out.samefile(s) for s in synthetic):
        return (f"{out} is the synthetic ledger the eval and the README's numbers come from; "
                "choose another --out")
    if root is not None:
        data = root / "data"
        inside = (out.parent.exists() and data.exists() and out.parent.samefile(data)) or \
            out.resolve().parent == data.resolve()
        if not inside:
            return (f"{out} is inside the git checkout at {root} but not in its data/ directory, "
                    "where git ignores ledgers; a company's books are never written where they could "
                    "be committed")
    return None


def cmd_pull_qbo(args: argparse.Namespace) -> int:
    """Pull a period from QuickBooks Online (or replay fixtures) into a ledger CSV and sidecar."""
    if args.start > args.end:
        print(f"error: --start {args.start} is after --end {args.end}")
        return 2
    # A leading "~" expanded once, here, as pandas expands it when it writes the CSV: the guard
    # judged the literal path while the ledger went to the home directory. Then made absolute,
    # so pandas has nothing left to expand: Path("./~/x.csv") is spelled "~/x.csv", which
    # pandas would send home too. The path judged is the path written, sidecars beside it.
    out = Path(os.path.expanduser(args.out)).absolute()
    refusal = _refuse_output(out)
    if refusal:
        print(f"refused: {refusal}")
        return 2
    if args.realm_id and not qbo.REALM_ID.fullmatch(args.realm_id):
        print(f"error: --realm-id {args.realm_id!r} is not letters, digits, '_' and '-' starting "
              "with a letter or digit")
        return 2
    store = None
    tokens: Tokens | None
    transport: qbo.Transport | None
    if args.fixtures:
        realm = args.realm_id or FIXTURE_REALM
        try:  # a replay converts times the way the recorded pull did
            config = qbo.QboConfig.for_fixtures(realm, os.environ.get("QBO_TIMEZONE") or None)
        except qbo.QboConfigError as exc:
            print(f"error: {exc}")
            return 2
        tokens = Tokens.issued("TEST-ACCESS", "TEST-REFRESH", 3600, 86400, realm, "sandbox")
        try:
            transport = qbo.RecordedTransport(args.fixtures)
        except FileNotFoundError as exc:
            print(f"error: {exc}")
            return 2
    else:
        try:
            config = qbo.QboConfig.from_env()
        except qbo.QboConfigError as exc:
            print(f"error: {exc}")
            return 2
        if config.environment == "production" and args.record:
            print("refused: --record writes fixtures into the repository, and only sandbox data "
                  "may go there")
            return 2
        if config.environment == "production" and not args.allow_production:
            print("refused: QBO_ENVIRONMENT is production. This repository works on sandbox "
                  "companies; pass --allow-production to pull real books anyway (the output stays "
                  "under data/, which git ignores)")
            return 2
        realm = args.realm_id or config.realm_id or _stored_realm(config.environment, args.token_dir)
        if not realm:
            print("error: no realm id: set QBO_REALM_ID in .env, pass --realm-id, or run "
                  "`ledgerlens qbo-auth` first")
            return 2
        if not qbo.REALM_ID.fullmatch(realm):
            print(f"error: realm id {realm!r} is not letters, digits, '_' and '-' starting with a "
                  "letter or digit")
            return 2
        config = config.with_realm(realm)
        try:
            store = TokenStore.for_realm(config.environment, realm, args.token_dir)
            tokens = store.load()
            if tokens is not None:
                store.check_writable()  # a refresh rotates the token: it must be savable first
        except (TokenStoreError, ValueError) as exc:
            print(f"error: {exc}")
            return 2
        if tokens is None:
            print(f"error: no tokens for {config.environment} company {realm} at {store.path}; "
                  "run `ledgerlens qbo-auth` first")
            return 2
        transport = None
        if args.record:
            record_dir = Path(args.record)
            if record_dir.exists() and not record_dir.is_dir():
                print(f"refused: --record {record_dir} is a file, not a directory")
                return 2
            if record_dir.is_dir() and any(record_dir.glob("*.json")):
                print(f"refused: {record_dir} already holds fixtures; a recording replaces them "
                      "whole, so remove them first (git rm) and record again")
                return 2
            try:  # before any request, so a recording can never fail after one was answered
                record_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                print(f"error: cannot create {record_dir}: {exc}")
                return 2
            transport = qbo.Recorder(qbo.default_transport(), record_dir, realm)
        transport = transport or qbo.default_transport()

    client = qbo.QboClient(config, tokens, transport, token_store=store)
    code = 1  # what an exception out of the pull leaves behind
    try:
        code = _pull_and_write(client, args, out, realm, config.environment, transport)
    finally:
        if isinstance(transport, qbo.Recorder):  # every exit: nothing unchecked stays on disk
            code = _finish_recording(transport, code)
    return code


def _pull_and_write(client: qbo.QboClient, args: argparse.Namespace, out: Path, realm: str,
                    environment: str, transport: object) -> int:
    try:
        frame, stats = qbo.pull(client, args.start, args.end)
    except qbo.QboError as exc:
        print(f"error: {exc}")
        return 1
    except qbo.UnexpectedRequest as exc:
        print(f"error: the fixtures do not answer this pull: {exc}")
        return 1
    except ValueError as exc:  # no transactions in range, or a report the mapping refuses
        print(f"error: {exc}")
        return 1

    path = qbo.write_ledger_csv(frame, out)
    sidecar = qbo.write_identity(path, realm, environment, args.start, args.end)
    for line in stats.describe():
        print(line)
    entries = frame["entry_id"].nunique()
    print(f"Wrote {len(frame):,} lines / {entries:,} entries to {path}")
    print(f"Identity qbo:{realm} written to {sidecar}")
    _say_gaps(jets.gaps(frame))
    _say_small(entries)
    if isinstance(transport, qbo.RecordedTransport) and transport.unused:
        print(f"Warning: fixtures not used by this pull: {', '.join(transport.unused)}")
    _say_no_controls(path)
    print(f"Next: ledgerlens test {path}   ledgerlens report {path} --db data/review.sqlite")
    return 0


def _say_small(entries: int) -> None:
    if entries < qbo.SMALL_LEDGER:
        print(f"Warning: {entries} entries is a small population; the model tier and Benford "
              "analysis need far more to say anything.")


def _say_no_controls(path: Path) -> None:
    if not os.path.lexists(controls_path(path)):
        print(f"Controls: none at {controls_path(path)}, so JET-12 and JET-06 test this company "
              "against the synthetic company's approvers and limit; write its own there (see the "
              "README)")


def _refuse_import(out: Path, inputs: list[Path]) -> str | None:
    """Why an import may not write ``out``, or None: the output guard's reasons, and two more."""
    refusal = _refuse_output(out)
    if refusal:
        return refusal
    if out.exists() and any(path.exists() and out.samefile(path) for path in inputs):
        return f"--out {out} is a file this import reads; choose another"
    if os.path.lexists(identity_path(out)):
        # An import has no identity of its own, so its reviews would be filed under that company's.
        return (f"{identity_path(out)} says the ledger at {out} is a QuickBooks pull, and this import's "
                "reviews would be filed as that company's; choose another --out")
    return None


def cmd_import_ledger(args: argparse.Namespace) -> int:
    """Bring in a ledger as an accounting system exports it, through a mapping file."""
    out = Path(os.path.expanduser(args.out)).absolute()  # one path judged and written, as in a pull
    export, mapped = Path(os.path.expanduser(args.export)), Path(os.path.expanduser(args.map))
    refusal = _refuse_import(out, [export, mapped])
    if refusal:
        print(f"refused: {refusal}")
        return 2
    try:
        mapping = load_mapping(mapped)
        frame, stats = import_rows(read_rows(export, mapping.sheet), mapping, args.fiscal_year_end or 12)
        write_ledger(frame, out)
    except (ExportError, SchemaError, OSError) as exc:
        print(f"error: {exc}")
        return 1
    for line in stats.describe():
        print(line)
    if args.fiscal_year_end is None:
        print("Assumed: the fiscal year ends in December (change it with --fiscal-year-end)")
    else:
        print(f"The fiscal year ends in {calendar.month_name[args.fiscal_year_end]}, and is named by the year "
              "it ends in")
    print(f"Wrote {len(frame):,} lines / {stats.entries:,} entries to {out}")
    _say_gaps(jets.gaps(frame))
    _say_small(stats.entries)
    _say_no_controls(out)
    print("Nothing was sent anywhere. `ledgerlens narrate` would send the text of the entries it "
          "explains to the Claude API.")
    print(f"Next: ledgerlens test {out}   ledgerlens report {out} --db data/review.sqlite")
    return 0


def _finish_recording(recorder: qbo.Recorder, code: int) -> int:
    """Re-scrub and check every fixture written, whatever ended the pull, and say what is there."""
    recorder.finish()
    print(f"Recorded {len(recorder.written)} sanitized fixture(s) in {recorder.out_dir}; "
          "read them before committing")
    if recorder.failures:
        print("error: some exchanges could not be recorded, so the set is incomplete:")
        for failure in recorder.failures:
            print(f"  {failure}")
    if code or recorder.failures:
        print(f"The recording is not a complete pull: remove {recorder.out_dir} before "
              "recording again")
        return 1
    return code


DEFAULT_CASES = str(narrative_eval.CASES_FILE)


def _positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1, got {value}")
    return value


#: What Streamlit does unless it is told not to, and a page that shows a company's books should
#: not: answer every machine on the network, report its use, and wait at its first start for
#: an email address. Defaults: a variable already set in the environment stands.
_DASHBOARD_SETTINGS = {
    "STREAMLIT_SERVER_ADDRESS": "localhost",
    "STREAMLIT_BROWSER_GATHER_USAGE_STATS": "false",
    "STREAMLIT_SERVER_SHOW_EMAIL_PROMPT": "false",
}


#: `python -m streamlit`, but for one thing: Python puts the working folder first on the import
#: path of both, so a `calendar.py` unpacked beside an export ran in place of Python's own.
_STREAMLIT = ("import sys; sys.path[:] = [folder for folder in sys.path if folder]; "
              "from streamlit.web.cli import main; main(prog_name='streamlit')")


def _streamlit_will_do() -> bool:
    """Whether Streamlit is here and as new as the app extra asks (pip leaves an old one as it is
    when the package is installed without the extra)."""
    try:
        return tuple(int(part) for part in metadata.version("streamlit").split(".")[:2]) >= (1, 49)
    except metadata.PackageNotFoundError:
        return False


def cmd_dashboard(args: argparse.Namespace) -> int:
    """Open the review dashboard in the browser, on this computer alone."""
    ledger, labels = args.ledger, args.labels or ""
    if ledger is None:  # the pair `generate` writes; labels are never guessed for another ledger
        ledger, labels = "data/ledger.csv", labels or "data/labels.csv"
    if not Path(ledger).is_file():
        print(f"error: there is no ledger at {ledger}"
              + ("" if args.ledger else " (name one, or run `ledgerlens generate` for a synthetic one)"))
        return 2
    if args.labels and not Path(args.labels).is_file():
        print(f"error: there is no labels file at {args.labels}")
        return 2
    if not _streamlit_will_do():
        print("error: the dashboard needs the 'streamlit' package: pip install 'streamlit>=1.49'")
        return 2
    script = Path(__file__).with_name("dashboard") / "app.py"
    print(f"Opening the dashboard on {ledger}. Ctrl+C here stops it.", flush=True)
    with subprocess.Popen([sys.executable, "-c", _STREAMLIT, "run", str(script), "--", ledger, labels, args.db],
                          env={**_DASHBOARD_SETTINGS, **os.environ}) as server:
        try:
            return server.wait()
        except KeyboardInterrupt:  # the terminal sent it to the server too, which is closing
            return server.wait()


def _path_arg(text: str) -> str:
    if not text.strip():
        raise argparse.ArgumentTypeError("an empty path names no destination")
    return text


def cmd_eval_narratives(args: argparse.Namespace) -> int:
    """Run the narrative eval and write the report, or select a fresh case skeleton."""
    if args.select and not args.labels:
        print("--select needs --labels: the label file decides which entries to test")
        return 2
    df, problem = _load_ledger(args.ledger)
    if df is None:
        print(problem)
        return 2
    # Rule 1 at the point of writing, before anything is scored: the committed
    # case file, runs directory and report are for the generator's default
    # output and nothing else, however a path is spelled. Each path is expanded
    # once, here, from a leading "~" only; from here on the path judged is the
    # path written (narrative_eval judges the literal path it is given).
    ledger_sha256 = narrative_eval.ledger_digest(df)
    default_ledger = ledger_sha256 == narrative_eval.DEFAULT_LEDGER_SHA256
    controls, problem = _load_controls(args.ledger)
    if controls is None:
        print(problem)
        return 2
    if default_ledger and not controls.is_default:
        # The committed case set, runs and report were built from this ledger under the
        # synthetic company's controls, which 12 of the 17 prompts quote (JET-06's or JET-12's
        # reason), and others can add a JET-12 to any manual entry: a run under them would
        # grade notes against prompts no case was written for.
        print(f"refused: {one_line(controls.source)} sets controls other than the synthetic "
              "company's on the default synthetic ledger, whose eval cases, runs and report were "
              f"built under {one_line(DEFAULT_CONTROLS.describe())}; move the file aside to "
              "evaluate this ledger")
        return 2
    try:
        cases_path, out_path = _expand_home(args.cases), _expand_home(args.out)
        if args.select:
            narrative_eval.refuse_committed_path(cases_path, ledger_sha256, "the case file")
        else:
            runs_dir = (_expand_home(args.runs_dir) if args.runs_dir is not None
                        else narrative_eval.default_runs_dir(args.model, regrade=args.regrade))
            narrative_eval.refuse_committed_path(runs_dir, ledger_sha256, "the runs directory")
            narrative_eval.refuse_committed_path(out_path, ledger_sha256, "the report")
    except narrative_eval.CommittedPathError as exc:
        print(f"refused: {exc}")
        return 2
    except (OSError, RuntimeError) as exc:
        # no newest run to re-grade, a parent nobody may search, ~name with no such user
        print(f"error: {exc}")
        return 2

    labels = None
    if args.select:  # the label file decides which entries to test: read before anything is scored
        labels, problem = _load_labels(args.labels, df)
        if problem:
            print(problem)
            return 2

    _say_controls(controls)
    flags = jets.run_all(df, controls=controls)
    scored = jets.score_entries(df, flags)
    try:
        model_scores, _ = score_ledger(df)
    except ValueError as exc:  # a population the model cannot be fitted on
        print(f"error: {one_line(exc)}")
        return 2
    scored = combine(scored, model_scores)

    if args.select:
        if cases_path.exists() and not args.overwrite:
            print(f"{args.cases} exists; --overwrite replaces it (hand-written expectations "
                  "would be lost)")
            return 2
        cases = narrative_eval.select_cases(scored, flags, labels)
        try:
            path = narrative_eval.save_cases(cases, cases_path, generator={"ledger": args.ledger},
                                             ledger_sha256=ledger_sha256)
        except OSError as exc:  # a parent that is a file, a directory nobody may write to
            print(f"error: cannot write the case file to {cases_path}: {exc}")
            return 2
        print(f"Wrote {len(cases)} case skeleton(s) to {path}. Add must_mention and "
              "expected_confidence by hand before running.")
        return 0

    try:
        cases = narrative_eval.load_cases(cases_path)
    except FileNotFoundError:
        print(f"error: case file not found: {args.cases} (run from the repository root, or pass "
              "--cases PATH)")
        return 2
    except (OSError, ValueError) as exc:  # unreadable, not JSON, or a case the loader refuses
        print(f"error: {args.cases}: {exc}")
        return 2
    problems = narrative_eval.check_cases(cases, scored, df)
    if problems:
        print("The case set is stale for this ledger:")
        for problem in problems:
            print("  " + problem)
        if args.cases == DEFAULT_CASES and not default_ledger:
            print(f"({DEFAULT_CASES} belongs to the default synthetic ledger; select cases for "
                  "this ledger with --select --labels LABELS --cases PATH, outside evals/)")
        return 2
    if args.limit is not None:
        cases = cases[:args.limit]
    cases_sha256 = narrative_eval.cases_digest(cases_path)

    narrator = Narrator(model=args.model, max_tokens=args.max_tokens, effort=args.effort)
    try:
        rows = narrative_eval.run_eval(
            cases, narrator, scored, flags, df, runs_dir, resume=not args.no_resume,
            regrade=args.regrade, cases_sha256=cases_sha256,
            allow_cases_change=args.allow_cases_change,
        )
    except (narrative_eval.CasesChangedError, narrative_eval.CommittedPathError,
            narrative_eval.LedgerChangedError) as exc:
        print(f"refused: {exc}")
        return 2
    except (FileNotFoundError, FileExistsError, narrative_eval.RegradeError,
            narrative_eval.ResultsError) as exc:
        print(f"error: {exc}")
        return 2
    except NarrativeError as exc:
        print(f"error: {exc}")
        return 1

    summary = narrative_eval.aggregate(rows)
    out = out_path
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            narrative_eval.render_markdown(rows, summary, runs_dir=runs_dir, cases=cases,
                                           others=narrative_eval.other_runs(runs_dir, rows)),
            encoding="utf-8",
        )
    except OSError as exc:
        # The rows are safe in runs_dir; a --regrade rebuilds the report without the API.
        print(f"error: cannot write the report to {out}: {exc} (the rows are in {runs_dir})")
        return 2

    print("Graded {graded}/{cases} cases ({invalid} invalid, {errors} errors kept out of the "
          "score)".format(**summary))
    for metric, rate in summary["rates"].items():
        print(f"  {metric:22s} {rate:.0%}")
    if summary["missing"]:
        print(f"{summary['missing']} case(s) have no stored row and were not narrated: a "
              "re-grade never calls the API. Run without --regrade to narrate them.")
    print(f"Case file sha256 {cases_sha256}; ledger sha256 {ledger_sha256}"
          + ("" if default_ledger else " (not the default synthetic ledger)"))
    print(f"Report written to {out}; per-case rows in {runs_dir}")
    return 0 if summary["graded"] and not summary["errors"] and not summary["missing"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ledgerlens",
        description="Audit analytics over general ledger data.",
    )
    # By the name on PyPI, where another project's package installs a `ledgerlens` command too.
    parser.add_argument("--version", action="version", version=f"rio-ledger-lens {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    g = sub.add_parser("generate", help="build a labelled synthetic ledger")
    g.add_argument("--start", type=_parse_date, default=date(2024, 1, 1))
    g.add_argument("--end", type=_parse_date, default=date(2025, 12, 31))
    g.add_argument("--entries-per-day", type=int, default=10)
    g.add_argument("--anomaly-rate", type=float, default=0.015)
    g.add_argument("--seed", type=int, default=None,
                   help=f"default {DEFAULT_SEED}, or {HELD_OUT_SEED} with --held-out")
    g.add_argument("--held-out", action="store_true",
                   help="also inject the archetypes no test describes, into heldout-ledger.csv "
                        "and heldout-labels.csv (ledger.csv is left alone)")
    g.add_argument("--realistic", action="store_true",
                   help="add the multi-line activity real books hold (payroll, allocations, ...), "
                        "all of it labelled normal, into realistic-ledger.csv, "
                        "realistic-labels.csv and realistic-activity.csv; "
                        f"default seed {REALISTIC_SEED}")
    g.add_argument("--out-dir", default="data")
    g.set_defaults(func=cmd_generate)

    t = sub.add_parser("test", help="run journal-entry tests")
    t.add_argument("ledger", help="path to a GL csv")
    t.add_argument("--labels", help="ground-truth csv, enables precision/recall output")
    t.add_argument("--activity", help="realistic-activity.csv, adds the flags by activity type")
    t.add_argument("--only", help="comma-separated test ids, e.g. JET-01,JET-05")
    t.add_argument("--out", help="write scored entries to this csv")
    t.add_argument("--top", type=int, default=10)
    _add_materiality_arguments(t)
    t.set_defaults(func=cmd_test)

    b = sub.add_parser("benford", help="first-digit digit analysis")
    b.add_argument("ledger", help="path to a GL csv")
    b.add_argument("--by", help="segment column, e.g. account_code or created_by")
    b.add_argument("--min-n", type=int, default=300)
    b.set_defaults(func=cmd_benford)

    sc = sub.add_parser("score", help="run both tiers and compare them")
    sc.add_argument("ledger", help="path to a GL csv")
    sc.add_argument("--labels", help="ground-truth csv, enables tier comparison")
    sc.add_argument("--activity", help="realistic-activity.csv, adds the flags by activity type")
    sc.add_argument("--contamination", type=float, default=0.02,
                    help="sklearn's expected outlier share; recorded, but the 0-1 score does "
                         "not depend on it (the share flagged is --model-top-pct)")
    sc.add_argument("--model-top-pct", type=float, default=0.02,
                    help="proportion of the population the model may flag")
    sc.add_argument("--out", help="write combined scores to this csv")
    sc.add_argument("--top", type=int, default=10)
    sc.set_defaults(func=cmd_score)

    rp = sub.add_parser("report", help="write the Excel workpaper")
    rp.add_argument("ledger", help="path to a GL csv")
    rp.add_argument("--labels", help="ground-truth csv, adds measured quality to the summary")
    rp.add_argument("--out", default="out/workpaper.xlsx")
    rp.add_argument("--top", type=int, default=250, help="exceptions to include")
    rp.add_argument("--no-model", action="store_true", help="rule tier only")
    rp.add_argument("--db", help="review database; adds narrative and decision columns")
    _add_materiality_arguments(rp)
    rp.set_defaults(func=cmd_report)

    sm = sub.add_parser("summary", help="one page on a ledger, as text, markdown or JSON")
    sm.add_argument("ledger", help="path to a GL csv")
    sm.add_argument("--labels", help="ground-truth csv, adds measured quality with its caveat")
    sm.add_argument("--db", help="review database; adds review progress (counts, and each "
                                 "listed entry's latest decision; never a note or a name)")
    sm.add_argument("--top", type=_positive_int, default=10, help="exceptions to list")
    sm.add_argument("--format", choices=SUMMARY_FORMATS, default="text")
    sm.add_argument("--out", type=_path_arg,
                    help="write the summary here instead of printing it; inside a git "
                         "checkout only under out/")
    _add_materiality_arguments(sm)
    sm.set_defaults(func=cmd_summary)

    sa = sub.add_parser("sample", help="select entries to examine against a materiality you give, "
                                       "with a memo of how")
    sa.add_argument("ledger", help="path to a GL csv")
    sa.add_argument("--method", choices=METHODS, default="mus",
                    help="mus: monetary unit sampling (the default); stratified: every entry at "
                         "or above performance materiality, and a seeded draw from bands of value "
                         "below it")
    _add_materiality_arguments(sa, required=True)
    sa.add_argument("--confidence", metavar="LEVEL",
                    help=f"mus only: the confidence level the sample is sized for (default {DEFAULT_CONFIDENCE})")
    sa.add_argument("--size", metavar="N",
                    help="stratified only, and needed there: entries to draw below performance materiality")
    sa.add_argument("--strata", metavar="N",
                    help=f"stratified only: bands of value to draw from (default {DEFAULT_STRATA})")
    sa.add_argument("--seed", metavar="N",
                    help="repeat a selection; when not given one is drawn, and the memo states it")
    sa.add_argument("--format", choices=SAMPLE_FORMATS, default="text")
    sa.add_argument("--out", type=_path_arg,
                    help="write the memo here instead of printing it; inside a git checkout only "
                         "under out/")
    sa.set_defaults(func=cmd_sample)

    n = sub.add_parser("narrate", help="write Claude narratives for the riskiest entries")
    n.add_argument("ledger", help="path to a GL csv")
    n.add_argument("--top", type=int, default=25, help="entries to narrate, highest risk first")
    n.add_argument("--db", default="data/review.sqlite", help="review database to cache into")
    n.add_argument("--model", default=DEFAULT_MODEL)
    n.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    n.add_argument("--effort", choices=("low", "medium", "high"), default=DEFAULT_EFFORT)
    n.add_argument("--no-model", action="store_true", help="rank by the rule tier only")
    n.add_argument("--force", action="store_true", help="re-narrate entries already cached")
    n.add_argument("--ignore-legacy", action="store_true",
                   help="narrate this ledger from scratch even if the database holds rows from "
                        "before review rows were keyed by ledger")
    n.set_defaults(func=cmd_narrate)

    al = sub.add_parser("adopt-legacy",
                        help="file review rows from before ledgers were keyed under this ledger")
    al.add_argument("ledger", help="path to the GL csv the rows were written for")
    al.add_argument("--db", default="data/review.sqlite", help="review database holding them")
    al.set_defaults(func=cmd_adopt_legacy)

    ev = sub.add_parser("eval-narratives", help="grade the narrative layer against the case set")
    ev.add_argument("ledger", help="path to the GL csv the cases were selected from")
    ev.add_argument("--cases", type=_path_arg, default=DEFAULT_CASES)
    ev.add_argument("--out", type=_path_arg, default=str(narrative_eval.REPORT_FILE),
                    help="markdown report")
    ev.add_argument("--runs-dir", type=_path_arg,
                    help="per-case jsonl rows (default: evals/narratives/runs/<utc-date>-<model>, "
                         "or the newest such directory with --regrade)")
    ev.add_argument("--model", default=DEFAULT_MODEL)
    ev.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    ev.add_argument("--effort", choices=("low", "medium", "high"), default=DEFAULT_EFFORT)
    ev.add_argument("--limit", type=_positive_int, help="grade only the first N cases")
    mode = ev.add_mutually_exclusive_group()
    mode.add_argument("--no-resume", action="store_true",
                      help="re-run every case into a fresh --runs-dir (stored rows are never "
                           "deleted)")
    mode.add_argument("--regrade", action="store_true",
                      help="re-score stored narratives with the current grader; never calls "
                           "the API")
    ev.add_argument("--allow-cases-change", action="store_true",
                    help="with --regrade: re-score rows graded under a different case file "
                         "(the report discloses it)")
    ev.add_argument("--select", action="store_true",
                    help="write a case skeleton chosen from --labels instead of running")
    ev.add_argument("--labels", help="ground-truth csv, only used with --select")
    ev.add_argument("--overwrite", action="store_true", help="let --select replace an existing file")
    ev.set_defaults(func=cmd_eval_narratives)

    qa = sub.add_parser("qbo-auth", help="sign in to QuickBooks Online; tokens are kept outside "
                                         "the repository")
    qa.add_argument("--token-dir", help="where tokens are kept (default: $LEDGERLENS_TOKEN_DIR, "
                                        "else ~/.config/ledgerlens)")
    qa.add_argument("--timeout", type=float, default=300, help="seconds to wait for the sign-in")
    qa.add_argument("--no-browser", action="store_true", help="print the sign-in URL only")
    qa.set_defaults(func=cmd_qbo_auth)

    pq = sub.add_parser("pull-qbo", help="pull a period from QuickBooks Online into a ledger CSV")
    pq.add_argument("--start", type=_parse_date, required=True)
    pq.add_argument("--end", type=_parse_date, required=True)
    pq.add_argument("--out", type=_path_arg, default="data/qbo-ledger.csv",
                    help="ledger CSV to write; its .identity.json sidecar is written beside it")
    pq.add_argument("--realm-id", help="company to pull (default: QBO_REALM_ID, else the only "
                                       "stored token file)")
    pq.add_argument("--token-dir", help="where tokens are kept")
    source = pq.add_mutually_exclusive_group()
    source.add_argument("--record", metavar="DIR",
                        help="also write each exchange, sanitized, as a fixture in DIR (sandbox only)")
    source.add_argument("--fixtures", metavar="DIR",
                        help="replay recorded fixtures from DIR instead of calling QuickBooks")
    pq.add_argument("--allow-production", action="store_true",
                    help="permit QBO_ENVIRONMENT=production")
    pq.set_defaults(func=cmd_pull_qbo)

    im = sub.add_parser("import-ledger", help="bring in a ledger an accounting system exported (.csv or .xlsx)")
    im.add_argument("export", type=_path_arg, metavar="EXPORT", help="the export, .csv or .xlsx")
    im.add_argument("--map", type=_path_arg, required=True, metavar="FILE",
                    help="mapping file (JSON) that says which of the export's columns is which (see the README)")
    im.add_argument("--out", type=_path_arg, required=True, help="ledger CSV to write")
    im.add_argument("--fiscal-year-end", type=int, choices=range(1, 13), metavar="MONTH",
                    help="the month the fiscal year closes in, 1 to 12 (default 12)")
    im.set_defaults(func=cmd_import_ledger)

    da = sub.add_parser("dashboard", help="open the review dashboard in the browser (needs the app extra)")
    da.add_argument("ledger", nargs="?", type=_path_arg,
                    help="path to a GL csv (default: data/ledger.csv with data/labels.csv, as generate writes them)")
    da.add_argument("--labels", type=_path_arg, help="ground-truth csv, enables the detection quality tab")
    da.add_argument("--db", type=_path_arg, default="data/review.sqlite",
                    help="review database to read notes and decisions from and record them in")
    da.set_defaults(func=cmd_dashboard)

    return parser


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)
    pd.set_option("display.width", 120)
    return args.func(args)


def mcp_main() -> int:
    """The ``ledgerlens-mcp`` command, which every install has and only the mcp extra can run."""
    try:
        from .mcp_server import main as serve
    except ImportError as exc:  # no SDK, or its first version; on stderr: stdout is the protocol's
        print("error: the MCP server needs Python 3.10 or later and the 'mcp' package: "
              f"pip install 'mcp>=2,<3' ({exc})", file=sys.stderr)
        return 2
    return serve()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
