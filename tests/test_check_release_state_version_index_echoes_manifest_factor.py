"""Tests for the version index / manifest factor arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _version_index_echoes_manifest_factor_unbound as arm  # noqa: E402


def _pair(root: Path, version: str, indexed, stated, manifest: bool = True) -> None:
    versions = root / "benchmarks" / "results" / "versions"
    bundle = versions / version
    bundle.mkdir(parents=True, exist_ok=True)
    if manifest:
        doc: dict = {}
        if stated is not None:
            doc["perf_index"] = stated
        (bundle / "manifest.json").write_text(json.dumps(doc), encoding="utf-8")
    index = versions / "index.json"
    entries = []
    if index.is_file():
        entries = json.loads(index.read_text()).get("versions", [])
    entry: dict = {"version": version}
    if indexed is not None:
        entry["perf_index"] = indexed
    entries.append(entry)
    index.write_text(json.dumps({"versions": entries}), encoding="utf-8")


def test_no_index_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_equal_factors_are_silent(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", 1.02917, 1.02917)
    assert arm(tmp_path) == []


def test_different_factors_are_reported(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", 1.02917, 1.09691)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v011" in rows[0]


def test_a_bundle_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", 1.05, 1.05, manifest=False)
    assert arm(tmp_path) == []


def test_a_missing_factor_on_the_entry_is_out_of_scope(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", None, 1.05)
    assert arm(tmp_path) == []


def test_a_missing_factor_in_the_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", 1.05, None)
    assert arm(tmp_path) == []


def test_a_string_factor_is_out_of_scope(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", "1.05", 1.05)
    assert arm(tmp_path) == []


def test_a_boolean_factor_is_out_of_scope(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", True, 1.0)
    assert arm(tmp_path) == []


def test_an_integer_and_float_of_one_value_agree(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", 1, 1.0)
    assert arm(tmp_path) == []


def test_a_tiny_difference_below_tolerance_is_silent(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", 1.0500000000001, 1.05)
    assert arm(tmp_path) == []


def test_an_entry_without_a_version_is_skipped(tmp_path: Path) -> None:
    versions = tmp_path / "benchmarks" / "results" / "versions"
    versions.mkdir(parents=True)
    (versions / "index.json").write_text(json.dumps({"versions": [{"perf_index": 1.05}]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", 1.05, 1.05)
    (tmp_path / "benchmarks" / "results" / "versions" / "v011" / "manifest.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_disagreeing_version_is_reported_separately(tmp_path: Path) -> None:
    _pair(tmp_path, "v010", 1.01, 1.02)
    _pair(tmp_path, "v011", 1.05, 1.06)
    assert len(arm(tmp_path)) == 2


def test_a_clean_version_does_not_hide_an_offending_one(tmp_path: Path) -> None:
    _pair(tmp_path, "v010", 1.01, 1.01)
    _pair(tmp_path, "v011", 1.05, 1.06)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v011" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_index_echoes_manifest_factor_unbound(root)" in text
    assert "bad_version_index_echoes_manifest_factor" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "the version index quotes a factor its bundle did not measure" in text
