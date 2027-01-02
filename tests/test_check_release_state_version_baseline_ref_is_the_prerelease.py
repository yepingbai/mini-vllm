"""Tests for the version baseline-ref arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _version_baseline_ref_is_the_prerelease_unbound as arm  # noqa: E402


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "versions" / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "manifest.json").write_text(json.dumps(doc), encoding="utf-8")


def test_no_bundles_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_prerelease_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "baseline_ref": "prerelease"})
    assert arm(tmp_path) == []


def test_main_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "baseline_ref": "main"})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "main" in rows[0]
    assert "v001" in rows[0]


def test_another_ref_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "baseline_ref": "refs/heads/prerelease"})
    assert len(arm(tmp_path)) == 1


def test_each_bad_bundle_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "baseline_ref": "main"})
    _write(tmp_path, "v002", {"version": "v002", "baseline_ref": "dev"})
    assert len(arm(tmp_path)) == 2


def test_a_missing_field_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001"})
    assert arm(tmp_path) == []


def test_a_non_string_field_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "baseline_ref": 3})
    assert arm(tmp_path) == []


def test_an_empty_field_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "baseline_ref": "   "})
    assert arm(tmp_path) == []


def test_surrounding_space_is_tolerated(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "baseline_ref": " prerelease "})
    assert arm(tmp_path) == []


def test_a_non_dict_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "v001", ["junk"])
    assert arm(tmp_path) == []


def test_an_unreadable_manifest_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v001"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_directory_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v001"
    d.mkdir(parents=True)
    (d / "README.md").write_text("x", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_bundle_without_a_label_falls_back_to_its_directory(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"baseline_ref": "main"})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v001" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_baseline_ref_is_the_prerelease_unbound(root)" in text
    assert "bad_version_baseline_ref_is_the_prerelease" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a version bundle declares a baseline on another ref" in text
