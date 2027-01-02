"""A comparison case measures both sides of the gate."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_case_block_measures_both_sides_unbound as arm,
)


def block(
    baseline: object = None,
    candidate: object = None,
    extra: dict[str, object] | None = None,
) -> dict[str, object]:
    out: dict[str, object] = {}
    if baseline is not False:
        out["baseline"] = {"out_tok_s": 78.76} if baseline is None else baseline
    if candidate is not False:
        out["candidate"] = {"out_tok_s": 81.2} if candidate is None else candidate
    out["ratio_tok_s"] = 1.031
    if extra:
        out.update(extra)
    return out


def build(
    tmp_path: Path,
    metrics: object = None,
    name: str = "032610",
    drop: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    if drop != "comparison":
        payload = {"metrics": {"decode_b8": block()} if metrics is None else metrics}
        (base / "comparison.json").write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def test_both_sides_are_clean(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    build(tmp_path, name="100001")
    assert arm(tmp_path) == []


def test_a_case_measured_only_on_the_candidate_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": block(baseline=False)}, name="100000")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "measures decode_b8 on 1 side(s)" in report[0]
    assert "without baseline" in report[0]


def test_a_case_measured_only_on_the_baseline_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": block(candidate=False)}, name="100000")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "without candidate" in report[0]


def test_a_third_side_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": block(extra={"sentinel": {"out_tok_s": 1.0}})}, name="100000")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "on 3 side(s)" in report[0]
    assert "with sentinel" in report[0]


def test_a_missing_side_and_a_third_side_are_one_finding(tmp_path: Path) -> None:
    metrics = {"decode_b8": {"baseline": {"out_tok_s": 1.0}, "sentinel": {"out_tok_s": 2.0}}}
    build(tmp_path, metrics=metrics, name="100000")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "without candidate" in report[0]
    assert "and with sentinel" in report[0]


def test_two_gates_are_two_findings(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": block(baseline=False)}, name="100000")
    build(tmp_path, metrics={"decode_b8": block(candidate=False)}, name="100001")
    assert len(arm(tmp_path)) == 2


def test_two_cases_in_one_gate_are_two_findings(tmp_path: Path) -> None:
    metrics = {"decode_b1": block(baseline=False), "decode_b8": block(candidate=False)}
    build(tmp_path, metrics=metrics, name="100000")
    assert len(arm(tmp_path)) == 2


def test_every_case_of_a_clean_gate_is_walked(tmp_path: Path) -> None:
    metrics = {"decode_b1": block(), "decode_b8": block(), "prefill_512": block()}
    build(tmp_path, metrics=metrics, name="100000")
    assert arm(tmp_path) == []


def test_a_case_block_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": "1.031"}, name="100000")
    assert arm(tmp_path) == []


def test_a_case_block_with_no_side_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": {"ratio_tok_s": 1.031}}, name="100000")
    assert arm(tmp_path) == []


def test_a_side_that_is_not_an_object_is_not_a_side(tmp_path: Path) -> None:
    metrics = {"decode_b8": {"baseline": "78.76", "candidate": {"out_tok_s": 1.0}}}
    build(tmp_path, metrics=metrics, name="100000")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "without baseline" in report[0]


def test_metrics_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics=["decode_b8"], name="100000")
    assert arm(tmp_path) == []


def test_a_gate_without_a_comparison_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, name="100000", drop="comparison")
    assert arm(tmp_path) == []


def test_a_missing_gates_tree_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_report_names_the_gate_and_the_case(tmp_path: Path) -> None:
    build(tmp_path, metrics={"prefill_512": block(candidate=False)}, name="100000")
    text = arm(tmp_path)[0]
    assert text.startswith("comparison.json: 100000 measures prefill_512")
    assert "1 side(s)" in text
