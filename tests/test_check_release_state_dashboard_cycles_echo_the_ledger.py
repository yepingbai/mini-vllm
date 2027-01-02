"""Tests for the dashboard trend-series arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _dashboard_cycles_echo_the_ledger_unbound as arm  # noqa: E402


def _write(root: Path, points, rows: dict[str, dict]) -> None:
    d = root / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True, exist_ok=True)
    (d / "dashboard.json").write_text(json.dumps({"cycles": points}), encoding="utf-8")
    led = root / "benchmarks" / "ledger"
    led.mkdir(parents=True, exist_ok=True)
    for name, row in rows.items():
        (led / f"{name}.json").write_text(json.dumps(row), encoding="utf-8")


def _point(name="010501", created="2026-12-21T01:11:01+0800", decision="rejected"):
    return {"n": 1, "run_id": name, "created_at": created, "decision": decision}


def _row(created="2026-12-21T01:11:01+0800", decision="rejected"):
    return {"run_id": "010501", "created_at": created, "decision": decision}


def test_no_dashboard_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_matching_point_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_point()], {"010501": _row()})
    assert arm(tmp_path) == []


def test_a_point_without_a_row_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_point(name="ghost")], {})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "ghost" in rows[0]


def test_a_timestamp_that_differs_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_point(created="2026-12-20T00:00:00+0800")], {"010501": _row()})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "created_at" in rows[0]


def test_a_decision_that_differs_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_point(decision="accepted")], {"010501": _row()})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "decision" in rows[0]


def test_both_fields_are_reported_separately(tmp_path: Path) -> None:
    _write(tmp_path, [_point(created="x", decision="accepted")], {"010501": _row()})
    assert len(arm(tmp_path)) == 2


def test_a_point_without_a_run_id_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [{"n": 1, "decision": "rejected"}], {})
    assert arm(tmp_path) == []


def test_a_non_dict_point_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, ["junk"], {})
    assert arm(tmp_path) == []


def test_a_missing_decision_in_the_point_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [{"run_id": "010501", "created_at": "x"}], {"010501": _row(created="x")})
    assert arm(tmp_path) == []


def test_an_unreadable_row_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_point()], {"010501": _row()})
    (tmp_path / "benchmarks" / "ledger" / "010501.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_dashboard_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True)
    (d / "dashboard.json").write_text("{", encoding="utf-8")
    led = tmp_path / "benchmarks" / "ledger"
    led.mkdir(parents=True)
    (led / "010501.json").write_text(json.dumps(_row()), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_dashboard_without_a_series_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True)
    (d / "dashboard.json").write_text(json.dumps({"summary": {}}), encoding="utf-8")
    led = tmp_path / "benchmarks" / "ledger"
    led.mkdir(parents=True)
    (led / "010501.json").write_text(json.dumps(_row()), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_ledger_directory_is_silent(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True)
    (d / "dashboard.json").write_text(json.dumps({"cycles": [_point()]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_empty_series_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [], {})
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_dashboard_cycles_echo_the_ledger_unbound(root)" in text
    assert "bad_dashboard_cycles_echo_the_ledger" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a point on the dashboard's trend series disagrees with the ledger row it names" in text
