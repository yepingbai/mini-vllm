"""Tests for the version-chain date arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _version_index_chain_is_dated_in_rank_order_unbound as arm  # noqa: E402


def _write(root: Path, entries) -> None:
    v = root / "benchmarks" / "results" / "versions"
    v.mkdir(parents=True, exist_ok=True)
    (v / "index.json").write_text(json.dumps({"versions": entries}), encoding="utf-8")


def _entry(label="v001", created="2026-12-01T00:00:00+0800"):
    return {"version": label, "created_at": created}


def test_no_index_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_rising_chain_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [
        _entry("v001", "2026-12-01T00:00:00+0800"),
        _entry("v002", "2026-12-02T00:00:00+0800"),
        _entry("v003", "2026-12-03T00:00:00+0800"),
    ])
    assert arm(tmp_path) == []


def test_equal_stamps_are_silent(tmp_path: Path) -> None:
    _write(tmp_path, [
        _entry("v001", "2026-12-01T00:00:00+0800"),
        _entry("v002", "2026-12-01T00:00:00+0800"),
    ])
    assert arm(tmp_path) == []


def test_a_back_dated_entry_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [
        _entry("v001", "2026-12-02T00:00:00+0800"),
        _entry("v002", "2026-12-01T00:00:00+0800"),
    ])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]
    assert "v001" in rows[0]


def test_each_back_dated_entry_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [
        _entry("v001", "2026-12-03T00:00:00+0800"),
        _entry("v002", "2026-12-02T00:00:00+0800"),
        _entry("v003", "2026-12-01T00:00:00+0800"),
    ])
    assert len(arm(tmp_path)) == 2


def test_utc_and_offset_stamps_are_compared_as_instants(tmp_path: Path) -> None:
    _write(tmp_path, [
        _entry("v001", "2026-12-01T23:00:00+0800"),
        _entry("v002", "2026-12-01T16:00:00Z"),
    ])
    assert arm(tmp_path) == []


def test_utc_stamp_behind_an_offset_stamp_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [
        _entry("v001", "2026-12-01T23:00:00+0800"),
        _entry("v002", "2026-12-01T14:00:00Z"),
    ])
    assert len(arm(tmp_path)) == 1


def test_an_empty_chain_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [])
    assert arm(tmp_path) == []


def test_a_missing_date_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [
        _entry("v001", "2026-12-02T00:00:00+0800"),
        {"version": "v002"},
        _entry("v003", "2026-12-01T00:00:00+0800"),
    ])
    assert len(arm(tmp_path)) == 1


def test_a_naive_stamp_cannot_be_placed(tmp_path: Path) -> None:
    _write(tmp_path, [
        _entry("v001", "2026-12-02T00:00:00"),
        _entry("v002", "2026-12-01T00:00:00+0800"),
    ])
    assert arm(tmp_path) == []


def test_an_unparseable_stamp_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [
        _entry("v001", "yesterday"),
        _entry("v002", "2026-12-01T00:00:00+0800"),
    ])
    assert arm(tmp_path) == []


def test_a_non_dict_entry_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, ["junk", _entry("v002", "2026-12-01T00:00:00+0800")])
    assert arm(tmp_path) == []


def test_an_unreadable_index_is_out_of_scope(tmp_path: Path) -> None:
    v = tmp_path / "benchmarks" / "results" / "versions"
    v.mkdir(parents=True)
    (v / "index.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_index_without_a_version_list_is_out_of_scope(tmp_path: Path) -> None:
    v = tmp_path / "benchmarks" / "results" / "versions"
    v.mkdir(parents=True)
    (v / "index.json").write_text(json.dumps({"latest": "v011"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_entry_without_a_label_still_names_its_slot(tmp_path: Path) -> None:
    _write(tmp_path, [
        {"created_at": "2026-12-02T00:00:00+0800"},
        {"created_at": "2026-12-01T00:00:00+0800"},
    ])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "entry 2" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_index_chain_is_dated_in_rank_order_unbound(root)" in text
    assert "bad_version_index_chain_is_dated_in_rank_order" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a version index entry is dated before the release it lands after" in text
