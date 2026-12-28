"""Tests for the suite-ordering arm: the suite follows the proposals."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_suite_is_recorded_after_its_round_filed_its_proposals_unbound

FILED = "2026-12-29T05:12:56+08:00"
RAN = "2026-12-29T05:20:00+08:00"


def write_round(root: Path, run_id: str, filed: object, ran: object) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "proposals.json").write_text(
        json.dumps({"filed_at": filed, "proposals": []}), encoding="utf-8"
    )
    (gates / "pytest.json").write_text(
        json.dumps({"recorded_at": ran, "passed": 1}), encoding="utf-8"
    )


def test_a_suite_recorded_after_filing_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "051256", FILED, RAN)
    assert arm(tmp_path) == []


def test_a_suite_recorded_at_the_filing_moment_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "051256", FILED, FILED)
    assert arm(tmp_path) == []


def test_a_suite_recorded_before_filing_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "051256", RAN, FILED)
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "051256" in bad[0]
    assert "pytest.json" in bad[0]


def test_the_report_quotes_both_stamps(tmp_path: Path) -> None:
    write_round(tmp_path, "051256", RAN, FILED)
    bad = arm(tmp_path)
    assert FILED in bad[0]
    assert RAN in bad[0]


def test_one_report_per_round(tmp_path: Path) -> None:
    write_round(tmp_path, "051256", RAN, FILED)
    write_round(tmp_path, "051300", FILED, RAN)
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "051256" in bad[0]


def test_a_missing_proposals_record_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "051256"
    gates.mkdir(parents=True)
    (gates / "pytest.json").write_text(json.dumps({"recorded_at": FILED}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_suite_record_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "051256"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text(json.dumps({"filed_at": FILED}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_suite_stamp_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "051256", FILED, None)
    assert arm(tmp_path) == []


def test_a_missing_filing_stamp_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "051256", None, RAN)
    assert arm(tmp_path) == []


def test_a_non_text_stamp_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "051256", 51256, RAN)
    assert arm(tmp_path) == []


def test_an_unparseable_stamp_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "051256", FILED, "not a stamp")
    assert arm(tmp_path) == []


def test_mixed_aware_and_naive_stamps_are_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "051256", "2026-12-29T05:12:56", RAN)
    assert arm(tmp_path) == []


def test_a_non_object_suite_record_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "051256"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text(json.dumps({"filed_at": FILED}), encoding="utf-8")
    (gates / "pytest.json").write_text("[1]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_object_proposals_record_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "051256"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text("[1]", encoding="utf-8")
    (gates / "pytest.json").write_text(json.dumps({"recorded_at": FILED}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_gates_tree_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_utc_stamps_are_compared_across_zones(tmp_path: Path) -> None:
    write_round(tmp_path, "051256", "2026-12-28T21:12:56+00:00", "2026-12-29T05:20:00+08:00")
    assert arm(tmp_path) == []


def test_a_bad_round_beside_a_good_one_is_reported_once(tmp_path: Path) -> None:
    write_round(tmp_path, "051256", RAN, FILED)
    write_round(tmp_path, "051300", "2026-12-29T05:12:56+00:00", "2026-12-28T20:00:00+00:00")
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert any("051256" in b for b in bad)
    assert any("051300" in b for b in bad)


def test_the_arm_is_wired_into_the_report(tmp_path: Path) -> None:
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    wire = "    bad_a_suite_is_recorded_after_its_round_filed_its_proposals = _a_suite_is_recorded_after_its_round_filed_its_proposals_unbound(root)\n"
    assert source.count(wire) == 1
    assert (
        "not bad_a_suite_is_recorded_after_its_round_filed_its_proposals, "
        '"a round\'s suite is stamped before the proposals beside it were filed'
    ) in source
