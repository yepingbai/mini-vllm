"""A lane that states a ceiling basis states it in words."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_lane_states_the_basis_of_its_ceiling_unbound as arm,
)


def build(
    tmp_path: Path,
    files: dict[str, object] | None = None,
    run_id: str = "171608",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if files is None:
        files = {"lane_p1.json": {"ceiling_basis": "the 512-token step budget closes at 1.02"}}
    for name, doc in files.items():
        (base / name).write_text(
            doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8"
        )
    return tmp_path


def test_a_stated_basis_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_short_basis_is_clean(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"ceiling_basis": "1.02"}})
    assert arm(tmp_path) == []


def test_an_empty_basis_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"ceiling_basis": ""}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert "empty ceiling basis" in report[0]


def test_a_blank_basis_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"ceiling_basis": "   "}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "whitespace" in report[0]


def test_a_trailing_space_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"ceiling_basis": "the budget closes "}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "whitespace" in report[0]


def test_a_leading_space_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"ceiling_basis": " the budget closes"}})
    assert len(arm(tmp_path)) == 1


def test_a_wrapped_basis_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"ceiling_basis": "the budget closes\nat 1.02"}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "whitespace" in report[0]


def test_a_missing_field_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"lane": "L1"}})
    assert arm(tmp_path) == []


def test_a_number_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"ceiling_basis": 102}})
    assert arm(tmp_path) == []


def test_a_null_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"ceiling_basis": None}})
    assert arm(tmp_path) == []


def test_each_lane_file_is_read(tmp_path: Path) -> None:
    build(
        tmp_path,
        {
            "lane_p1.json": {"ceiling_basis": "a"},
            "lane_p2.json": {"ceiling_basis": ""},
            "lane_p3.json": {"ceiling_basis": "b"},
            "lane_p4.json": {"ceiling_basis": " "},
        },
    )
    report = arm(tmp_path)
    assert len(report) == 2
    assert any("lane_p2.json" in item for item in report)
    assert any("lane_p4.json" in item for item in report)


def test_the_report_carries_the_run_dir(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"ceiling_basis": ""}}, run_id="900123")
    assert "gates/900123/lane_p1.json" in arm(tmp_path)[0]


def test_an_unreadable_filing_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_non_object_filing_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": ["ceiling_basis"]})
    assert arm(tmp_path) == []


def test_no_gates_dir_is_clean(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []
