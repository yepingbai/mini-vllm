"""The pytest record a round publishes cannot predate the decision it certifies."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from check_release_state import (  # noqa: E402
    _a_published_suite_is_recorded_after_its_decision_unbound as arm,
)


def _round(root: Path, run: str, decided=None, recorded=None, decision=True, record=True):
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    if decision:
        gate.joinpath("proposals_decision.json").write_text(
            json.dumps({"decided_at": decided} if decided is not None else {}),
            encoding="utf-8",
        )
    if record:
        gate.joinpath("pytest.json").write_text(
            json.dumps({"recorded_at": recorded} if recorded is not None else {}),
            encoding="utf-8",
        )
    return gate


def test_agreeing_stamps_report_nothing(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:00:00+08:00", "2026-12-01T10:05:00+08:00")
    assert arm(tmp_path) == []


def test_equal_stamps_are_allowed(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:00:00+08:00", "2026-12-01T10:00:00+08:00")
    assert arm(tmp_path) == []


def test_suite_recorded_before_decision_is_reported(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:05:00+08:00", "2026-12-01T10:00:00+08:00")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "120000" in bad[0]


def test_message_names_both_stamps(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:05:00+08:00", "2026-12-01T10:00:00+08:00")
    bad = arm(tmp_path)
    assert "2026-12-01T10:05:00+08:00" in bad[0]
    assert "2026-12-01T10:00:00+08:00" in bad[0]


def test_naive_decision_stamp_is_skipped(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:05:00", "2026-12-01T10:00:00+08:00")
    assert arm(tmp_path) == []


def test_naive_record_stamp_is_skipped(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:05:00+08:00", "2026-12-01T10:00:00")
    assert arm(tmp_path) == []


def test_unparseable_decision_stamp_is_skipped(tmp_path):
    _round(tmp_path, "120000", "half past ten", "2026-12-01T10:00:00+08:00")
    assert arm(tmp_path) == []


def test_unparseable_record_stamp_is_skipped(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:05:00+08:00", "not a stamp")
    assert arm(tmp_path) == []


def test_missing_decision_stamp_is_skipped(tmp_path):
    _round(tmp_path, "120000", None, "2026-12-01T10:00:00+08:00")
    assert arm(tmp_path) == []


def test_missing_record_stamp_is_skipped(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:05:00+08:00", None)
    assert arm(tmp_path) == []


def test_round_without_decision_file_is_skipped(tmp_path):
    _round(tmp_path, "120000", None, "2026-12-01T10:00:00+08:00", decision=False)
    assert arm(tmp_path) == []


def test_round_without_record_is_skipped(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:05:00+08:00", None, record=False)
    assert arm(tmp_path) == []


def test_mixed_offset_forms_compare_by_instant(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T02:00:00+00:00", "2026-12-01T10:30:00+0800")
    assert arm(tmp_path) == []


def test_two_rounds_only_the_earlier_one_is_reported(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:05:00+08:00", "2026-12-01T10:00:00+08:00")
    _round(tmp_path, "130000", "2026-12-01T11:00:00+08:00", "2026-12-01T11:30:00+08:00")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "120000" in bad[0]
    assert "130000" not in bad[0]


def test_gates_directory_absent_reports_nothing(tmp_path):
    assert arm(tmp_path) == []
