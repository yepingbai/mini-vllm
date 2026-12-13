"""The recorded ``branch`` must be the branch the comparison says it timed.

``run_gate.py`` samples the branch that was actually measured
(``scripts/run_gate.py:579`` ``git rev-parse --abbrev-ref HEAD``), writes it into
``comparison["candidate"]["branch"]`` (:608), and ``record_ledger.py`` copies
that whole block into the row (:603) while stamping ``--branch`` -- a free-form
argv string (:508, :584) -- beside it.  Nothing compared the two, so a row could
state one branch at the top level and another inside the candidate block it
carries.  No reader arm covers it: A162 compares the copied block against
itself, A55/A313 only ask whether the ref exists, A311 only reads the cycle
stamp out of the name, A137 compares a different artifact, and
``check_release_state.py:3`` states that the branch is "reported, never
asserted".

That matters because ``accepted`` rows are frozen into ``versions/vNNN``: the
branch is part of what a later reader is told the numbers were measured on.

These tests pin the writer-side refusal and nothing else.  A comparison that
states no string ``candidate.branch`` -- the ``no_gate`` shape, where
``candidate`` is ``null`` -- makes no claim and is not guessed at; a matching
branch records exactly the artifact's string.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import record_ledger as rl  # noqa: E402

RUN_ID = "999245"
PROPOSAL_ID = "proposal-" + RUN_ID
GOOD_SIGNOFF = "SIGNED:" + PROPOSAL_ID
TIMED_BRANCH = "bench-dev-improved-" + RUN_ID + "-agent1"

#: Passes G2 (bound, exact 12/12) and G3 (``passed is True``) so ``accepted``
#: reaches the writer checks; ``candidate`` carries the branch the gate timed,
#: which is what ``run_gate.py`` writes.
COMPARISON = {
    "kind": "gate_comparison",
    "passed": True,
    "perf_index": 1.02,
    "config": {"min_perf_index": 1.0, "max_cv": 0.08},
    "provenance": {"argv": ["run_gate.py"], "gate_script_sha256": "0" * 64},
    "rounds": 3,
    "model": "models/tiny.gguf",
    "model_sha256": "a" * 64,
    "candidate": {"sha": "b" * 40, "ref": TIMED_BRANCH, "branch": TIMED_BRANCH},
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


def _tree(tmp_path, comparison=None):
    payload = COMPARISON if comparison is None else comparison
    comparison_path = tmp_path / "comparison.json"
    comparison_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    ledger = tmp_path / "ledger"
    gates = tmp_path / "gates"  # empty: this cycle has nothing to bind
    gates.mkdir()
    return comparison_path, ledger, gates


def _record(monkeypatch, comparison_path, ledger, gates, branch,
            decision="accepted", signoff=GOOD_SIGNOFF):
    argv = [
        "record_ledger.py", "--comparison", str(comparison_path),
        "--out-dir", str(ledger), "--run-id", RUN_ID,
        "--branch", branch, "--proposal-id", PROPOSAL_ID,
        "--agent", "agent1", "--tl-approval", "APPROVED:" + PROPOSAL_ID,
        "--tl-signoff", signoff, "--decision", decision, "--reason", "synthetic",
    ]
    monkeypatch.setattr(rl, "GATE_EVIDENCE_ROOT", gates)
    monkeypatch.setattr(sys, "argv", argv)
    rl.main()


def test_a_branch_that_contradicts_the_artifact_is_refused_before_any_write(
        tmp_path, monkeypatch):
    """The live shape: an accepted row stamped ``main`` over a branch measurement."""
    comparison_path, ledger, gates = _tree(tmp_path)
    with pytest.raises(SystemExit) as excinfo:
        _record(monkeypatch, comparison_path, ledger, gates, branch="main")
    message = str(excinfo.value)
    assert repr("main") in message            # echoes the claimed branch
    assert repr(TIMED_BRANCH) in message      # names the timed branch
    # append-only: a refused write must leave nothing behind, not a stub row
    assert not (ledger / f"{RUN_ID}.json").exists()
    assert not ledger.exists() or list(ledger.iterdir()) == []


def test_an_empty_claimed_branch_is_refused_when_the_artifact_names_one(
        tmp_path, monkeypatch):
    comparison_path, ledger, gates = _tree(tmp_path)
    with pytest.raises(SystemExit) as excinfo:
        _record(monkeypatch, comparison_path, ledger, gates, branch="")
    assert repr(TIMED_BRANCH) in str(excinfo.value)
    assert not (ledger / f"{RUN_ID}.json").exists()


def test_surrounding_whitespace_cannot_smuggle_a_different_branch(
        tmp_path, monkeypatch):
    """``"  main  "`` is not the timed branch; padding must not launder it."""
    comparison_path, ledger, gates = _tree(tmp_path)
    with pytest.raises(SystemExit):
        _record(monkeypatch, comparison_path, ledger, gates, branch="  main\n")
    assert not (ledger / f"{RUN_ID}.json").exists()


def test_a_matching_branch_records_the_artifacts_string(tmp_path, monkeypatch):
    """Honest rows are written, and the row states exactly what the gate timed."""
    comparison_path, ledger, gates = _tree(tmp_path)
    _record(monkeypatch, comparison_path, ledger, gates,
            branch="  " + TIMED_BRANCH + "\n")
    row = json.loads((ledger / f"{RUN_ID}.json").read_text())
    assert row["branch"] == TIMED_BRANCH
    assert row["candidate"]["branch"] == TIMED_BRANCH
    assert row["gates"]["G5_review"] is True


@pytest.mark.parametrize("candidate", [
    None,                                        # the no_gate shape
    {},                                          # candidate without a branch
    {"branch": None},
    {"branch": 7},                               # not a string: no claim
    {"branch": "   "},                           # blank: no claim
])
def test_an_artifact_that_names_no_branch_makes_no_claim(
        tmp_path, monkeypatch, candidate):
    """A no_gate comparison must not be guessed at, and must still record."""
    payload = dict(COMPARISON)
    payload["candidate"] = candidate
    comparison_path, ledger, gates = _tree(tmp_path, payload)
    _record(monkeypatch, comparison_path, ledger, gates,
            branch="bench-dev-improved-" + RUN_ID + "-agent1")
    row = json.loads((ledger / f"{RUN_ID}.json").read_text())
    assert row["branch"] == "bench-dev-improved-" + RUN_ID + "-agent1"


def test_the_rule_is_unconditional_not_merely_accepted(tmp_path, monkeypatch):
    """A rejected row states history too, and must not state a false branch."""
    comparison_path, ledger, gates = _tree(tmp_path)
    with pytest.raises(SystemExit):
        _record(monkeypatch, comparison_path, ledger, gates, branch="main",
                decision="rejected", signoff="REJECTED")
    assert not (ledger / f"{RUN_ID}.json").exists()


def test_the_predicate_itself_skips_an_artifact_without_a_string_branch():
    """Unit-level pin on the helper, so the CLI refusal is not the only witness."""
    assert rl.branch_identity_mismatch({"candidate": None}, "main") is None
    assert rl.branch_identity_mismatch({}, "main") is None
    assert rl.branch_identity_mismatch({"candidate": {"branch": TIMED_BRANCH}},
                                       TIMED_BRANCH) is None
    assert rl.branch_identity_mismatch({"candidate": {"branch": TIMED_BRANCH}},
                                       "main") is not None
