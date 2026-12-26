"""Tests for the bundle trend-page arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_trend_page_ends_at_the_release_it_records_unbound as arm,
)

MANIFEST = {
    "version": "v001",
    "run_id": "010101",
    "created_at": "2026-12-01T00:00:00+0800",
    "perf_index": 1.05,
    "cumulative": 1.05,
}


def _point(n: int = 1, **over) -> dict:
    point = {
        "n": n,
        "run_id": MANIFEST["run_id"],
        "created_at": MANIFEST["created_at"],
        "decision": "accepted",
        "perf_index": MANIFEST["perf_index"],
        "cumulative": MANIFEST["cumulative"],
    }
    point.update(over)
    return point


def _write(root: Path, points=None, manifest=None, trend_extra=None, bundle="v001") -> None:
    d = root / "benchmarks" / "results" / "versions" / bundle
    d.mkdir(parents=True, exist_ok=True)
    m = dict(MANIFEST)
    m["version"] = bundle
    if manifest:
        m.update(manifest)
    (d / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    trend = {"this_version_perf_index": m["perf_index"], "gate": 1.03, "points": points or [_point()]}
    trend.update(trend_extra or {})
    (d / "trend.json").write_text(json.dumps(trend), encoding="utf-8")


def test_no_versions_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_chain_that_ends_at_the_release_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_numbered_chain_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, points=[_point(1), _point(2), _point(3)])
    assert arm(tmp_path) == []


def test_a_chain_ending_at_another_run_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, points=[_point(1), _point(2, run_id="010102")])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "run_id" in rows[0] and "010102" in rows[0]


def test_a_chain_ending_at_another_index_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, points=[_point(1, perf_index=1.02)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "perf_index" in rows[0]


def test_a_chain_ending_at_another_product_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, points=[_point(1, cumulative=1.01)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "cumulative" in rows[0]


def test_a_chain_ending_at_another_time_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, points=[_point(1, created_at="2026-12-02T00:00:00+0800")])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "created_at" in rows[0]


def test_a_chain_that_is_not_numbered_from_one_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, points=[_point(2), _point(3)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "numbers its points" in rows[0]


def test_a_numbering_gap_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, points=[_point(1), _point(3)])
    assert len(arm(tmp_path)) == 1


def test_a_duplicated_number_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, points=[_point(1), _point(1)])
    assert len(arm(tmp_path)) == 1


def test_a_stated_index_that_differs_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, trend_extra={"this_version_perf_index": 1.09})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "this_version_perf_index" in rows[0]


def test_a_bundle_without_points_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, points=[])
    assert arm(tmp_path) == []


def test_a_bundle_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v002"
    d.mkdir(parents=True)
    (d / "trend.json").write_text(json.dumps({"points": [_point()]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_trend_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path)
    (tmp_path / "benchmarks/results/versions/v001/trend.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_trend_page_ends_at_the_release_it_records_unbound(root)" in text
    assert "bad_version_trend_page_ends_at_the_release_it_records" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a bundle's trend page does not end at the release it records" in text
