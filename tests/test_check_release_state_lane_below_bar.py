"""A lane file states below_bar as a JSON boolean."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_lane_file_states_below_bar_as_a_boolean_unbound as arm,
)


def build(
    tmp_path: Path,
    files: dict[str, object] | None = None,
    run_id: str = "155937",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if files is None:
        files = {"lane_p1.json": {"below_bar": False}}
    for name, doc in files.items():
        (base / name).write_text(
            doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8"
        )
    return tmp_path


def test_a_boolean_flag_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_true_flag_is_clean(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"below_bar": True}})
    assert arm(tmp_path) == []


def test_a_quoted_flag_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"below_bar": "false"}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert "'false'" in report[0]


def test_a_quoted_true_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"below_bar": "true"}})
    assert len(arm(tmp_path)) == 1


def test_the_report_names_the_type_it_found(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"below_bar": 0}})
    report = arm(tmp_path)
    assert "states below_bar as int 0" in report[0]


def test_a_null_flag_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"below_bar": None}})
    assert len(arm(tmp_path)) == 1


def test_a_list_flag_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"below_bar": []}})
    assert len(arm(tmp_path)) == 1


def test_a_filing_without_the_field_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"role": "probe"}})
    assert arm(tmp_path) == []


def test_a_decision_without_the_field_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"proposals_decision.json": {"tl_signoff": "REJECTED"}})
    assert arm(tmp_path) == []


def test_any_file_carrying_the_field_is_judged(tmp_path: Path) -> None:
    build(tmp_path, {"no_gate.json": {"below_bar": "yes"}})
    assert len(arm(tmp_path)) == 1


def test_two_flag_filings_are_both_reported(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"below_bar": "x"}, "lane_p2.json": {"below_bar": 1}})
    assert len(arm(tmp_path)) == 2


def test_two_runs_are_both_walked(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"below_bar": "x"}}, run_id="155937")
    build(tmp_path, {"lane_p1.json": {"below_bar": "y"}}, run_id="160000")
    assert len(arm(tmp_path)) == 2


def test_a_document_that_is_a_list_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": ["below_bar"]})
    assert arm(tmp_path) == []


def test_an_unreadable_filing_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_missing_archive_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []
