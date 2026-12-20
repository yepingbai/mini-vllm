"""Tests for the dashboard version-table echo arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _dashboard_versions_echo_the_index_unbound as arm  # noqa: E402


def _write(root: Path, dash_rows, index_rows) -> None:
    d = root / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True, exist_ok=True)
    (d / "dashboard.json").write_text(json.dumps({"versions": dash_rows}), encoding="utf-8")
    v = root / "benchmarks" / "results" / "versions"
    v.mkdir(parents=True, exist_ok=True)
    (v / "index.json").write_text(json.dumps({"versions": index_rows}), encoding="utf-8")


def _row(name="v010", run="r1", factor=1.1, cumulative=1.1):
    return {"version": name, "run_id": run, "perf_index": factor, "cumulative": cumulative}


def test_no_dashboard_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_matching_table_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_row()], [_row()])
    assert arm(tmp_path) == []


def test_a_factor_that_differs_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_row(factor=1.09)], [_row(factor=1.1)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v010" in rows[0]


def test_a_cumulative_that_differs_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_row(cumulative=2.0)], [_row(cumulative=2.1)])
    assert len(arm(tmp_path)) == 1


def test_a_run_id_that_differs_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_row(run="rX")], [_row(run="r1")])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "run_id" in rows[0]


def test_a_row_for_an_unlisted_version_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_row(name="v099")], [_row()])
    assert arm(tmp_path) == []


def test_a_row_without_a_version_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [{"run_id": "r1"}], [_row()])
    assert arm(tmp_path) == []


def test_a_non_dict_row_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, ["junk"], [_row()])
    assert arm(tmp_path) == []


def test_a_missing_value_in_the_dashboard_row_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [{"version": "v010"}], [_row()])
    assert arm(tmp_path) == []


def test_a_string_factor_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_row(factor="1.09")], [_row(factor=1.1)])
    assert arm(tmp_path) == []


def test_an_unreadable_dashboard_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True)
    (d / "dashboard.json").write_text("{", encoding="utf-8")
    v = tmp_path / "benchmarks" / "results" / "versions"
    v.mkdir(parents=True)
    (v / "index.json").write_text(json.dumps({"versions": [_row()]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_dashboard_without_a_table_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [], [_row()])
    assert arm(tmp_path) == []


def test_a_missing_index_is_silent(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True)
    (d / "dashboard.json").write_text(json.dumps({"versions": [_row()]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_differing_row_is_reported(tmp_path: Path) -> None:
    _write(
        tmp_path,
        [_row(name="v010", factor=1.0), _row(name="v011", run="bad")],
        [_row(name="v010"), _row(name="v011")],
    )
    assert len(arm(tmp_path)) == 2


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_dashboard_versions_echo_the_index_unbound(root)" in text
    assert "bad_dashboard_versions_echo_the_index" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "the dashboard's version table does not echo the version index" in text
