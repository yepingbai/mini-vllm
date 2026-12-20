"""Tests for the version-bundle identity arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _version_bundle_names_itself_unbound as arm  # noqa: E402


def _bundle(root: Path, name: str, version=None, manifest: bool = True) -> None:
    d = root / "benchmarks" / "results" / "versions" / name
    d.mkdir(parents=True, exist_ok=True)
    if manifest:
        doc: dict = {}
        if version is not None:
            doc["version"] = version
        (d / "manifest.json").write_text(json.dumps(doc), encoding="utf-8")


def test_no_versions_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_bundle_naming_itself_is_silent(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", "v011")
    assert arm(tmp_path) == []


def test_a_bundle_naming_another_version_is_reported(tmp_path: Path) -> None:
    _bundle(tmp_path, "v012", "v011")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v012" in rows[0]
    assert "v011" in rows[0]


def test_a_bundle_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", manifest=False)
    assert arm(tmp_path) == []


def test_a_manifest_without_a_version_is_out_of_scope(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011")
    assert arm(tmp_path) == []


def test_an_unreadable_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", "v011")
    (tmp_path / "benchmarks" / "results" / "versions" / "v011" / "manifest.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_manifest_that_is_not_an_object_is_out_of_scope(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", "v011")
    (tmp_path / "benchmarks" / "results" / "versions" / "v011" / "manifest.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_string_version_is_out_of_scope(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", 11)
    assert arm(tmp_path) == []


def test_whitespace_padding_is_erased(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", "  v011 ")
    assert arm(tmp_path) == []


def test_a_plain_file_beside_the_bundles_is_skipped(tmp_path: Path) -> None:
    versions = tmp_path / "benchmarks" / "results" / "versions"
    versions.mkdir(parents=True)
    (versions / "index.json").write_text("{}", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_version_directory_is_skipped(tmp_path: Path) -> None:
    _bundle(tmp_path, "drafts", "v011")
    assert arm(tmp_path) == []


def test_each_offending_bundle_is_reported_separately(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", "v010")
    _bundle(tmp_path, "v012", "v011")
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert any("v011" in row for row in rows)
    assert any("v012" in row for row in rows)


def test_a_clean_bundle_does_not_hide_an_offending_one(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", "v011")
    _bundle(tmp_path, "v012", "v011")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v012" in rows[0]


def test_the_version_is_read_before_the_name(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", "V011")
    assert len(arm(tmp_path)) == 1


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_bundle_names_itself_unbound(root)" in text
    assert "bad_version_bundle_names_itself" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a version snapshot states a version other than its own" in text
