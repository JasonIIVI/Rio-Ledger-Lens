"""Shared fixtures.

The full two-year ledger is generated once per session because it is the
expensive part; individual tests slice it rather than regenerating.
"""

import json
from datetime import date
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from ledgerlens.generate import generate_ledger
from ledgerlens.ingest import prepare

#: Seeds the held-out and realistic recipes may be developed and tested on: any but HELD_OUT_SEED
#: and REALISTIC_SEED. The first is the default ledger's.
DEV_SEEDS = (20260922, 101, 202, 303)


def pytest_configure(config):
    """The realistic ledger is generated once, after the code is frozen, and never by a test.

    Every generation builds an ``_EntryBuilder`` from its seed, and the realistic rows come from
    ``_RealisticStreams`` built from the same seed, so the guard sits on both. It is set before
    collection, so a test module that generates at import is caught too; a test that generates
    in a subprocess is not (none does). It is removed in the measurement's commit, as the
    held-out ledger's guard was.
    """
    from ledgerlens import generate, realistic

    for cls in (generate._EntryBuilder, realistic._RealisticStreams):
        def guarded(self, seed, _real=cls.__init__):
            if seed == realistic.REALISTIC_SEED:
                pytest.fail("generated with REALISTIC_SEED before the realistic measurement")
            _real(self, seed)

        cls.__init__ = guarded


@pytest.fixture(scope="session")
def held_out_raw():
    """The held-out ledger as measured once, from the commit tagged held-out-freeze.

    Until that measurement a guard here failed any test that generated with HELD_OUT_SEED;
    since it, the ledger is pinned (``HELD_OUT_LEDGER_SHA256``) and what was printed is
    reproduced by tests/test_limitations.py.
    """
    from ledgerlens.generate import HELD_OUT_SEED

    return generate_ledger(seed=HELD_OUT_SEED, held_out=True)


@pytest.fixture(scope="session")
def two_line_ledgers(ledger, held_out_raw):
    """Every ledger a reading of multi-line entries must leave exactly as it was, prepared: the
    default ledger, the measured held-out ledger, the held-out ledger of DEV_SEEDS[0] and the
    ordinary ledgers of the other development seeds. Each entry in them is two lines."""
    ledgers = {
        "default": ledger,
        "held-out": prepare(held_out_raw[0]),
        f"held-out {DEV_SEEDS[0]}": prepare(generate_ledger(seed=DEV_SEEDS[0], held_out=True)[0]),
    }
    for seed in DEV_SEEDS[1:]:
        ledgers[f"seed {seed}"] = prepare(generate_ledger(seed=seed)[0])
    return ledgers


@pytest.fixture(scope="session")
def raw_ledger():
    return generate_ledger(start=date(2024, 1, 1), end=date(2025, 12, 31), entries_per_day=10)


@pytest.fixture(scope="session")
def ledger(raw_ledger):
    lines, _ = raw_ledger
    return prepare(lines)


@pytest.fixture(scope="session")
def labels(raw_ledger):
    _, lbl = raw_ledger
    return lbl


@pytest.fixture(scope="session")
def small_ledger():
    lines, lbl = generate_ledger(
        start=date(2024, 1, 1), end=date(2024, 3, 31), entries_per_day=6
    )
    return prepare(lines), lbl


# --- the readings of 59b12e8 ------------------------------------------------------
# Copies of JET-08 and the four pair and size columns as they were before entries of more than
# two lines were read by their pairs, so the tests keep proving that every entry the new reading
# leaves alone reads exactly as it did. Here rather than in a test module, so no test module
# imports another.

def _set_reading_of_rare_pairs(df, max_occurrences=3):
    """JET-08 as it was at 59b12e8: an entry's whole set of debit accounts against its whole set
    of credit accounts, as one string."""
    debits = (df[df["debit"] > 0].groupby("entry_id")["account_code"]
              .agg(lambda s: "|".join(sorted(set(s)))).rename("debit_accounts"))
    credits = (df[df["credit"] > 0].groupby("entry_id")["account_code"]
               .agg(lambda s: "|".join(sorted(set(s)))).rename("credit_accounts"))
    pairs = pd.concat([debits, credits], axis=1).reset_index()
    pairs["pair"] = pairs["debit_accounts"].fillna("") + ">" + pairs["credit_accounts"].fillna("")
    counts = pairs["pair"].value_counts()
    rare = counts[counts <= max_occurrences].index
    hit = pairs[pairs["pair"].isin(rare)]
    rows = [{
        "entry_id": r.entry_id, "test_id": "JET-08", "test_name": "Rare account combination",
        "severity": "Medium",
        "reason": f"Debit {r.debit_accounts} / credit {r.credit_accounts} occurs only {int(counts[r.pair])} time(s) in the population. "
                  "Understand the business purpose.",
    } for r in hit.itertuples()]
    return pd.DataFrame(rows, columns=["entry_id", "test_id", "test_name", "severity", "reason"])


PAIR_AND_SIZE = ["account_pair_freq", "debit_account_freq", "credit_account_freq", "amount_z_in_account"]


def _set_reading_of_pair_and_size(df):
    """The four columns as build_features computed them at 59b12e8: each side's accounts as one
    string, frequency-encoded, and the entry's total against its largest line's account."""
    def freq_encode(series):
        counts = series.value_counts(normalize=True)
        return series.map(counts).astype(float).fillna(0.0)

    entries = df.groupby("entry_id", as_index=False).agg(
        total_debit=("debit", "sum"), total_credit=("credit", "sum"))
    entries["entry_amount"] = entries[["total_debit", "total_credit"]].max(axis=1)
    debits = (df[df["debit"] > 0].groupby("entry_id")["account_code"]
              .agg(lambda s: "|".join(sorted(set(s)))).rename("debit_accounts"))
    credits = (df[df["credit"] > 0].groupby("entry_id")["account_code"]
               .agg(lambda s: "|".join(sorted(set(s)))).rename("credit_accounts"))
    structure = pd.concat([debits, credits], axis=1).reset_index()
    structure["account_pair"] = (
        structure["debit_accounts"].fillna("") + ">" + structure["credit_accounts"].fillna(""))
    work = entries.merge(structure, on="entry_id", how="left")
    line_amounts = df[df["abs_amount"] > 0].copy()
    line_amounts["log_amount"] = np.log10(line_amounts["abs_amount"])
    stats = line_amounts.groupby("account_code")["log_amount"].agg(["median", "count"])
    mad = (line_amounts.assign(dev=(line_amounts["log_amount"]
                                    - line_amounts["account_code"].map(stats["median"])).abs())
           .groupby("account_code")["dev"].median())
    per_entry_account = (df.sort_values(["abs_amount", "line_no"], ascending=[False, True])
                         .groupby("entry_id").first())
    entry_account = per_entry_account["account_code"]
    entry_log_amount = np.log10(entries.set_index("entry_id")["entry_amount"].clip(lower=0.01))
    med = entry_account.map(stats["median"])
    dev = entry_account.map(mad).replace(0, np.nan)
    amount_z = (0.6745 * (entry_log_amount - med) / dev).fillna(0.0)

    out = pd.DataFrame(index=work["entry_id"])
    out.index.name = "entry_id"
    out["account_pair_freq"] = freq_encode(work["account_pair"]).values
    out["debit_account_freq"] = freq_encode(work["debit_accounts"].fillna("")).values
    out["credit_account_freq"] = freq_encode(work["credit_accounts"].fillna("")).values
    out["amount_z_in_account"] = amount_z.reindex(out.index).fillna(0.0).values
    return out[PAIR_AND_SIZE].astype(float)


@pytest.fixture(scope="session")
def set_reading():
    """The 59b12e8 readings: ``rare_pairs(df, max_occurrences=3)`` (JET-08's flags),
    ``pair_and_size(df)`` (the four columns) and ``columns`` (their names)."""
    return SimpleNamespace(rare_pairs=_set_reading_of_rare_pairs,
                           pair_and_size=_set_reading_of_pair_and_size, columns=PAIR_AND_SIZE)


# --- a stand-in for the Claude API --------------------------------------------
# Shaped like the real thing, including the thinking block current models put
# before their text, so the narrative code is exercised on the response shape
# it will actually see.

GOOD_NARRATIVE = {
    "summary": "Manual credit of $75,000.00 to Sales Revenue two days before period close.",
    "why_flagged": "JET-05 fired because the credit lands within three days of period end. "
                   "JET-01 adds that the amount is an exact round thousand.",
    "evidence_to_request": [
        "The signed sales contract supporting the $75,000.00 credit",
        "Shipping documents to test cut-off against the posting date",
    ],
    "suggested_control": "Period-end manual journal approval",
    "confidence": "High",
}


def llm_usage(**overrides):
    base = {"input_tokens": 300, "output_tokens": 120,
            "cache_read_input_tokens": 1500, "cache_creation_input_tokens": 0}
    base.update(overrides)
    return SimpleNamespace(**base)


def llm_response(payload=GOOD_NARRATIVE, stop_reason="end_turn", thinking=True,
                 usage=None, text_block=True, model="claude-opus-5"):
    content = [SimpleNamespace(type="thinking", thinking="")] if thinking else []
    if text_block:
        text = json.dumps(payload) if isinstance(payload, dict) else payload
        content.append(SimpleNamespace(type="text", text=text))
    return SimpleNamespace(content=content, stop_reason=stop_reason, stop_details=None,
                           usage=usage or llm_usage(), model=model)


class FakeClient:
    """Records every request; replays responses in order, raising any exception given."""

    def __init__(self, responses=None):
        self.calls = []
        self._responses = list(responses or [])
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self._responses:
            item = self._responses.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        return llm_response()


@pytest.fixture
def llm():
    """Factory bundle: ``llm.client([...])``, ``llm.response(...)``, ``llm.usage(...)``."""
    return SimpleNamespace(client=FakeClient, response=llm_response, usage=llm_usage,
                           good=dict(GOOD_NARRATIVE))
