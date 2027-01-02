"""A round's lane files may only be numbered one to N without a gap."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_lane_files_are_numbered_without_a_gap_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _lane(root: Path, run: str, name: str, body=None) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    text = body if isinstance(body, str) else json.dumps(body or {"run_id": run})
    (gate / name).write_text(text, encoding="utf-8")
    return root


def _round(root: Path, run: str, count: int) -> Path:
    for number in range(1, count + 1):
        _lane(root, run, f"lane_p{number}.json")
    return root


def test_a_full_sequence_is_green(checked, tmp_path):
    _round(tmp_path, "130000", 8)
    assert checked._lane_files_are_numbered_without_a_gap_unbound(tmp_path) == []


def test_a_single_lane_is_green(checked, tmp_path):
    _round(tmp_path, "130000", 1)
    assert checked._lane_files_are_numbered_without_a_gap_unbound(tmp_path) == []


def test_a_gap_in_the_middle_is_reported(checked, tmp_path):
    _round(tmp_path, "130000", 8)
    (tmp_path / "benchmarks" / "results" / "gates" / "130000" / "lane_p4.json").unlink()
    findings = checked._lane_files_are_numbered_without_a_gap_unbound(tmp_path)
    assert len(findings) == 1
    assert "130000" in findings[0] and "lane_p4.json" in findings[0]


def test_a_gap_leaves_the_count_short(checked, tmp_path):
    _round(tmp_path, "130000", 8)
    (tmp_path / "benchmarks" / "results" / "gates" / "130000" / "lane_p1.json").unlink()
    findings = checked._lane_files_are_numbered_without_a_gap_unbound(tmp_path)
    assert len(findings) == 1 and "7 lane_pN.json" in findings[0]


def test_a_round_that_ends_early_is_not_judged(checked, tmp_path):
    _round(tmp_path, "130000", 7)
    assert checked._lane_files_are_numbered_without_a_gap_unbound(tmp_path) == []


def test_a_lane_numbered_from_zero_is_reported(checked, tmp_path):
    _lane(tmp_path, "130000", "lane_p0.json")
    _lane(tmp_path, "130000", "lane_p1.json")
    assert len(checked._lane_files_are_numbered_without_a_gap_unbound(tmp_path)) == 1


def test_two_rounds_are_judged_on_their_own(checked, tmp_path):
    _round(tmp_path, "130000", 2)
    _round(tmp_path, "140000", 3)
    (tmp_path / "benchmarks" / "results" / "gates" / "140000" / "lane_p2.json").unlink()
    findings = checked._lane_files_are_numbered_without_a_gap_unbound(tmp_path)
    assert len(findings) == 1 and "140000" in findings[0]


def test_a_named_lane_is_not_judged(checked, tmp_path):
    _lane(tmp_path, "080544", "lane_c1state.json")
    _lane(tmp_path, "080544", "lane_c2state.json")
    assert checked._lane_files_are_numbered_without_a_gap_unbound(tmp_path) == []


def test_a_suffixed_lane_name_is_not_judged(checked, tmp_path):
    _lane(tmp_path, "130000", "lane_p1insitu.json")
    _lane(tmp_path, "130000", "lane_l3diff.json")
    assert checked._lane_files_are_numbered_without_a_gap_unbound(tmp_path) == []


def test_a_round_without_lane_files_is_not_judged(checked, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "130000"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "pytest.json").write_text("{}", encoding="utf-8")
    assert checked._lane_files_are_numbered_without_a_gap_unbound(tmp_path) == []


def test_a_lane_file_that_will_not_parse_is_still_counted(checked, tmp_path):
    _round(tmp_path, "130000", 2)
    _lane(tmp_path, "130000", "lane_p3.json", "{not json")
    assert checked._lane_files_are_numbered_without_a_gap_unbound(tmp_path) == []


def test_a_root_without_gates_is_green(checked, tmp_path):
    assert checked._lane_files_are_numbered_without_a_gap_unbound(tmp_path) == []


def test_the_real_archive_still_passes(checked):
    assert checked._lane_files_are_numbered_without_a_gap_unbound(ROOT) == []
