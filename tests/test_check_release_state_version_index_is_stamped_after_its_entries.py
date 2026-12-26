"""Tests for the version-index stamp arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _version_index_is_stamped_after_its_entries_unbound as arm  # noqa: E402


def _write(root: Path, doc) -> None:
    v = root / "benchmarks" / "results" / "versions"
    v.mkdir(parents=True, exist_ok=True)
    (v / "index.json").write_text(json.dumps(doc), encoding="utf-8")


def _doc(updated="2026-12-03T03:37:08+0800", entries=None):
    if entries is None:
        entries = [{"version": "v001", "created_at": "2026-12-03T03:37:06+0800"}]
    return {"updated_at": updated, "versions": entries}


def test_no_index_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_stamp_after_its_newest_entry_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _doc())
    assert arm(tmp_path) == []


def test_a_stamp_equal_to_its_newest_entry_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _doc(updated="2026-12-03T03:37:06+0800"))
    assert arm(tmp_path) == []


def test_a_stamp_before_its_newest_entry_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _doc(updated="2026-12-01T00:00:00+0800"))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v001" in rows[0]


def test_the_newest_entry_is_the_one_named(tmp_path: Path) -> None:
    _write(tmp_path, _doc(updated="2026-12-02T00:00:00+0800", entries=[
        {"version": "v001", "created_at": "2026-12-01T00:00:00+0800"},
        {"version": "v002", "created_at": "2026-12-03T00:00:00+0800"},
    ]))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_an_out_of_order_newest_entry_still_counts(tmp_path: Path) -> None:
    _write(tmp_path, _doc(updated="2026-12-02T00:00:00+0800", entries=[
        {"version": "v001", "created_at": "2026-12-03T00:00:00+0800"},
        {"version": "v002", "created_at": "2026-12-01T00:00:00+0800"},
    ]))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v001" in rows[0]


def test_utc_and_offset_stamps_are_compared_as_instants(tmp_path: Path) -> None:
    _write(tmp_path, _doc(updated="2026-12-02T16:00:00Z",
                          entries=[{"version": "v001", "created_at": "2026-12-02T23:00:00+0800"}]))
    assert arm(tmp_path) == []


def test_a_utc_stamp_behind_an_offset_entry_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _doc(updated="2026-12-02T14:00:00Z",
                          entries=[{"version": "v001", "created_at": "2026-12-02T23:00:00+0800"}]))
    assert len(arm(tmp_path)) == 1


def test_a_missing_stamp_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, {"versions": [{"version": "v001", "created_at": "2026-12-03T00:00:00+0800"}]})
    assert arm(tmp_path) == []


def test_a_naive_stamp_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, _doc(updated="2026-12-01T00:00:00"))
    assert arm(tmp_path) == []


def test_an_unparseable_stamp_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, _doc(updated="yesterday"))
    assert arm(tmp_path) == []


def test_entries_without_dates_are_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, _doc(updated="2026-12-01T00:00:00+0800",
                          entries=[{"version": "v001"}, {"version": "v002"}]))
    assert arm(tmp_path) == []


def test_an_empty_chain_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _doc(updated="2026-12-01T00:00:00+0800", entries=[]))
    assert arm(tmp_path) == []


def test_a_non_dict_entry_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, _doc(updated="2026-12-03T00:00:00+0800",
                          entries=["junk", {"version": "v002", "created_at": "2026-12-02T00:00:00+0800"}]))
    assert arm(tmp_path) == []


def test_an_unreadable_index_is_out_of_scope(tmp_path: Path) -> None:
    v = tmp_path / "benchmarks" / "results" / "versions"
    v.mkdir(parents=True)
    (v / "index.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_index_without_a_version_list_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, {"updated_at": "2026-12-01T00:00:00+0800", "latest": "v001"})
    assert arm(tmp_path) == []


def test_a_non_dict_index_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, ["junk"])
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_index_is_stamped_after_its_entries_unbound(root)" in text
    assert "bad_version_index_is_stamped_after_its_entries" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "the version index is stamped before the newest release it lists" in text
