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


def _cycle_without_created_at(run_id, g1, decision="accepted"):
    row = _cycle(run_id, None, g1, decision)
    del row["created_at"]
    return row


def test_a_missing_created_at_is_not_grandfathered():
    # The boundary is a licence to skip the check, so it needs proof: a row
    # that cannot say when it was created is judged, not exempted.
    bad = _accepted_without_test_evidence([_cycle_without_created_at("999005", None)])
    assert len(bad) == 1 and "G1_tests=None" in bad[0]


def test_empty_and_epoch_stamps_are_judged():
    for stamp in ("", "   ", 0, 1_800_000_000):
        bad = _accepted_without_test_evidence([_cycle("999006", stamp, None)])
        assert len(bad) == 1, stamp


def test_a_stamp_without_an_offset_is_judged():
    # 084008 is the archive's only offset-less stamp; it cannot be placed
    # against a +0800 boundary, so on an accepted row it must be judged.
    for stamp in ("2026-11-30T08:52:29", "2026-11-30"):
        bad = _accepted_without_test_evidence([_cycle("999007", stamp, None)])
        assert len(bad) == 1, stamp


def test_utc_spelling_after_the_boundary_is_judged():
    # 2026-11-30T10:00:00Z is 18:00+08:00: after the boundary, yet it sorts
    # before the boundary string -- the defect this test pins.
    bad = _accepted_without_test_evidence(
        [_cycle("999008", "2026-11-30T10:00:00Z", False)]
    )
    assert len(bad) == 1 and "G1_tests=False" in bad[0]
