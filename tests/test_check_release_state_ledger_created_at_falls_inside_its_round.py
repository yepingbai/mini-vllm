"""Tests for the ledger created_at falls inside its round arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _ledger_created_at_falls_inside_its_round_unbound as arm  # noqa: E402


def _row(root: Path, name: str, payload) -> None:
    folder = root / "benchmarks" / "ledger"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_ledger_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_row_without_a_stamp_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "100609", {"run_id": "100609"})
    assert arm(tmp_path) == []


def test_a_row_without_a_run_id_falls_back_to_its_file_name(tmp_path: Path) -> None:
    _row(tmp_path, "100609", {"created_at": "2026-12-22T10:09:00+08:00"})
    assert arm(tmp_path) == []


def test_a_retry_id_is_read_by_its_base_round(tmp_path: Path) -> None:
    _row(tmp_path, "012003-r2", {"run_id": "012003-r2", "created_at": "2026-12-22T01:45:00+08:00"})
    assert arm(tmp_path) == []


def test_a_row_stamped_inside_the_window_is_silent(tmp_path: Path) -> None:
    _row(tmp_path, "100609", {"run_id": "100609", "created_at": "2026-12-22T10:23:53+08:00"})
    assert arm(tmp_path) == []


def test_the_compact_offset_spelling_is_read(tmp_path: Path) -> None:
    _row(tmp_path, "100609", {"run_id": "100609", "created_at": "2026-12-22T10:23:53+0800"})
    assert arm(tmp_path) == []


def test_a_zulu_stamp_is_read(tmp_path: Path) -> None:
    _row(tmp_path, "100609", {"run_id": "100609", "created_at": "2026-12-22T02:23:53Z"})
    assert arm(tmp_path) == []


def test_a_row_stamped_hours_later_is_reported(tmp_path: Path) -> None:
    _row(tmp_path, "100609", {"run_id": "100609", "created_at": "2026-12-22T23:30:00+08:00"})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "100609" in bad[0]


def test_a_row_stamped_before_its_round_is_reported(tmp_path: Path) -> None:
    _row(tmp_path, "160133", {"run_id": "160133", "created_at": "2026-12-21T15:37:10+08:00"})
    _row(tmp_path, "101010", {"run_id": "101010", "created_at": "2026-12-22T08:00:00+08:00"})
    assert len(arm(tmp_path)) == 1


def test_a_stamp_that_will_not_parse_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "100609", {"run_id": "100609", "created_at": "not a time"})
    assert arm(tmp_path) == []


def test_a_short_run_id_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "1006", {"run_id": "1006", "created_at": "2026-12-22T23:30:00+08:00"})
    assert arm(tmp_path) == []


def test_a_list_shaped_row_is_ignored(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "ledger"
    folder.mkdir(parents=True)
    (folder / "100609.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_grandfathered_backfills_stay_silent(tmp_path: Path) -> None:
    for run in ("160133", "162206", "163340"):
        _row(tmp_path, run, {"run_id": run, "created_at": "2026-12-21T15:37:10+08:00"})
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_ledger_created_at_falls_inside_its_round_unbound(root)" in text
    assert "bad_ledger_created_at_falls_inside_its_round" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a ledger row is stamped outside the window its round id opens" in text
