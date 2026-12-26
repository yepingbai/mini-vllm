"""Tests for the version bundle file-list arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _version_bundle_lists_only_files_it_holds_unbound as arm  # noqa: E402


def _write(root: Path, name: str, doc, present=("manifest.json",)) -> None:
    d = root / "benchmarks" / "results" / "versions" / name
    d.mkdir(parents=True, exist_ok=True)
    for item in present:
        target = d / item
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x", encoding="utf-8")
    (d / "manifest.json").write_text(json.dumps(doc), encoding="utf-8")


def test_no_bundles_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_listed_file_that_exists_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "files": ["manifest.json", "metrics.csv"]},
           present=("manifest.json", "metrics.csv"))
    assert arm(tmp_path) == []


def test_a_listed_file_that_is_missing_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "files": ["manifest.json", "trend.json"]})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "trend.json" in rows[0]
    assert "v001" in rows[0]


def test_each_missing_file_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "files": ["a.csv", "b.csv"]})
    assert len(arm(tmp_path)) == 2


def test_a_missing_file_in_one_of_two_bundles_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "files": ["manifest.json"]})
    _write(tmp_path, "v002", {"version": "v002", "files": ["nope.csv"]})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_a_nested_path_is_resolved_inside_the_bundle(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "files": ["figs/trend.png"]},
           present=("manifest.json", "figs/trend.png"))
    assert arm(tmp_path) == []


def test_a_nested_path_that_is_missing_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "files": ["figs/absent.png"]})
    assert len(arm(tmp_path)) == 1


def test_an_empty_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "files": []})
    assert arm(tmp_path) == []


def test_a_missing_list_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001"})
    assert arm(tmp_path) == []


def test_a_non_list_field_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "files": "manifest.json"})
    assert arm(tmp_path) == []


def test_non_string_entries_are_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "files": [1, None, True]})
    assert arm(tmp_path) == []


def test_an_empty_entry_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "files": ["", "   "]})
    assert arm(tmp_path) == []


def test_a_bundle_without_a_label_falls_back_to_its_directory(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"files": ["absent.csv"]})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v001" in rows[0]


def test_a_non_dict_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "v001", ["junk"])
    assert arm(tmp_path) == []


def test_an_unreadable_manifest_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v001"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_bundle_lists_only_files_it_holds_unbound(root)" in text
    assert "bad_version_bundle_lists_only_files_it_holds" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a version bundle lists a file it does not hold" in text
