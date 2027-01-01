"""A version bundle's trend must plot one point for every round behind it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import check_release_state as crs


def _bundle(root: Path, name: str, cycle, points, *, manifest: bool = True, trend: bool = True) -> Path:
    directory = root / "benchmarks/results/versions" / name
    directory.mkdir(parents=True, exist_ok=True)
    if manifest:
        (directory / "manifest.json").write_text(json.dumps({"version": name, "cycle": cycle}))
    if trend:
        (directory / "trend.json").write_text(json.dumps({"points": points}))
    return directory


def _points(count: int) -> list[dict]:
    return [{"n": index, "run_id": f"run{index}"} for index in range(1, count + 1)]


def _run(root: Path) -> list[str]:
    return crs._a_version_bundle_plots_one_point_per_round_unbound(root)


def test_a_bundle_with_one_point_per_round_passes(tmp_path: Path) -> None:
    _bundle(tmp_path, "v001", 3, _points(3))
    assert _run(tmp_path) == []


def test_a_release_with_a_single_round_passes(tmp_path: Path) -> None:
    _bundle(tmp_path, "v001", 1, _points(1))
    assert _run(tmp_path) == []


def test_two_bundles_are_both_read(tmp_path: Path) -> None:
    _bundle(tmp_path, "v001", 3, _points(3))
    _bundle(tmp_path, "v002", 7, _points(7))
    assert _run(tmp_path) == []


def test_a_missing_versions_tree_is_not_judged(tmp_path: Path) -> None:
    assert _run(tmp_path) == []


def test_a_bundle_without_a_manifest_is_not_judged(tmp_path: Path) -> None:
    _bundle(tmp_path, "v001", 3, _points(2), manifest=False)
    assert _run(tmp_path) == []


def test_a_bundle_without_a_trend_is_not_judged(tmp_path: Path) -> None:
    _bundle(tmp_path, "v001", 3, _points(2), trend=False)
    assert _run(tmp_path) == []


def test_an_unreadable_manifest_is_not_judged(tmp_path: Path) -> None:
    directory = _bundle(tmp_path, "v001", 3, _points(2))
    (directory / "manifest.json").write_text("{not json")
    assert _run(tmp_path) == []


def test_an_unreadable_trend_is_not_judged(tmp_path: Path) -> None:
    directory = _bundle(tmp_path, "v001", 3, _points(2))
    (directory / "trend.json").write_text("{not json")
    assert _run(tmp_path) == []


def test_a_manifest_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    directory = _bundle(tmp_path, "v001", 3, _points(2))
    (directory / "manifest.json").write_text(json.dumps([1, 2, 3]))
    assert _run(tmp_path) == []


def test_a_trend_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    directory = _bundle(tmp_path, "v001", 3, _points(2))
    (directory / "trend.json").write_text(json.dumps([1, 2, 3]))
    assert _run(tmp_path) == []


def test_a_manifest_without_a_cycle_is_not_judged(tmp_path: Path) -> None:
    _bundle(tmp_path, "v001", None, _points(2))
    assert _run(tmp_path) == []


def test_a_cycle_that_is_not_an_integer_is_not_judged(tmp_path: Path) -> None:
    _bundle(tmp_path, "v001", "3", _points(2))
    assert _run(tmp_path) == []


def test_a_boolean_cycle_is_not_judged(tmp_path: Path) -> None:
    _bundle(tmp_path, "v001", True, _points(2))
    assert _run(tmp_path) == []


def test_a_trend_without_points_is_not_judged(tmp_path: Path) -> None:
    directory = _bundle(tmp_path, "v001", 3, _points(2))
    (directory / "trend.json").write_text(json.dumps({"cumulative": 1.1}))
    assert _run(tmp_path) == []


def test_points_that_are_not_a_list_are_not_judged(tmp_path: Path) -> None:
    _bundle(tmp_path, "v001", 3, {"n": 1})
    assert _run(tmp_path) == []


def test_a_short_chain_is_reported(tmp_path: Path) -> None:
    _bundle(tmp_path, "v001", 5, _points(3))
    bad = _run(tmp_path)
    assert len(bad) == 1
    assert "plots 3 points" in bad[0]
    assert "cycle 5" in bad[0]


def test_a_chain_that_plots_one_round_twice_is_reported(tmp_path: Path) -> None:
    _bundle(tmp_path, "v001", 3, _points(4))
    bad = _run(tmp_path)
    assert len(bad) == 1
    assert "plots 4 points" in bad[0]


def test_the_message_names_the_bundle(tmp_path: Path) -> None:
    _bundle(tmp_path, "v007", 9, _points(2))
    bad = _run(tmp_path)
    assert any("versions/v007/trend.json" in message for message in bad)


def test_the_real_archive_plots_every_round(tmp_path: Path) -> None:
    repo = Path(__file__).resolve().parents[1]
    assert (repo / "benchmarks/results/versions/index.json").is_file()
    assert _run(repo) == []
