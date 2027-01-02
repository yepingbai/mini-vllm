"""Every gate archives as many rounds as its config declares."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_gate_archived_as_many_rounds_as_its_config_declares_unbound as arm,
)


def record(declared: object = 4, rounds: object = None, run_id: object = "121500") -> dict[str, object]:
    if rounds is None:
        rounds = [{"round": i, "perf_index": 1.0} for i in range(4)]
    row: dict[str, object] = {"config": {"rounds": declared}, "rounds": rounds}
    if run_id is not None:
        row["run_id"] = run_id
    return row


def build(tmp_path: Path, rows: dict[str, object] | None = None, text: str | None = None) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates"
    base.mkdir(parents=True, exist_ok=True)
    if rows is None:
        rows = {"121500": record()}
    for name, body in rows.items():
        target = base / name
        target.mkdir(parents=True, exist_ok=True)
        (target / "comparison.json").write_text(
            body if isinstance(body, str) else json.dumps(body), encoding="utf-8"
        )
    if text is not None:
        target = base / text
        target.mkdir(parents=True, exist_ok=True)
        (target / "comparison.json").write_text("{not json", encoding="utf-8")
    return tmp_path


def test_a_full_archive_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_one_missing_round_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, rows={"121500": record(rounds=[{"round": 0}, {"round": 1}])})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "declares 4 round(s)" in report[0]
    assert "archives 2" in report[0]


def test_an_extra_round_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, rows={"121500": record(rounds=[{}, {}, {}, {}, {}])})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "archives 5" in report[0]


def test_an_empty_rounds_list_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, rows={"121500": record(rounds=[])})
    assert len(arm(tmp_path)) == 1


def test_a_zero_declared_count_is_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"121500": record(declared=0, rounds=[])})
    assert arm(tmp_path) == []


def test_a_record_without_a_config_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"121500": {"rounds": []}})
    assert arm(tmp_path) == []


def test_a_config_without_a_round_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"121500": {"config": {}, "rounds": []}})
    assert arm(tmp_path) == []


def test_a_boolean_declared_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"121500": record(declared=True, rounds=[])})
    assert arm(tmp_path) == []


def test_a_float_declared_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"121500": record(declared=4.0, rounds=[])})
    assert arm(tmp_path) == []


def test_a_record_without_a_rounds_list_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"121500": {"config": {"rounds": 4}}})
    assert arm(tmp_path) == []


def test_a_rounds_mapping_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"121500": {"config": {"rounds": 4}, "rounds": {"a": 1}}})
    assert arm(tmp_path) == []


def test_two_short_records_are_both_reported(tmp_path: Path) -> None:
    build(
        tmp_path,
        rows={
            "121500": record(rounds=[{}], run_id="121500"),
            "121501": record(rounds=[{}, {}], run_id="121501"),
        },
    )
    report = arm(tmp_path)
    assert len(report) == 2
    assert any("121500" in line for line in report)
    assert any("121501" in line for line in report)


def test_the_directory_names_a_record_without_a_run_id(tmp_path: Path) -> None:
    build(tmp_path, rows={"120101": record(rounds=[{}], run_id=None)})
    report = arm(tmp_path)
    assert report[0].startswith("gates/120101/comparison.json:")


def test_an_unreadable_document_is_ignored(tmp_path: Path) -> None:
    build(tmp_path, text="121502")
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []
