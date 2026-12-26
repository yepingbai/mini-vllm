"""A gate's raw trace holds both sides it compared."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _a_raw_file_measures_both_sides_unbound as arm


def record() -> dict[str, object]:
    return {"out_tokens": 128}


def trace(**sides: object) -> dict[str, object]:
    if not sides:
        return {"baseline": {"decode_b8": [record()]}, "candidate": {"decode_b8": [record()]}}
    return dict(sides)


def build(
    tmp_path: Path,
    raw: object = None,
    name: str = "051451",
    drop: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    if drop != "raw":
        (base / "raw.json").write_text(json.dumps(trace() if raw is None else raw), encoding="utf-8")
    return tmp_path


def test_both_sides_are_clean(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    build(tmp_path, name="100001")
    assert arm(tmp_path) == []


def test_a_trace_without_the_baseline_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, raw={"candidate": {"decode_b8": [record()]}}, name="100000")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "100000 files 1 side(s)" in report[0]
    assert "without baseline" in report[0]


def test_a_trace_without_the_candidate_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, raw={"baseline": {"decode_b8": [record()]}}, name="100000")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "without candidate" in report[0]


def test_a_third_side_is_flagged(tmp_path: Path) -> None:
    raw = trace()
    raw["sentinel"] = {"decode_b8": [record()]}
    build(tmp_path, raw=raw, name="100000")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "with sentinel" in report[0]


def test_a_missing_side_and_a_third_side_are_one_finding(tmp_path: Path) -> None:
    build(tmp_path, raw={"baseline": {"decode_b8": [record()]}, "sentinel": {}}, name="100000")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "without candidate" in report[0]
    assert "and with sentinel" in report[0]


def test_two_gates_are_two_findings(tmp_path: Path) -> None:
    build(tmp_path, raw={"candidate": {}}, name="100000")
    build(tmp_path, raw={"baseline": {}}, name="100001")
    assert len(arm(tmp_path)) == 2


def test_a_side_that_is_not_an_object_still_counts_as_a_side(tmp_path: Path) -> None:
    build(tmp_path, raw={"baseline": "gone", "candidate": {}}, name="100000")
    assert arm(tmp_path) == []


def test_a_document_with_no_side_at_all_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, raw={"meta": {"rounds": 4}}, name="100000")
    assert arm(tmp_path) == []


def test_an_empty_document_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, raw={}, name="100000")
    assert arm(tmp_path) == []


def test_a_document_that_is_a_list_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, raw=[{"baseline": {}}], name="100000")
    assert arm(tmp_path) == []


def test_a_gate_without_a_trace_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, name="100000", drop="raw")
    assert arm(tmp_path) == []


def test_a_missing_gates_tree_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_only_traces_are_read(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    other = tmp_path / "benchmarks" / "results" / "gates" / "100001"
    other.mkdir(parents=True)
    (other / "comparison.json").write_text(json.dumps({"metrics": {}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_differently_cased_side_is_not_the_side(tmp_path: Path) -> None:
    build(tmp_path, raw={"Baseline": {}, "candidate": {}}, name="100000")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "without baseline" in report[0]
    assert "with Baseline" in report[0]


def test_the_report_counts_the_sides(tmp_path: Path) -> None:
    build(tmp_path, raw={"baseline": {}, "candidate": {}, "other": {}}, name="100000")
    text = arm(tmp_path)[0]
    assert text.startswith("raw.json: 100000 files 3 side(s)")
    assert "with other" in text
