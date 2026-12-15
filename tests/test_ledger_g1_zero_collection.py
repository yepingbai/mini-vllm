"""A ``pytest.json`` that measured nothing must not record a green G1 square.

``record_ledger.tests_passed`` reads the count shape as ``failed == 0``, so
``{"passed": 0, "failed": 0}`` -- the payload pytest leaves behind when it
collects or runs **zero** tests (exit 5, or every test skipped) -- was recorded
as ``gates.G1_tests: true`` while the same measured fact in the bare shape
``{"passed": 0}`` was correctly ``None``.  One fact, two verdicts, and the green
one is copied verbatim into every frozen ``versions/vNNN`` ``ledger.jsonl``,
where no reader can catch it afterwards: ``check_evidence.py``'s E0-E4 arms only
require an int ``passed``, a matching prose count and ``failed``/``errors == 0``.

The repo already refuses this reading one gate over: ``accuracy_gate`` demands
``0 < total == exact`` because a ``total: 0`` payload certifies nothing.  G1 is
now the same shape: green needs at least one measured test.

The same reader also ignored the other half of the pair pytest reports: a suite
that ends ``993 passed, 4 errors`` (collection or teardown failures, exit 1)
carried ``errors: 4`` beside ``failed: 0`` and was read as green, so an
``accepted`` row froze ``G1_tests: true`` for a suite that did not pass.
``scripts/check_evidence.py``'s E4 refuses exactly that pair (``failed`` *and*
``errors``) on the same artifact, and ``scripts/check_release_state.py`` replays
this reader, so the two shipped validators disagreed about one file.  A
non-numeric ``errors`` (``true``, ``"4"``) is not a count and leaves the pair's
reading alone, which is exactly how E4 treats it (``num(errors) and errors > 0``).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import record_ledger

ROOT = Path(__file__).resolve().parent.parent

#: What pytest reports when nothing ran ("no tests ran in 0.01s", exit 5).
NO_TESTS = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0}


def _comparison() -> dict:
    """A clean passing gate comparison; only G1 is under test."""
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


def test_zero_measured_counts_are_not_a_green_square():
    """``{"passed": 0, "failed": 0}`` measured nothing, so G1 is not assessed."""
    assert record_ledger.tests_passed({**NO_TESTS, "summary": "no tests ran in 0.01s"}) is not True


def test_zero_measured_counts_are_not_recorded_as_a_green_gate(tmp_path: Path):
    """End to end: the recorder must not freeze a fabricated green square.

    The row is still written (a zero-collection suite is not a *measured*
    failure), but it may not claim that a suite passed.
    """
    proc, entry = _record(tmp_path, {**NO_TESTS, "summary": "no tests ran in 0.01s"})
    assert proc.returncode == 0, proc.stderr
    assert entry is not None
    assert entry["gates"]["G1_tests"] is not True


def test_a_fully_skipped_suite_is_not_green_either(tmp_path: Path):
    proc, entry = _record(tmp_path, {"passed": 0, "failed": 0, "skipped": 12})
    assert entry is not None
    assert entry["gates"]["G1_tests"] is not True


def test_collection_errors_refuse_an_accepted_row(tmp_path: Path):
    """``993 passed, 4 errors`` is not a pass, so no immutable green row.

    E4 of ``scripts/check_evidence.py`` calls this same artifact an ERROR
    (``pytest.json`` says ``errors=4`` while the record claims a pass), so the
    recorder must not be the tool that certifies it in the first place.
    """
    proc, entry = _record(
        tmp_path,
        {"passed": 993, "failed": 0, "errors": 4, "raw": "993 passed, 4 errors in 60.0s"},
    )
    assert proc.returncode != 0
    assert "unit-test gate did not pass" in proc.stderr
    assert entry is None


def test_collection_errors_are_recorded_as_a_red_square_when_not_accepted(tmp_path: Path):
    """A rejected row keeps the reading: the suite did not pass, so G1 is False."""
    proc, entry = _record(
        tmp_path,
        {"passed": 993, "failed": 0, "errors": 4, "raw": "993 passed, 4 errors in 60.0s"},
        decision="rejected",
    )
    assert proc.returncode == 0, proc.stderr
    assert entry is not None
    assert entry["gates"]["G1_tests"] is False


@pytest.mark.parametrize(
    "payload, expected",
    [
        ({"passed": 671, "failed": 0}, True),
        ({"passed": 671, "failed": 0, "errors": 0}, True),
        ({"passed": 993, "failed": 0, "errors": 4}, False),
        ({"passed": 993, "failed": 0, "errors": 4.0}, False),
        ({"passed": 993, "failed": 0, "errors": True}, True),
        ({"passed": 993, "failed": 0, "errors": "4"}, True),
        ({"passed": 0, "failed": 1}, False),
        ({"passed": 3, "failed": 0}, True),
        ({"passed": 0, "failed": 0}, None),
        ({"passed": 0}, None),
        ({"passed": None, "skipped": True}, None),
        ({"passed": True}, True),
        ({"passed": False}, False),
    ],
)
def test_real_counts_still_answer_both_ways(payload, expected):
    """The fix is 'at least one test measured', never 'always not assessed'."""
    assert record_ledger.tests_passed(payload) is expected
