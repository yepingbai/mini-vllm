"""Tests for the trend-point rounding arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_trend_points_are_rounds_the_ledger_agrees_with_unbound as arm,
)


def _point(run_id: str = "010101", decision: str = "accepted", perf_index=1.05) -> dict:
    return {
        "n": 1,
        "run_id": run_id,
        "decision": decision,
        "perf_index": perf_index,
        "cumulative": 1.05,
    }


def _write(root: Path, points, row: dict | None = None, bundle: str = "v001") -> None:
    d = root / "benchmarks" / "results" / "versions" / bundle
    d.mkdir(parents=True, exist_ok=True)
    (d / "trend.json").write_text(json.dumps({"points": points}), encoding="utf-8")
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    payload = {"run_id": "010101", "decision": "accepted", "perf_index": 1.05}
    if row is not None:
        payload.update(row)
    (ledger / f"{payload['run_id']}.json").write_text(json.dumps(payload), encoding="utf-8")


def test_no_versions_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_point_its_row_agrees_with_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_point()])
    assert arm(tmp_path) == []


def test_two_agreeing_points_are_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_point(), _point()])
    assert arm(tmp_path) == []


def test_a_point_without_a_row_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_point(run_id="010199")])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010199" in rows[0]


def test_a_point_whose_decision_differs_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_point(decision="accepted")], row={"decision": "rejected"})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "decision" in rows[0] or "decided" in rows[0]


def test_a_point_whose_index_differs_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_point(perf_index=1.05)], row={"perf_index": 1.02})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "index" in rows[0]


def test_both_disagreements_are_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_point(decision="accepted", perf_index=1.05)],
           row={"decision": "rejected", "perf_index": 1.02})
    assert len(arm(tmp_path)) == 2


def test_a_dated_run_id_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_point(run_id="20261130-004831")], row={"run_id": "010101"})
    assert arm(tmp_path) == []


def test_a_non_numeric_run_id_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_point(run_id="not-a-run")])
    assert arm(tmp_path) == []


def test_a_five_digit_run_id_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_point(run_id="01010")])
    assert arm(tmp_path) == []


def test_a_trend_without_points_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v002"
    d.mkdir(parents=True)
    (d / "trend.json").write_text(json.dumps({"gate": 1.03}), encoding="utf-8")
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_missing_ledger_directory_is_silent(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v003"
    d.mkdir(parents=True)
    (d / "trend.json").write_text(json.dumps({"points": [_point()]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_trend_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v004"
    d.mkdir(parents=True)
    (d / "trend.json").write_text("not json", encoding="utf-8")
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_each_bundle_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, [_point()], bundle="v001")
    _write(tmp_path, [_point(run_id="010198")], bundle="v002")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_trend_points_are_rounds_the_ledger_agrees_with_unbound(root)" in text
    assert "bad_version_trend_points_are_rounds_the_ledger_agrees_with" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a bundle plots a point its ledger row does not agree with" in text
