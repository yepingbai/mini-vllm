"""Tests for the bundle cumulative arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_trend_cumulative_is_the_product_of_its_accepted_points_unbound as arm,
)


def _point(n: int, decision: str, index: float, cumulative: float) -> dict:
    return {
        "n": n,
        "run_id": f"01010{n}",
        "decision": decision,
        "perf_index": index,
        "cumulative": cumulative,
    }


def _write(root: Path, points, bundle: str = "v001") -> None:
    d = root / "benchmarks" / "results" / "versions" / bundle
    d.mkdir(parents=True, exist_ok=True)
    (d / "trend.json").write_text(json.dumps({"points": points}), encoding="utf-8")


def test_no_versions_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_single_accepted_point_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_point(1, "accepted", 1.05, 1.05)])
    assert arm(tmp_path) == []


def test_a_multiplied_chain_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [
        _point(1, "accepted", 1.05, 1.05),
        _point(2, "accepted", 1.02, 1.05 * 1.02),
    ])
    assert arm(tmp_path) == []


def test_a_rejected_point_does_not_multiply(tmp_path: Path) -> None:
    _write(tmp_path, [
        _point(1, "accepted", 1.05, 1.05),
        _point(2, "rejected", 0.9, 1.05),
    ])
    assert arm(tmp_path) == []


def test_a_cumulative_that_skips_a_factor_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [
        _point(1, "accepted", 1.05, 1.05),
        _point(2, "accepted", 1.02, 1.02),
    ])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "point 2" in rows[0]


def test_a_cumulative_that_multiplies_a_rejected_point_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [
        _point(1, "accepted", 1.05, 1.05),
        _point(2, "rejected", 0.9, 1.05 * 0.9),
    ])
    assert len(arm(tmp_path)) == 1


def test_a_cumulative_below_one_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_point(1, "accepted", 1.05, 0.95)])
    assert len(arm(tmp_path)) == 1


def test_a_wrong_point_drags_the_next_one_with_it(tmp_path: Path) -> None:
    _write(tmp_path, [
        _point(1, "accepted", 1.05, 1.05),
        _point(2, "accepted", 1.02, 1.09),
        _point(3, "accepted", 1.01, 1.09 * 1.01),
    ])
    assert len(arm(tmp_path)) == 2


def test_a_point_without_a_cumulative_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [{"n": 1, "decision": "accepted", "perf_index": 1.05}])
    assert arm(tmp_path) == []


def test_a_point_without_an_index_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [{"n": 1, "decision": "accepted", "cumulative": 1.05}])
    assert arm(tmp_path) == []


def test_a_trend_without_points_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v002"
    d.mkdir(parents=True)
    (d / "trend.json").write_text(json.dumps({"gate": 1.03}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_trend_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v003"
    d.mkdir(parents=True)
    (d / "trend.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_floating_point_rounding_is_tolerated(tmp_path: Path) -> None:
    _write(tmp_path, [
        _point(1, "accepted", 1.0969167441521719, 1.0969167441521719),
        _point(2, "accepted", 1.130756377762904, 1.0969167441521719 * 1.130756377762904),
    ])
    assert arm(tmp_path) == []


def test_each_bundle_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, [_point(1, "accepted", 1.05, 1.05)], bundle="v001")
    _write(tmp_path, [_point(1, "accepted", 1.05, 1.02)], bundle="v002")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_trend_cumulative_is_the_product_of_its_accepted_points_unbound(root)" in text
    assert "bad_version_trend_cumulative_is_the_product_of_its_accepted_points" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a bundle prints a cumulative no sequence of its own points reaches" in text
