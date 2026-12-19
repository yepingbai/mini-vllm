"""G5's receipt is ``SIGNED:<proposal_id>``, not the bare token ``SIGNED``.

``RELEASE_STANDARD.md:351`` defines the TL receipt as ``SIGNED:<proposal_id>``
("缺签名不 merge") and the recorded sample in the same document carries
``"tl_signoff": "SIGNED:attn-kv-20261130-113000"``.  The writer only tested
truthiness (``if accepted and not args.tl_signoff``), so the bare token
``SIGNED`` -- which names no proposal and cannot be tied to the row's
``--proposal-id`` -- recorded a G5 pass and was frozen into an append-only
ledger.  ``SIGNED:`` with an empty payload, ``SIGNED :x`` and lowercase
``signed:x`` were accepted the same way.

These tests pin the writer-side rule and nothing else: ``rejected`` rows are
untouched (no format requirement, G5 stays ``False``), and a refused write
leaves no file behind -- the ledger is append-only, so a malformed G5 cannot be
edited away afterwards.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import record_ledger as rl  # noqa: E402

RUN_ID = "999001"
PROPOSAL_ID = "proposal-" + RUN_ID
GOOD_SIGNOFF = "SIGNED:" + PROPOSAL_ID

#: Passes G2 (bound, exact 12/12) and G3 (``passed is True``) so ``accepted``
#: reaches the G5 check under test rather than failing earlier.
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


def _argv(comparison, ledger, decision, signoff):
    return [
        "record_ledger.py", "--comparison", str(comparison),
        "--out-dir", str(ledger), "--run-id", RUN_ID,
        "--branch", "bench-dev", "--proposal-id", PROPOSAL_ID,
        "--agent", "agent1", "--tl-approval", "APPROVED:" + PROPOSAL_ID,
        "--tl-signoff", signoff, "--decision", decision, "--reason", "synthetic",
    ]


def _record(monkeypatch, comparison, ledger, gates, decision="accepted",
            signoff=GOOD_SIGNOFF):
    monkeypatch.setattr(rl, "GATE_EVIDENCE_ROOT", gates)
    monkeypatch.setattr(sys, "argv", _argv(comparison, ledger, decision, signoff))
    rl.main()
    return ledger / f"{RUN_ID}.json"


def test_a_bound_signoff_is_recorded_verbatim_with_g5_true(tmp_path, monkeypatch):
    """(a) the valid form still writes the row, G5 green, string unchanged."""
    comparison, ledger, gates = _tree(tmp_path)
    row = json.loads(_record(monkeypatch, comparison, ledger, gates).read_text())
    assert row["decision"] == "accepted"
    assert row["tl_signoff"] == GOOD_SIGNOFF  # verbatim, not re-serialised
    assert row["gates"]["G5_review"] is True


@pytest.mark.parametrize("signoff", [
    "SIGNED",          # the bare token that used to pass: the red of 033606
    "SIGNED:",         # prefix with an empty payload binds no proposal
    "SIGNED :x",       # space before the colon is not the documented form
    "signed:x",        # case is part of the receipt, not a free variant
    "SIGNEDx",         # no colon at all
    "APPROVED:x",      # the other TL token, wrong gate
])
def test_an_unbound_signoff_is_refused_before_any_write(
        tmp_path, monkeypatch, signoff):
    """(b)(c)(d) bare/empty/malformed all exit non-zero and leave no row."""
    comparison, ledger, gates = _tree(tmp_path)
    with pytest.raises(SystemExit) as excinfo:
        _record(monkeypatch, comparison, ledger, gates, signoff=signoff)
    message = str(excinfo.value)
    assert "SIGNED:<proposal_id>" in message  # names the expected form
    assert repr(signoff) in message           # echoes the offending value
    assert not (ledger / f"{RUN_ID}.json").exists()  # append-only: no stub row
    assert not ledger.exists() or list(ledger.iterdir()) == []


def test_a_missing_signoff_still_names_the_expected_form(tmp_path, monkeypatch):
    comparison, ledger, gates = _tree(tmp_path)
    with pytest.raises(SystemExit) as excinfo:
        _record(monkeypatch, comparison, ledger, gates, signoff="")
    assert "SIGNED:<proposal_id>" in str(excinfo.value)
    assert not (ledger / f"{RUN_ID}.json").exists()


def test_surrounding_whitespace_is_stripped_before_matching(tmp_path, monkeypatch):
    """The rule is on ``.strip()``, and the row stores the stripped receipt.

    Storing the raw flag would let ``"SIGNED:x\n"`` into an append-only row,
    where a reader doing ``startswith("SIGNED:")`` would reject a receipt the
    writer just accepted -- the check must not create that class of row.
    """
    comparison, ledger, gates = _tree(tmp_path)
    row = json.loads(
        _record(monkeypatch, comparison, ledger, gates,
                signoff="  " + GOOD_SIGNOFF + "\n").read_text())
    assert row["gates"]["G5_review"] is True
    assert row["tl_signoff"] == GOOD_SIGNOFF


def test_a_rejected_row_keeps_todays_behaviour_for_a_bare_signoff(
        tmp_path, monkeypatch):
    """(e) only ``accepted`` gained a format rule; G5 stays False here."""
    comparison, ledger, gates = _tree(tmp_path)
    row = json.loads(
        _record(monkeypatch, comparison, ledger, gates,
                decision="rejected", signoff="SIGNED").read_text())
    assert row["decision"] == "rejected"
    assert row["tl_signoff"] == "SIGNED"
    assert row["gates"]["G5_review"] is False


def test_the_helper_is_the_single_source_of_the_rule():
    """The CLI path and the helper agree, so no caller can bypass the rule."""
    assert rl.signoff_format_error(GOOD_SIGNOFF, PROPOSAL_ID) is None
    assert rl.signoff_format_error("SIGNED", PROPOSAL_ID) is not None
    assert rl.signoff_format_error("SIGNED:", PROPOSAL_ID) is not None
    assert rl.signoff_format_error("SIGNED :x", PROPOSAL_ID) is not None
    assert rl.signoff_format_error("signed:x", PROPOSAL_ID) is not None
    # The binding half: shaped right, but naming another proposal or none.
    assert rl.signoff_format_error("SIGNED:proposal-someone-else", PROPOSAL_ID) is not None
    assert rl.signoff_format_error(GOOD_SIGNOFF, "") is not None
    assert rl.signoff_format_error("SIGNED:x", "   ") is not None
    # A receipt is the token, so whitespace around it is not the difference.
    assert rl.signoff_format_error("  " + GOOD_SIGNOFF + "\n", PROPOSAL_ID) is None


def test_a_receipt_for_another_proposal_is_refused(tmp_path, monkeypatch):
    """(f) the receipt must name *this* row's proposal, not merely be shaped right.

    ``SIGNOFF_FORM`` is ``SIGNED:<proposal_id>`` (``RELEASE_STANDARD.md:351``),
    so a payload that parses but names a different proposal binds nothing: the
    row would record ``G5_review: true`` on someone else's signature, and no
    reader in the chain compares the two (``grep -c tl_signoff`` is 0 in
    ``check_evidence.py``, ``prelease_publish.py``, ``check_release_state.py``
    and ``make_dashboard.py``).  The 033606 rule below this one only closed the
    shape half -- ``SIGNED:`` with an empty payload is refused, ``SIGNED:x`` is
    not.
    """
    comparison, ledger, gates = _tree(tmp_path)
    with pytest.raises(SystemExit) as excinfo:
        _record(monkeypatch, comparison, ledger, gates,
                signoff="SIGNED:proposal-someone-else")
    message = str(excinfo.value)
    assert PROPOSAL_ID in message            # names the proposal it must cite
    assert repr("SIGNED:proposal-someone-else") in message
    assert not (ledger / f"{RUN_ID}.json").exists()


def test_an_empty_proposal_id_cannot_be_satisfied(tmp_path, monkeypatch):
    """(g) a bound receipt is impossible when the row names no proposal.

    Degrading the expected token to ``SIGNED:`` when ``--proposal-id`` is blank
    would accept exactly the unbound receipt 033606 exists to refuse -- and any
    ``SIGNED:<anything>`` with it, since nothing else in the chain compares the
    two fields -- so the empty id has to fail closed on its own.
    """
    comparison, ledger, gates = _tree(tmp_path)
    monkeypatch.setattr(rl, "GATE_EVIDENCE_ROOT", gates)
    argv = _argv(comparison, ledger, "accepted", "SIGNED:x")
    argv[argv.index("--proposal-id") + 1] = ""
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as excinfo:
        rl.main()
    assert "--proposal-id" in str(excinfo.value)
    assert not (ledger / f"{RUN_ID}.json").exists()
