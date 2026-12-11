"""Accepted rows must not multiply the chain with a red/absent unit-test gate."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.check_release_state import (  # noqa: E402
    TEST_EVIDENCE_SINCE,
    _accepted_without_test_evidence,
)


def _cycle(run_id, created_at, g1, decision="accepted"):
    return {
        "run_id": run_id,
        "created_at": created_at,
        "decision": decision,
        "gates": {"G1_tests": g1, "G2_accuracy": True, "G3_performance": True},
    }


def test_red_suite_on_accepted_row_is_reported():
    bad = _accepted_without_test_evidence(
        [_cycle("999001", "2026-12-03T10:00:00+0800", False)]
    )
    assert len(bad) == 1 and "G1_tests=False" in bad[0]


def test_missing_suite_on_accepted_row_is_reported():
    bad = _accepted_without_test_evidence(
        [_cycle("999002", "2026-12-03T10:00:00+0800", None)]
    )
    assert len(bad) == 1 and "G1_tests=None" in bad[0]


def test_green_suite_passes():
    assert _accepted_without_test_evidence(
        [_cycle("999003", "2026-12-03T10:00:00+0800", True)]
    ) == []


def test_legacy_rows_before_boundary_are_grandfathered():
    assert _accepted_without_test_evidence(
        [_cycle("081008", "2026-11-30T08:20:58+0800", None)]
    ) == []
    assert "2026-11-30T17:00:00" == TEST_EVIDENCE_SINCE


def test_rejected_rows_are_ignored():
    assert _accepted_without_test_evidence(
        [_cycle("999004", "2026-12-03T10:00:00+0800", False, decision="rejected")]
    ) == []
