"""Tests for the suite-restatement arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _round_restates_the_suite_its_artifact_records_unbound as arm,
)


def _write(
    root: Path,
    run_id: str = "010101",
    suite: dict | None = None,
    report: dict | None | str = None,
) -> None:
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    artifact = "benchmarks/results/gates/010101/pytest.json"
    payload = {
        "run_id": run_id,
        "test_suite": {
            "artifact": artifact,
            "passed": 10,
            "failed": 0,
            "errors": 0,
            "skipped": 0,
        },
    }
    if suite is not None:
        payload["test_suite"].update(suite)
    (ledger / f"{run_id}.json").write_text(json.dumps(payload), encoding="utf-8")
    target = root / artifact
    target.parent.mkdir(parents=True, exist_ok=True)
    if report == "missing":
        return
    if report is None:
        report = {"passed": 10, "failed": 0, "errors": 0, "skipped": 0}
    if isinstance(report, str):
        target.write_text(report, encoding="utf-8")
    else:
        target.write_text(json.dumps(report), encoding="utf-8")


def test_no_ledger_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_agreeing_counts_are_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_passed_count_the_report_contradicts_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, suite={"passed": 2493}, report={"passed": 2582})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "passed=2493" in rows[0] and "passed=2582" in rows[0]


def test_a_failed_count_the_report_contradicts_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, suite={"failed": 3}, report={"passed": 10, "failed": 0})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "failed" in rows[0]


def test_a_skipped_count_the_report_contradicts_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, suite={"skipped": 4}, report={"passed": 10, "skipped": 0})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "skipped" in rows[0]


def test_an_errors_count_the_report_contradicts_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, suite={"errors": 2}, report={"passed": 10, "errors": 0})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "errors" in rows[0]


def test_a_report_that_is_not_on_disk_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, suite={"passed": 2493}, report="missing")
    assert arm(tmp_path) == []


def test_a_report_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, suite={"passed": 2493}, report="not json at all")
    assert arm(tmp_path) == []


def test_a_report_without_passed_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, suite={"passed": 2493}, report={"failed": 0})
    assert arm(tmp_path) == []


def test_a_row_without_a_suite_is_out_of_scope(tmp_path: Path) -> None:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "010102.json").write_text(json.dumps({"run_id": "010102"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_row_without_an_artifact_is_out_of_scope(tmp_path: Path) -> None:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "010103.json").write_text(
        json.dumps({"test_suite": {"passed": 1, "failed": 0}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_count_that_is_not_an_integer_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, suite={"passed": None}, report={"passed": 0})
    assert arm(tmp_path) == []


def test_each_contradicting_row_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, run_id="010104", suite={"passed": 1}, report={"passed": 2})
    second = tmp_path / "benchmarks" / "ledger" / "010105.json"
    payload = json.loads((tmp_path / "benchmarks/ledger/010104.json").read_text())
    payload["test_suite"]["artifact"] = "benchmarks/results/gates/010105/pytest.json"
    second.write_text(json.dumps(payload), encoding="utf-8")
    report = tmp_path / "benchmarks/results/gates/010105/pytest.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps({"passed": 9}), encoding="utf-8")
    assert len(arm(tmp_path)) == 2


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_round_restates_the_suite_its_artifact_records_unbound(root)" in text
    assert "bad_round_restates_the_suite_its_artifact_records" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a round states suite counts its own report does not record" in text
