"""G1 (unit tests) must be a tri-state gate, not a ``bool()`` of a decoration.

``record_ledger.py`` parsed the ``pytest.json`` that ``ci_local.sh`` writes with
``bool(payload.get("passed"))``, which collapsed two different worlds into one
red square:

* ``--skip-tests`` writes ``{"passed": null, "skipped": true}``, and
  ``bool(None)`` recorded ``G1_tests: false`` — a *measured failure* for a suite
  that never ran, so G1 could not be used to judge anything; and
* nothing refused ``--decision accepted`` on a red G1, so a comparison whose
  sibling ``pytest.json`` said ``{"passed": false}`` was recorded as an
  accepted cycle with exit 0, and ``version_snapshot.py --backfill`` froze it
  as an immutable ``vNNN`` (whose manifest carries no ``gates`` field at all,
  so the red square survives only inside the copied ``ledger.jsonl``).

These tests pin the tri-state contract:

* ``None``  - not assessed: no ``pytest.json``, a skipped suite, or an
              unreadable shape;
* ``True``  - only an explicit ``"passed": true``;
* ``False`` - only an explicit ``"passed": false``, and then ``accepted`` is
              refused.

The seven historical accepted rows that carry ``G1_tests: null`` (011820,
031005, 040006, 042006, 044012, 081008, 20261130-004831) stay legal: ``null``
means "not assessed", never "failed".

No model, no server, no git: synthetic comparison + pytest.json in ``tmp_path``.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import record_ledger

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "benchmarks" / "ledger"

#: The exact skip shape ``ci_local.sh`` writes for ``--skip-tests``.
SKIPPED = {"passed": None, "skipped": True}
FAILED = {"passed": False}
PASSED = {"passed": True}

#: Accepted rows written before G1 existed; they must not retro-fail.
HISTORICAL_G1_NULL = (
    "011820",
    "031005",
    "040006",
    "042006",
    "044012",
    "081008",
    "20261130-004831",
)


def _comparison() -> dict:
    """A clean, passing gate comparison: only G1 is under test."""
    metrics = {
        case: {
            "baseline": {"primary_tok_s": 100.0, "primary_tok_s_cv": 0.01, "ttft_cv": 0.02},
            "candidate": {"primary_tok_s": 110.0, "primary_tok_s_cv": 0.01, "ttft_cv": 0.02},
        }
        for case in ("decode_b8", "decode_b1", "prefill_512")
    }
    return {
        "schema_version": 1,
        "kind": "gate_comparison",
        "passed": True,
        "perf_index": 1.10,
        "rounds": 4,
        "accuracy": {"passed": True, "exact": 10, "total": 10, "token_agreement": 1.0},
        "candidate": {"sha": "candidate"},
        "baseline": {"sha": "baseline"},
        "metrics": metrics,
        "failure_reasons": [],
        "duration_s": 1.0,
        "config": {"rounds": 4, "min_perf_index": 1.03, "max_cv": 0.08},
        "provenance": {"host": "synthetic"},
        "model": "Qwen3-0.6B",
        "model_sha256": "0" * 64,
    }


def _record(tmp_path: Path, pytest_json: dict | None, decision: str = "accepted"):
    """Run the real CLI over a synthetic gate directory; return (proc, entry|None)."""
    gate_dir = tmp_path / "gates" / "900001"
    gate_dir.mkdir(parents=True)
    (gate_dir / "comparison.json").write_text(json.dumps(_comparison()))
    if pytest_json is not None:
        (gate_dir / "pytest.json").write_text(json.dumps(pytest_json))
    ledger_dir = tmp_path / "ledger"
    argv = [
        sys.executable,
        str(ROOT / "scripts" / "record_ledger.py"),
        "--comparison",
        str(gate_dir / "comparison.json"),
        "--out-dir",
        str(ledger_dir),
        "--run-id",
        "900001",
        "--branch",
        "bench-dev-improved-900001-agent1",
        "--proposal-id",
        "P-900001",
        "--agent",
        "synthetic",
        "--tl-approval",
        "APPROVED:P-900001",
        "--tl-signoff",
        "SIGNED:P-900001",
        "--decision",
        decision,
        "--reason",
        "synthetic",
    ]
    proc = subprocess.run(argv, capture_output=True, text=True)
    out = ledger_dir / "900001.json"
    entry = json.loads(out.read_text()) if out.exists() else None
    return proc, entry


# --------------------------------------------------------------------------- #
# unit level: the tri-state reader
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "payload, expected",
    [
        (PASSED, True),
        (FAILED, False),
        (SKIPPED, None),
        ({"skipped": True}, None),
        ({}, None),
        (None, None),
        ("true", None),
        ({"passed": "false"}, None),
        ({"passed": 0}, None),
    ],
)
def test_tests_passed_is_tri_state(payload, expected):
    assert record_ledger.tests_passed(payload) is expected


def test_a_skipped_stamp_cannot_launder_a_red_suite():
    """``skipped: true`` alongside an explicit failure is still a failure."""
    assert record_ledger.tests_passed({"passed": False, "skipped": True}) is False


# --------------------------------------------------------------------------- #
# end to end: the defects this cycle fixes
# --------------------------------------------------------------------------- #


def test_skipped_suite_is_not_assessed_not_failed(tmp_path):
    """Defect 1: ``{"passed": null, "skipped": true}`` used to record ``false``."""
    proc, entry = _record(tmp_path, SKIPPED)
    assert proc.returncode == 0, proc.stderr
    assert entry is not None
    assert entry["gates"]["G1_tests"] is None, (
        "a skipped suite measured nothing; recording False fabricates a red "
        "G1 that no evidence supports"
    )


def test_red_suite_cannot_be_recorded_as_accepted(tmp_path):
    """Defect 2: an accepted row with ``pytest.json: passed=false`` used to exit 0."""
    proc, entry = _record(tmp_path, FAILED, decision="accepted")
    assert proc.returncode != 0, (
        "an accepted entry was written despite an explicit unit-test failure: "
        f"{entry and entry['gates']}"
    )
    assert "unit-test gate did not pass" in proc.stderr
    assert entry is None, "no ledger file may be written when the gate refuses"


def test_red_suite_is_still_recordable_as_rejected(tmp_path):
    """Refusing ``accepted`` must not stop the failure from being documented."""
    proc, entry = _record(tmp_path, FAILED, decision="rejected")
    assert proc.returncode == 0, proc.stderr
    assert entry["decision"] == "rejected"
    assert entry["gates"]["G1_tests"] is False


def test_absent_and_passing_pytest_json_stay_legal(tmp_path):
    """No pytest.json is *not assessed*; an explicit green stays green."""
    proc, entry = _record(tmp_path, None)
    assert proc.returncode == 0, proc.stderr
    assert entry["gates"]["G1_tests"] is None

    proc, entry = _record(tmp_path.parent / "green", PASSED)
    assert proc.returncode == 0, proc.stderr
    assert entry["gates"]["G1_tests"] is True
    assert entry["decision"] == "accepted"


def test_historical_accepted_rows_with_null_g1_stay_legal():
    """The archived accepted rows carry ``G1_tests: null`` and must not retro-fail."""
    seen = 0
    for run_id in HISTORICAL_G1_NULL:
        entry = json.loads((LEDGER / f"{run_id}.json").read_text())
        assert entry["decision"] == "accepted"
        assert entry["gates"]["G1_tests"] is None, run_id
        seen += 1
    assert seen == 7
