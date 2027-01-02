"""A mean cannot fall outside the extremes it is the mean of."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_stated_mean_is_bracketed_by_its_own_extremes_unbound,
)


_MISSING: object = object()


def build(tmp_path: Path, payload: object, name: str = "calibration/summary.json") -> Path:
    path = tmp_path / "benchmarks" / "results" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, payload: object) -> list[str]:
    return _a_stated_mean_is_bracketed_by_its_own_extremes_unbound(build(tmp_path, payload))


def stats(
    mean: object = _MISSING,
    low: object = _MISSING,
    high: object = _MISSING,
) -> dict[str, object]:
    payload: dict[str, object] = {"n": 8}
    if mean is not _MISSING:
        payload["mean"] = mean
    if low is not _MISSING:
        payload["min"] = low
    if high is not _MISSING:
        payload["max"] = high
    return payload


def test_a_mean_inside_its_extremes_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"envelope": stats(1.008, 0.9695, 1.029)}) == []


def test_a_mean_on_the_low_end_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"block": stats(0.9, 0.9, 1.1)}) == []


def test_a_mean_on_the_high_end_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"block": stats(1.1, 0.9, 1.1)}) == []


def test_a_mean_below_its_minimum_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"block": stats(0.5, 0.9, 1.1)})
    assert "mean 0.5 outside the extremes [0.9, 1.1]" in finding


def test_a_mean_above_its_maximum_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"block": stats(1.4, 0.9, 1.1)})
    assert "mean 1.4 outside" in finding


def test_the_finding_names_the_file_it_lives_in(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"block": stats(2.0, 0.0, 1.0)})
    assert finding.startswith("benchmarks/results/calibration/summary.json: ")


def test_a_block_missing_its_maximum_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"block": stats(5.0, 0.0)}) == []


def test_a_non_numeric_mean_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"block": stats("1.0", 0.0, 2.0)}) == []


def test_a_boolean_minimum_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"block": stats(0.5, True, 2.0)}) == []


def test_a_block_nested_in_a_list_is_found(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"rows": [{"phase": "on"}, stats(-1.0, 0.0, 1.0)]})
    assert "mean -1.0" in finding


def test_a_block_nested_in_a_dict_is_found(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"summary": {"per_case": stats(9.0, 0.0, 1.0)}})
    assert "outside the extremes" in finding


def test_a_negative_spread_beside_it_is_not_read(tmp_path: Path) -> None:
    block = stats(1.0, 0.0, 2.0)
    block["sd"] = -3.0
    assert one(tmp_path, {"block": block}) == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [stats(9.0, 0.0, 1.0)]) == []


def test_a_tree_without_results_is_clean(tmp_path: Path) -> None:
    assert _a_stated_mean_is_bracketed_by_its_own_extremes_unbound(tmp_path) == []
