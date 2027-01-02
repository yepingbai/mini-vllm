"""G3 must be a verdict, not a truthiness test on whatever the field holds.

``record_ledger`` answers G3 with ``bool(comparison.get("passed"))``; every
non-empty value is therefore a pass, including the string ``"false"`` that a
shell-driven producer (``PASSED="$passed"``) writes into JSON.  G2 was already
hardened against exactly this shape (``acc.get("passed") is not True``), so a
row can be frozen ``accepted`` with ``G3_performance: true`` for a comparison
whose own verdict says false -- and ledger rows are immutable.

The row is written through the public CLI, so this pins the refusal, not just a
helper's return value.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "record_ledger.py"

EXACT12 = {"passed": True, "exact": 12, "total": 12, "token_agreement": 1.0}


def record(tmp_path, **overrides):
    gate = tmp_path / "gate"
    gate.mkdir()
    comparison = {
        "kind": "gate_comparison",
        "passed": True,
        "perf_index": 1.05,
        "failure_reasons": [],
        "accuracy": dict(EXACT12),
    }
    comparison.update(overrides)
    (gate / "comparison.json").write_text(json.dumps(comparison))
    return subprocess.run(
        [sys.executable, str(SCRIPT),
         "--comparison", str(gate / "comparison.json"),
         "--out-dir", str(tmp_path / "ledger"),
         "--run-id", "135001",
         "--branch", "b",
         "--decision", "accepted",
         "--proposal-id", "p-135001",
         "--tl-approval", "APPROVED:p-135001",
         # G5 wants SIGNED:<the row's own proposal_id> (033606 shape, 133005
         # binding); the id is incidental here -- these tests pin the G3
         # verdict type, not the receipt.
         "--tl-signoff", "SIGNED:p-135001"],
        capture_output=True, text=True,
    )


def test_a_stringified_gate_failure_cannot_be_recorded_accepted(tmp_path):
    proc = record(tmp_path, passed="false")
    assert proc.returncode != 0, (
        "a comparison whose own verdict is the string 'false' was accepted: "
        + (tmp_path / "ledger" / "135001.json").read_text()
    )
    assert not (tmp_path / "ledger" / "135001.json").exists()


@pytest.mark.parametrize("claim", [1, "true", [0], {"passed": False}])
def test_only_the_bool_true_is_a_performance_pass(tmp_path, claim):
    assert record(tmp_path, passed=claim).returncode != 0


def test_an_explicit_passed_true_is_still_accepted(tmp_path):
    proc = record(tmp_path, passed=True)
    assert proc.returncode == 0, proc.stderr
    row = json.loads((tmp_path / "ledger" / "135001.json").read_text())
    assert row["decision"] == "accepted" and row["gates"]["G3_performance"] is True
