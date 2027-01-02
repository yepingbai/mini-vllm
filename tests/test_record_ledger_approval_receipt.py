"""G0's receipt is ``APPROVED:<proposal_id>``, not whatever was typed there.

``G0_scope`` is derived as ``bool(args.tl_approval)`` (``record_ledger.py:551``),
so ``yes``, ``NONE``, or a whole prose sentence froze ``G0_scope: true`` into a
row that is append-only and can never be corrected.  Nothing downstream re-reads
the field: ``grep -n tl_approval scripts/*.py`` matches only the writer
(``:551``, ``:587``) and ``check_release_state.py:44`` tests key *presence*, not
shape.  ``docs/TEAM_PROTOCOL.md:29`` defines the receipt as
``APPROVED:<proposal_id>`` and ``docs/RELEASE_STANDARD.md:497`` carries that
sample, so the contract existed on paper and in no checker.

The sibling receipt ``G5_review`` was closed the same way
(``signoff_format_error``, pinned by ``tests/test_ledger_signoff_prefix.py``);
this file pins the remaining half.  It binds to the row's own
``--proposal-id``: 8 of the 11 accepted rows already carry exactly that token,
and the 3 that do not are pre-contract history, which this writer-side rule
does not re-judge.

A refused write leaves no file behind -- the ledger is append-only, so a
malformed G0 could not be edited away afterwards.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import record_ledger as rl  # noqa: E402

RUN_ID = "999101"
PROPOSAL_ID = "proposal-" + RUN_ID
GOOD_APPROVAL = "APPROVED:" + PROPOSAL_ID
GOOD_SIGNOFF = "SIGNED:" + PROPOSAL_ID

#: Passes G2 (bound, exact 12/12) and G3 (``passed is True``) so ``accepted``
#: reaches the G0 check under test rather than failing earlier.
COMPARISON = {
    "kind": "gate_comparison",
    "passed": True,
    "perf_index": 1.02,
    "config": {"min_perf_index": 1.0, "max_cv": 0.08},
    "provenance": {"argv": ["run_gate.py"], "gate_script_sha256": "0" * 64},
    "rounds": 3,
    "model": "models/tiny.gguf",
    "model_sha256": "a" * 64,
    "candidate": {"sha": "b" * 40, "ref": "bench"},
    "baseline": {},
    "metrics": {
        "decode_b8": {
            "baseline": {"primary_tok_s_cv": 0.01, "ttft_cv": 0.02},
            "candidate": {"primary_tok_s_cv": 0.02, "ttft_cv": 0.03},
        }
    },
    "accuracy": {"passed": True, "exact": 12, "total": 12, "mode": "exact"},
    "failure_reasons": [],
    "duration_s": 1.5,
}


def _tree(tmp_path):
    comparison = tmp_path / "comparison.json"
    comparison.write_text(json.dumps(COMPARISON, indent=2), encoding="utf-8")
    ledger = tmp_path / "ledger"
    gates = tmp_path / "gates"  # empty: this cycle has nothing to bind
    gates.mkdir()
    return comparison, ledger, gates


def _argv(comparison, ledger, decision, approval, proposal_id=PROPOSAL_ID):
    return [
        "record_ledger.py", "--comparison", str(comparison),
        "--out-dir", str(ledger), "--run-id", RUN_ID,
        "--branch", "bench-dev", "--proposal-id", proposal_id,
        "--agent", "agent1", "--tl-approval", approval,
        "--tl-signoff", GOOD_SIGNOFF, "--decision", decision,
        "--reason", "synthetic",
    ]


def _record(monkeypatch, comparison, ledger, gates, decision="accepted",
            approval=GOOD_APPROVAL, proposal_id=PROPOSAL_ID):
    monkeypatch.setattr(rl, "GATE_EVIDENCE_ROOT", gates)
    monkeypatch.setattr(
        sys, "argv", _argv(comparison, ledger, decision, approval, proposal_id))
    rl.main()
    return ledger / f"{RUN_ID}.json"


def test_the_bound_receipt_is_recorded_verbatim_with_g0_true(tmp_path, monkeypatch):
    """(a) the documented form still writes the row, G0 green, unchanged."""
    comparison, ledger, gates = _tree(tmp_path)
    row = json.loads(_record(monkeypatch, comparison, ledger, gates).read_text())
    assert row["decision"] == "accepted"
    assert row["tl_approval"] == GOOD_APPROVAL  # verbatim, not re-serialised
    assert row["gates"]["G0_scope"] is True


@pytest.mark.parametrize("approval", [
    "yes",                     # a word that approves nothing in particular
    "NONE",                    # the token a refuse-to-decide round would type
    "APPROVED",                # the bare prefix
    "APPROVED:",               # prefix with an empty payload binds no proposal
    "APPROVED :x",             # space before the colon is not the documented form
    "approved:x",              # case is part of the receipt, not a free variant
    "APPROVED_ONE",            # the form 033005's immutable row carries
    "APPROVED:proposal-someone-else",   # parses, names the wrong proposal
    "APPROVED:" + RUN_ID,      # the run id is not the proposal id
    "the TL read it and liked it",      # prose
])
def test_an_unbound_receipt_is_refused_before_any_write(
        tmp_path, monkeypatch, approval):
    """(b)(c) bare/empty/mismatched all exit non-zero and leave no row."""
    comparison, ledger, gates = _tree(tmp_path)
    with pytest.raises(SystemExit) as excinfo:
        _record(monkeypatch, comparison, ledger, gates, approval=approval)
    message = str(excinfo.value)
    assert "APPROVED:<proposal_id>" in message  # names the expected form
    assert repr(approval) in message            # echoes the offending value
    assert not (ledger / f"{RUN_ID}.json").exists()  # append-only: no stub row
    assert not ledger.exists() or list(ledger.iterdir()) == []


def test_a_missing_receipt_still_names_the_expected_form(tmp_path, monkeypatch):
    comparison, ledger, gates = _tree(tmp_path)
    with pytest.raises(SystemExit) as excinfo:
        _record(monkeypatch, comparison, ledger, gates, approval="")
    assert "APPROVED:<proposal_id>" in str(excinfo.value)
    assert not (ledger / f"{RUN_ID}.json").exists()


def test_an_empty_proposal_id_fails_closed(tmp_path, monkeypatch):
    """Without a proposal id there is nothing to bind the receipt to.

    Degrading the expected token to ``APPROVED:`` would be exactly the unbound
    receipt this check exists to refuse, so a blank id must exit rather than
    accept the prefix alone.
    """
    comparison, ledger, gates = _tree(tmp_path)
    with pytest.raises(SystemExit) as excinfo:
        _record(monkeypatch, comparison, ledger, gates,
                approval="APPROVED:", proposal_id="  ")
    assert "APPROVED:<proposal_id>" in str(excinfo.value)
    assert not (ledger / f"{RUN_ID}.json").exists()


def test_surrounding_whitespace_is_stripped_before_matching(tmp_path, monkeypatch):
    """The rule is on ``.strip()``, and the row stores the stripped receipt."""
    comparison, ledger, gates = _tree(tmp_path)
    row = json.loads(
        _record(monkeypatch, comparison, ledger, gates,
                approval="  " + GOOD_APPROVAL + "\n").read_text())
    assert row["gates"]["G0_scope"] is True
    assert row["tl_approval"] == GOOD_APPROVAL


def test_a_rejected_row_keeps_todays_behaviour_for_a_bare_receipt(
        tmp_path, monkeypatch):
    """The rule is on the accepted path only: rejected rows are not re-judged.

    ``G0_scope`` is ``False`` for them anyway (the field is only set for an
    accepted row), and refusing to *record* a rejection would destroy exactly
    the evidence a failed round exists to leave behind.
    """
    comparison, ledger, gates = _tree(tmp_path)
    row = json.loads(
        _record(monkeypatch, comparison, ledger, gates,
                decision="rejected", approval="yes").read_text())
    assert row["decision"] == "rejected"
    assert row["tl_approval"] == "yes"
    assert row["gates"]["G0_scope"] is True  # bool(non-empty), as before
