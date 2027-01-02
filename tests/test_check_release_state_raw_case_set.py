"""A raw side holds a cell for every case its comparison states."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_raw_side_measures_the_cases_the_comparison_states_unbound as arm,
)

CASES = ("decode_b1", "decode_b8", "prefill_512")


def cells(names: object = CASES) -> dict[str, object]:
    return {name: [{"out_tokens": 128}] for name in names}


def raw(**sides: object) -> dict[str, object]:
    if not sides:
        return {"baseline": cells(), "candidate": cells()}
    return dict(sides)


def build(
    tmp_path: Path,
    trace: object = None,
    metrics: object = None,
    name: str = "055354",
    drop: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    if drop != "raw":
        (base / "raw.json").write_text(json.dumps(raw() if trace is None else trace), encoding="utf-8")
    if drop != "comparison":
        payload = {"metrics": {case: {"baseline": {}} for case in CASES} if metrics is None else metrics}
        (base / "comparison.json").write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def test_matching_sets_are_clean(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    build(tmp_path, name="100001")
    assert arm(tmp_path) == []


def test_a_missing_case_in_the_baseline_is_flagged(tmp_path: Path) -> None:
    trace = raw(baseline=cells(("decode_b1", "decode_b8")))
    build(tmp_path, trace=trace, name="100000")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "100000.baseline measures 2 case(s)" in report[0]
    assert "no cell for prefill_512" in report[0]


def test_a_missing_case_in_the_candidate_is_flagged(tmp_path: Path) -> None:
    trace = raw(candidate=cells(("decode_b8", "prefill_512")))
    build(tmp_path, trace=trace, name="100000")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "100000.candidate measures 2 case(s)" in report[0]
    assert "no cell for decode_b1" in report[0]


def test_a_case_nobody_published_is_flagged(tmp_path: Path) -> None:
    trace = raw(baseline=cells(CASES + ("decode_b16",)))
    build(tmp_path, trace=trace, name="100000")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "a cell for decode_b16" in report[0]


def test_a_missing_and_an_extra_case_are_one_finding(tmp_path: Path) -> None:
    trace = raw(baseline={"decode_b1": [], "decode_b8": [], "other": []})
    build(tmp_path, trace=trace, name="100000")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "no cell for prefill_512" in report[0]
    assert "and a cell for other" in report[0]


def test_both_sides_broken_are_two_findings(tmp_path: Path) -> None:
    trace = raw(baseline=cells(("decode_b1",)), candidate=cells(("decode_b8",)))
    build(tmp_path, trace=trace, name="100000")
    assert len(arm(tmp_path)) == 2


def test_two_gates_are_two_findings(tmp_path: Path) -> None:
    build(tmp_path, trace=raw(baseline=cells(("decode_b1",))), name="100000")
    build(tmp_path, trace=raw(baseline=cells(("decode_b1",))), name="100001")
    assert len(arm(tmp_path)) == 2


def test_an_empty_side_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, trace=raw(baseline={}), name="100000")
    assert arm(tmp_path) == []


def test_a_side_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, trace=raw(baseline="gone"), name="100000")
    assert arm(tmp_path) == []


def test_a_comparison_without_metrics_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, name="100000", drop="comparison")
    assert arm(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics=["decode_b1"], name="100000")
    assert arm(tmp_path) == []


def test_a_gate_without_a_trace_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, name="100000", drop="raw")
    assert arm(tmp_path) == []


def test_a_missing_gates_tree_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_single_case_trace_is_clean(tmp_path: Path) -> None:
    build(tmp_path, trace=raw(baseline=cells(("decode_b8",)), candidate=cells(("decode_b8",))), metrics={"decode_b8": {}}, name="100000")
    assert arm(tmp_path) == []


def test_the_report_names_the_side_and_the_counts(tmp_path: Path) -> None:
    build(tmp_path, trace=raw(candidate=cells(("decode_b1", "decode_b8"))), name="100000")
    text = arm(tmp_path)[0]
    assert text.startswith("raw.json: 100000.candidate measures 2 case(s)")
    assert "the comparison states 3" in text
