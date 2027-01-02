"""Tests for the cumulative-factor arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _version_index_cumulative_is_the_product_unbound as arm  # noqa: E402


def _index(root: Path, rows) -> None:
    d = root / "benchmarks" / "results" / "versions"
    d.mkdir(parents=True, exist_ok=True)
    entries = []
    for row in rows:
        entry: dict = {}
        if row[0] is not None:
            entry["version"] = row[0]
        if row[1] is not None:
            entry["perf_index"] = row[1]
        if row[2] is not None:
            entry["cumulative"] = row[2]
        entries.append(entry)
    (d / "index.json").write_text(json.dumps({"versions": entries}), encoding="utf-8")


def test_no_index_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_correct_product_is_silent(tmp_path: Path) -> None:
    _index(tmp_path, [("v010", 1.1, 1.1), ("v011", 1.2, 1.32)])
    assert arm(tmp_path) == []


def test_a_wrong_cumulative_is_reported(tmp_path: Path) -> None:
    _index(tmp_path, [("v010", 1.1, 1.1), ("v011", 1.2, 1.30)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v011" in rows[0]


def test_a_first_row_that_does_not_match_its_factor_is_reported(tmp_path: Path) -> None:
    _index(tmp_path, [("v001", 1.1, 1.2)])
    assert len(arm(tmp_path)) == 1


def test_a_missing_cumulative_is_out_of_scope(tmp_path: Path) -> None:
    _index(tmp_path, [("v010", 1.1, 1.1), ("v011", 1.2, None)])
    assert arm(tmp_path) == []


def test_a_missing_factor_is_out_of_scope(tmp_path: Path) -> None:
    _index(tmp_path, [("v010", 1.1, 1.1), ("v011", None, 1.32)])
    assert arm(tmp_path) == []


def test_a_string_factor_is_out_of_scope(tmp_path: Path) -> None:
    _index(tmp_path, [("v010", "1.1", 1.1)])
    assert arm(tmp_path) == []


def test_a_boolean_factor_is_out_of_scope(tmp_path: Path) -> None:
    _index(tmp_path, [("v010", True, 1.0)])
    assert arm(tmp_path) == []


def test_a_running_product_skips_the_rows_it_cannot_read(tmp_path: Path) -> None:
    _index(tmp_path, [("v010", 1.1, 1.1), ("v011", None, None), ("v012", 1.2, 1.32)])
    assert arm(tmp_path) == []


def test_an_empty_list_is_silent(tmp_path: Path) -> None:
    _index(tmp_path, [])
    assert arm(tmp_path) == []


def test_an_unreadable_index_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions"
    d.mkdir(parents=True)
    (d / "index.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_index_without_a_list_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions"
    d.mkdir(parents=True)
    (d / "index.json").write_text("{}", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tiny_rounding_difference_is_silent(tmp_path: Path) -> None:
    _index(tmp_path, [("v010", 1.1, 1.1), ("v011", 1.2, 1.3200000000001)])
    assert arm(tmp_path) == []


def test_each_wrong_row_is_reported_separately(tmp_path: Path) -> None:
    _index(tmp_path, [("v010", 1.1, 1.0), ("v011", 1.2, 1.0)])
    assert len(arm(tmp_path)) == 2


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_index_cumulative_is_the_product_unbound(root)" in text
    assert "bad_version_index_cumulative_is_the_product" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a version's cumulative factor is not the product of the factors before it" in text
