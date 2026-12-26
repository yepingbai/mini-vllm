"""Tests for the version-date arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _version_index_echoes_the_row_timestamp_unbound as arm  # noqa: E402


def _write(root: Path, entries, rows: dict[str, dict]) -> None:
    v = root / "benchmarks" / "results" / "versions"
    v.mkdir(parents=True, exist_ok=True)
    (v / "index.json").write_text(json.dumps({"versions": entries}), encoding="utf-8")
    led = root / "benchmarks" / "ledger"
    led.mkdir(parents=True, exist_ok=True)
    for name, row in rows.items():
        (led / f"{name}.json").write_text(json.dumps(row), encoding="utf-8")


def _entry(name="v011", run="033005", created="2026-12-03T03:37:06+0800"):
    return {"version": name, "run_id": run, "created_at": created}


def test_no_index_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_matching_date_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_entry()], {"033005": {"run_id": "033005", "created_at": "2026-12-03T03:37:06+0800"}})
    assert arm(tmp_path) == []


def test_a_date_that_differs_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_entry(created="2026-12-01T00:00:00+0800")],
           {"033005": {"run_id": "033005", "created_at": "2026-12-03T03:37:06+0800"}})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v011" in rows[0]


def test_each_mismatched_version_is_reported(tmp_path: Path) -> None:
    _write(tmp_path,
           [_entry(name="v010", run="a", created="x"), _entry(name="v011", run="b", created="y")],
           {"a": {"created_at": "1"}, "b": {"created_at": "2"}})
    assert len(arm(tmp_path)) == 2


def test_an_entry_without_a_run_id_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [{"version": "v011", "created_at": "x"}], {})
    assert arm(tmp_path) == []


def test_an_entry_without_a_date_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [{"version": "v011", "run_id": "033005"}], {"033005": {"created_at": "x"}})
    assert arm(tmp_path) == []


def test_a_run_without_a_row_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_entry()], {})
    assert arm(tmp_path) == []


def test_a_row_without_a_date_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_entry()], {"033005": {"run_id": "033005"}})
    assert arm(tmp_path) == []


def test_a_non_dict_entry_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, ["junk"], {})
    assert arm(tmp_path) == []


def test_an_unreadable_row_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_entry()], {})
    (tmp_path / "benchmarks" / "ledger" / "033005.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_index_is_out_of_scope(tmp_path: Path) -> None:
    v = tmp_path / "benchmarks" / "results" / "versions"
    v.mkdir(parents=True)
    (v / "index.json").write_text("{", encoding="utf-8")
    led = tmp_path / "benchmarks" / "ledger"
    led.mkdir(parents=True)
    (led / "033005.json").write_text(json.dumps({"created_at": "x"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_index_without_a_version_list_is_out_of_scope(tmp_path: Path) -> None:
    v = tmp_path / "benchmarks" / "results" / "versions"
    v.mkdir(parents=True)
    (v / "index.json").write_text(json.dumps({"latest": "v011"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_ledger_directory_is_silent(tmp_path: Path) -> None:
    v = tmp_path / "benchmarks" / "results" / "versions"
    v.mkdir(parents=True)
    (v / "index.json").write_text(json.dumps({"versions": [_entry()]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_empty_version_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [], {})
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_index_echoes_the_row_timestamp_unbound(root)" in text
    assert "bad_version_index_echoes_the_row_timestamp" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a version is dated differently in the index than in its ledger row" in text
