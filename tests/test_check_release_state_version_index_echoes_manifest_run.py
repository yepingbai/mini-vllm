"""Tests for the version index / manifest run-id arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _version_index_echoes_manifest_run_unbound as arm  # noqa: E402


def _pair(root: Path, version: str, indexed, stated, manifest: bool = True) -> None:
    versions = root / "benchmarks" / "results" / "versions"
    bundle = versions / version
    bundle.mkdir(parents=True, exist_ok=True)
    if manifest:
        doc: dict = {}
        if stated is not None:
            doc["run_id"] = stated
        (bundle / "manifest.json").write_text(json.dumps(doc), encoding="utf-8")
    index = versions / "index.json"
    entries = []
    if index.is_file():
        entries = json.loads(index.read_text()).get("versions", [])
    entry: dict = {"version": version}
    if indexed is not None:
        entry["run_id"] = indexed
    entries.append(entry)
    index.write_text(json.dumps({"versions": entries}), encoding="utf-8")


def test_no_index_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_agreeing_run_ids_are_silent(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", "224030", "224030")
    assert arm(tmp_path) == []


def test_disagreeing_run_ids_are_reported(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", "224030", "222405")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "224030" in rows[0]
    assert "222405" in rows[0]


def test_a_bundle_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", "224030", "224030", manifest=False)
    assert arm(tmp_path) == []


def test_an_entry_without_a_run_id_is_out_of_scope(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", None, "224030")
    assert arm(tmp_path) == []


def test_a_manifest_without_a_run_id_is_out_of_scope(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", "224030", None)
    assert arm(tmp_path) == []


def test_an_empty_run_id_is_out_of_scope(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", "  ", "224030")
    assert arm(tmp_path) == []


def test_a_non_string_run_id_is_out_of_scope(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", 224030, "224030")
    assert arm(tmp_path) == []


def test_an_unreadable_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", "224030", "224030")
    (tmp_path / "benchmarks" / "results" / "versions" / "v011" / "manifest.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_entry_without_a_version_is_skipped(tmp_path: Path) -> None:
    versions = tmp_path / "benchmarks" / "results" / "versions"
    versions.mkdir(parents=True)
    (versions / "index.json").write_text(json.dumps({"versions": [{"run_id": "224030"}]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_whitespace_padding_is_erased(tmp_path: Path) -> None:
    _pair(tmp_path, "v011", " 224030 ", "224030  ")
    assert arm(tmp_path) == []


def test_an_index_without_a_version_list_is_out_of_scope(tmp_path: Path) -> None:
    versions = tmp_path / "benchmarks" / "results" / "versions"
    versions.mkdir(parents=True)
    (versions / "index.json").write_text("{}", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_disagreeing_version_is_reported_separately(tmp_path: Path) -> None:
    _pair(tmp_path, "v010", "010101", "010102")
    _pair(tmp_path, "v011", "224030", "222405")
    assert len(arm(tmp_path)) == 2


def test_a_clean_version_does_not_hide_an_offending_one(tmp_path: Path) -> None:
    _pair(tmp_path, "v010", "010101", "010101")
    _pair(tmp_path, "v011", "224030", "222405")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v011" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_index_echoes_manifest_run_unbound(root)" in text
    assert "bad_version_index_echoes_manifest_run" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a version is credited to a different round than its bundle names" in text
