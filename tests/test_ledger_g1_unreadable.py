"""G1 must survive the two commonest ways a ``pytest.json`` can be unreadable.

``record_ledger.py`` reads the ``pytest.json`` that sits beside the comparison
with::

    try:
        gates["G1_tests"] = tests_passed(json.loads(tests_path.read_text()))
    except json.JSONDecodeError:
        gates["G1_tests"] = None

The tri-state contract says an unassessed suite records ``null``, never a
fabricated red — and the docstring of the sibling test file names "unreadable
shape" as one of those cases.  But ``JSONDecodeError`` is only one of the ways
``read_text()``/``json.loads()`` can fail:

* a file that is not UTF-8 (a binary stamp, a UTF-16 dump, a truncated write
  that landed in a different encoding) raises ``UnicodeDecodeError``, which is
  a ``ValueError`` — **not** a ``JSONDecodeError``; and
* a *directory* named ``pytest.json`` (a half-finished unpack, a stray mkdir)
  raises ``IsADirectoryError``, an ``OSError``.

Neither is caught, so the recorder dies before the row is built: the cycle
cannot be recorded at all, and ``prelease_publish.unrecorded_run`` then refuses
to publish it — for a reason that has nothing to do with the cycle's result.
Every other auxiliary-JSON reader in the release tooling already normalises
``(OSError, ValueError)`` (``check_release_state.load``,
``prelease_publish.unrecorded_run``, ``version_snapshot._load_index``); the G1
reader was the one that did not.

These tests pin exit 0 plus ``G1_tests: null`` for both shapes, and keep a
positive control that a readable ``{"passed": true}`` still records ``true``.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _comparison() -> dict:
    """A clean, passing comparison: only the G1 read is under test."""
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


def _run(tmp_path: Path, pytest_payload: bytes | None, as_directory: bool = False):
    """Record a synthetic cycle; return (proc, entry|None)."""
    gate_dir = tmp_path / "gates" / "900002"
    gate_dir.mkdir(parents=True)
    (gate_dir / "comparison.json").write_text(json.dumps(_comparison()))
    stamp = gate_dir / "pytest.json"
    if as_directory:
        stamp.mkdir()
    elif pytest_payload is not None:
        stamp.write_bytes(pytest_payload)

    ledger_dir = tmp_path / "ledger"
    argv = [
        sys.executable,
        str(ROOT / "scripts" / "record_ledger.py"),
        "--comparison",
        str(gate_dir / "comparison.json"),
        "--out-dir",
        str(ledger_dir),
        "--run-id",
        "900002",
        "--branch",
        "bench-dev-improved-900002-agent1",
        "--proposal-id",
        "P-900002",
        "--agent",
        "synthetic",
        "--tl-approval",
        "APPROVED:P-900002",
        "--decision",
        "rejected",
        "--reason",
        "synthetic",
    ]
    proc = subprocess.run(argv, capture_output=True, text=True)
    out = ledger_dir / "900002.json"
    entry = json.loads(out.read_text()) if out.exists() else None
    return proc, entry


def test_a_non_utf8_pytest_json_is_unassessed_not_fatal(tmp_path):
    """A binary stamp must record ``G1_tests: null``, not kill the recorder."""
    proc, entry = _run(tmp_path, b"\xff\xfe{\x00}\x00 not utf-8")

    assert proc.returncode == 0, proc.stderr
    assert entry is not None, "the recorder wrote no ledger row at all"
    assert entry["gates"]["G1_tests"] is None


def test_a_directory_named_pytest_json_is_unassessed_not_fatal(tmp_path):
    """An ``OSError`` from the same line must be normalised the same way."""
    proc, entry = _run(tmp_path, None, as_directory=True)

    assert proc.returncode == 0, proc.stderr
    assert entry is not None, "the recorder wrote no ledger row at all"
    assert entry["gates"]["G1_tests"] is None


def test_a_readable_passing_stamp_still_records_true(tmp_path):
    """Positive control: the widened except must not swallow a real verdict."""
    proc, entry = _run(tmp_path, json.dumps({"passed": True}).encode())

    assert proc.returncode == 0, proc.stderr
    assert entry is not None
    assert entry["gates"]["G1_tests"] is True
