"""A lane that records a ceiling records the bound, the bar and the basis."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_lane_s_ceiling_states_its_bound_its_bar_and_its_basis_unbound as arm,
)

PARTS = {"perf_index_max": 1.0181, "below_bar": True, "basis": "step_ms x rows"}


def build(
    tmp_path: Path,
    lane: dict[str, object] | None = None,
    run_id: str = "050633",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if lane is None:
        lane = {"ceiling": dict(PARTS)}
    (base / "lane_p1.json").write_text(json.dumps(lane), encoding="utf-8")
    return tmp_path


def test_a_ceiling_with_all_three_parts_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_no_ceiling_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"note": "read-only probe"})
    assert arm(tmp_path) == []


def test_a_ceiling_that_is_not_a_mapping_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"ceiling": 1.0181})
    assert arm(tmp_path) == []


def test_a_bound_that_is_not_a_number_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"ceiling": {"perf_index_max": "1.0181", "below_bar": True, "basis": "x"}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert "1.0181" in report[0]


def test_a_boolean_bound_is_not_a_number(tmp_path: Path) -> None:
    build(tmp_path, lane={"ceiling": {"perf_index_max": True, "below_bar": True, "basis": "x"}})
    assert len(arm(tmp_path)) == 1


def test_a_missing_bound_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"ceiling": {"below_bar": True, "basis": "x"}})
    assert len(arm(tmp_path)) == 1


def test_a_bar_that_is_not_a_boolean_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"ceiling": {"perf_index_max": 1.02, "below_bar": "yes", "basis": "x"}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "below_bar" in report[0]


def test_a_missing_bar_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"ceiling": {"perf_index_max": 1.02, "basis": "x"}})
    assert len(arm(tmp_path)) == 1


def test_a_basis_that_is_not_text_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"ceiling": {"perf_index_max": 1.02, "below_bar": True, "basis": 7}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "basis" in report[0]


def test_a_blank_basis_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"ceiling": {"perf_index_max": 1.02, "below_bar": True, "basis": "  "}})
    assert len(arm(tmp_path)) == 1


def test_a_missing_basis_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"ceiling": {"perf_index_max": 1.02, "below_bar": False}})
    assert len(arm(tmp_path)) == 1


def test_a_ceiling_that_clears_the_bar_is_clean(tmp_path: Path) -> None:
    build(
        tmp_path,
        lane={"ceiling": {"perf_index_max": 1.0541, "below_bar": False, "basis": "cbrt of three"}},
    )
    assert arm(tmp_path) == []


def test_every_filing_of_a_round_is_read(tmp_path: Path) -> None:
    base = build(tmp_path)
    gates = base / "benchmarks" / "results" / "gates" / "050633"
    (gates / "lane_p2.json").write_text(
        json.dumps({"ceiling": {"perf_index_max": 1.0, "below_bar": True}}), encoding="utf-8"
    )
    (gates / "lane_p3.json").write_text(json.dumps({"ceiling": dict(PARTS)}), encoding="utf-8")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p2.json" in report[0]


def test_a_file_that_is_not_json_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_tree_without_gate_directories_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []
