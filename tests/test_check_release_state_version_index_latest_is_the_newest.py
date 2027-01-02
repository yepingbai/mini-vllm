"""Tests for the version-index latest-order arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _version_index_latest_is_the_newest_unbound as arm  # noqa: E402


def _index(root: Path, versions, latest=None) -> None:
    d = root / "benchmarks" / "results" / "versions"
    d.mkdir(parents=True, exist_ok=True)
    doc: dict = {"versions": [{"version": v} for v in versions]}
    if latest is not None:
        doc["latest"] = latest
    (d / "index.json").write_text(json.dumps(doc), encoding="utf-8")


def test_no_index_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_ordered_versions_with_a_matching_latest_are_silent(tmp_path: Path) -> None:
    _index(tmp_path, ["v010", "v011"], "v011")
    assert arm(tmp_path) == []


def test_an_out_of_order_list_is_reported(tmp_path: Path) -> None:
    _index(tmp_path, ["v011", "v010"], "v010")
    rows = arm(tmp_path)
    assert len(rows) >= 1
    assert any("out of order" in row for row in rows)


def test_a_stale_latest_is_reported(tmp_path: Path) -> None:
    _index(tmp_path, ["v010", "v011"], "v010")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v010" in rows[0]
    assert "v011" in rows[0]


def test_a_single_version_is_out_of_scope(tmp_path: Path) -> None:
    _index(tmp_path, ["v011"], "v010")
    assert arm(tmp_path) == []


def test_a_missing_latest_is_out_of_scope(tmp_path: Path) -> None:
    _index(tmp_path, ["v010", "v011"])
    assert arm(tmp_path) == []


def test_an_empty_latest_is_out_of_scope(tmp_path: Path) -> None:
    _index(tmp_path, ["v010", "v011"], "  ")
    assert arm(tmp_path) == []


def test_an_empty_list_is_out_of_scope(tmp_path: Path) -> None:
    _index(tmp_path, [], "v011")
    assert arm(tmp_path) == []


def test_an_index_without_a_list_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions"
    d.mkdir(parents=True)
    (d / "index.json").write_text('{"latest": "v011"}', encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_index_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions"
    d.mkdir(parents=True)
    (d / "index.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_entries_without_a_version_are_skipped(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions"
    d.mkdir(parents=True)
    (d / "index.json").write_text(
        json.dumps({"versions": [{"run_id": "1"}, {"version": "v010"}, {"version": "v011"}], "latest": "v011"}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_whitespace_is_erased_before_comparing(tmp_path: Path) -> None:
    _index(tmp_path, [" v010 ", "v011 "], " v011")
    assert arm(tmp_path) == []


def test_both_faults_are_reported_together(tmp_path: Path) -> None:
    _index(tmp_path, ["v011", "v010"], "v012")
    assert len(arm(tmp_path)) == 2


def test_a_long_ordered_list_is_silent(tmp_path: Path) -> None:
    _index(tmp_path, ["v001", "v002", "v003", "v004"], "v004")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_index_latest_is_the_newest_unbound(root)" in text
    assert "bad_version_index_latest_is_the_newest" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "the version index's latest is not the newest version it lists" in text
