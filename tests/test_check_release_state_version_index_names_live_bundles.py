"""Tests for the version-index arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _version_index_names_live_bundles_unbound as arm  # noqa: E402


def _index(root: Path, entries, latest=None, count=None) -> None:
    versions = root / "benchmarks" / "results" / "versions"
    versions.mkdir(parents=True, exist_ok=True)
    doc: dict = {"versions": entries}
    if latest is not None:
        doc["latest"] = latest
    if count is not None:
        doc["count"] = count
    (versions / "index.json").write_text(json.dumps(doc), encoding="utf-8")
    for entry in entries:
        if isinstance(entry, dict) and isinstance(entry.get("version"), str):
            (versions / entry["version"].strip()).mkdir(exist_ok=True)


def test_no_index_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_listed_bundle_that_exists_is_silent(tmp_path: Path) -> None:
    _index(tmp_path, [{"version": "v011"}], "v011", 1)
    assert arm(tmp_path) == []


def test_a_listed_bundle_that_is_missing_is_reported(tmp_path: Path) -> None:
    _index(tmp_path, [{"version": "v011"}], "v011", 1)
    (tmp_path / "benchmarks" / "results" / "versions" / "v011").rmdir()
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v011" in rows[0]


def test_a_latest_that_is_not_listed_is_reported(tmp_path: Path) -> None:
    _index(tmp_path, [{"version": "v010"}, {"version": "v011"}], "v012", 2)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v012" in rows[0]


def test_a_count_that_does_not_match_is_reported(tmp_path: Path) -> None:
    _index(tmp_path, [{"version": "v010"}, {"version": "v011"}], "v011", 3)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "3" in rows[0]
    assert "2" in rows[0]


def test_a_missing_latest_is_out_of_scope(tmp_path: Path) -> None:
    _index(tmp_path, [{"version": "v011"}])
    assert arm(tmp_path) == []


def test_a_non_integer_count_is_out_of_scope(tmp_path: Path) -> None:
    _index(tmp_path, [{"version": "v011"}], "v011", "1")
    assert arm(tmp_path) == []


def test_an_empty_version_list_is_out_of_scope(tmp_path: Path) -> None:
    _index(tmp_path, [], "v011", 1)
    assert arm(tmp_path) == []


def test_an_index_without_versions_is_out_of_scope(tmp_path: Path) -> None:
    versions = tmp_path / "benchmarks" / "results" / "versions"
    versions.mkdir(parents=True)
    (versions / "index.json").write_text('{"count": 1}', encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_index_is_out_of_scope(tmp_path: Path) -> None:
    versions = tmp_path / "benchmarks" / "results" / "versions"
    versions.mkdir(parents=True)
    (versions / "index.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_index_that_is_not_an_object_is_out_of_scope(tmp_path: Path) -> None:
    versions = tmp_path / "benchmarks" / "results" / "versions"
    versions.mkdir(parents=True)
    (versions / "index.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_entry_without_a_version_is_skipped(tmp_path: Path) -> None:
    _index(tmp_path, [{"run_id": "222405"}, {"version": "v011"}], "v011", 1)
    assert arm(tmp_path) == []


def test_whitespace_padding_is_erased(tmp_path: Path) -> None:
    _index(tmp_path, [{"version": " v011 "}], " v011 ", 1)
    assert arm(tmp_path) == []


def test_each_missing_bundle_is_reported_separately(tmp_path: Path) -> None:
    _index(tmp_path, [{"version": "v010"}, {"version": "v011"}], "v011", 2)
    (tmp_path / "benchmarks" / "results" / "versions" / "v010").rmdir()
    (tmp_path / "benchmarks" / "results" / "versions" / "v011").rmdir()
    assert len(arm(tmp_path)) == 2


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_index_names_live_bundles_unbound(root)" in text
    assert "bad_version_index_names_live_bundles" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "the version index names a bundle the archive does not have" in text
