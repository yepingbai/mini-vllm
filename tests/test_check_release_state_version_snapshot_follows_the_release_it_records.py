"""Tests for the version snapshot-stamp arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _version_snapshot_follows_the_release_it_records_unbound as arm  # noqa: E402


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "versions" / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "manifest.json").write_text(json.dumps(doc), encoding="utf-8")


def _manifest(label="v001", created="2026-12-03T03:37:06+0800",
              snapshot="2026-12-03T03:37:08+0800"):
    return {"version": label, "created_at": created, "snapshot_at": snapshot}


def test_no_bundles_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_snapshot_after_the_release_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "v001", _manifest())
    assert arm(tmp_path) == []


def test_a_snapshot_equal_to_the_release_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "v001", _manifest(snapshot="2026-12-03T03:37:06+0800"))
    assert arm(tmp_path) == []


def test_a_snapshot_before_the_release_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "v001", _manifest(snapshot="2026-12-01T00:00:00+0800"))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v001" in rows[0]


def test_each_bad_bundle_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "v001", _manifest("v001", snapshot="2026-11-01T00:00:00+0800"))
    _write(tmp_path, "v002", _manifest("v002", snapshot="2026-11-02T00:00:00+0800"))
    assert len(arm(tmp_path)) == 2


def test_utc_and_offset_stamps_are_compared_as_instants(tmp_path: Path) -> None:
    _write(tmp_path, "v001", _manifest(created="2026-12-02T23:00:00+0800",
                                       snapshot="2026-12-02T16:00:00Z"))
    assert arm(tmp_path) == []


def test_a_utc_snapshot_behind_an_offset_release_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "v001", _manifest(created="2026-12-02T23:00:00+0800",
                                       snapshot="2026-12-02T14:00:00Z"))
    assert len(arm(tmp_path)) == 1


def test_a_missing_snapshot_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "created_at": "2026-12-03T00:00:00+0800"})
    assert arm(tmp_path) == []


def test_a_missing_created_stamp_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"version": "v001", "snapshot_at": "2026-12-03T00:00:00+0800"})
    assert arm(tmp_path) == []


def test_a_naive_snapshot_cannot_be_placed(tmp_path: Path) -> None:
    _write(tmp_path, "v001", _manifest(snapshot="2026-12-01T00:00:00"))
    assert arm(tmp_path) == []


def test_an_unparseable_snapshot_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "v001", _manifest(snapshot="later"))
    assert arm(tmp_path) == []


def test_a_bundle_without_a_label_falls_back_to_its_directory(tmp_path: Path) -> None:
    _write(tmp_path, "v001", {"created_at": "2026-12-03T00:00:00+0800",
                              "snapshot_at": "2026-12-01T00:00:00+0800"})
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


def test_a_directory_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v001"
    d.mkdir(parents=True)
    (d / "README.md").write_text("x", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_snapshot_follows_the_release_it_records_unbound(root)" in text
    assert "bad_version_snapshot_follows_the_release_it_records" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a version bundle is snapshotted before the release it records" in text
