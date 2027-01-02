"""A comparison case takes as many samples on one side as the other."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_case_measures_both_sides_the_same_number_of_times_unbound as arm,
)


def side(samples: object = 8) -> dict[str, object]:
    return {"samples": samples, "out_tok_s": 78.76}


def block(baseline: object = None, candidate: object = None) -> dict[str, object]:
    return {
        "baseline": side() if baseline is None else baseline,
        "candidate": side() if candidate is None else candidate,
        "ratio_tok_s": 1.031,
    }


def build(
    tmp_path: Path,
    metrics: object = None,
    name: str = "040017",
    drop: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    if drop != "comparison":
        payload = {"metrics": {"decode_b8": block()} if metrics is None else metrics}
        (base / "comparison.json").write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def test_balanced_sides_are_clean(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    build(tmp_path, name="100001")
    assert arm(tmp_path) == []


def test_fewer_baseline_samples_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": block(baseline=side(3))}, name="100000")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "over 3 baseline sample(s) and 8 candidate sample(s)" in report[0]


def test_fewer_candidate_samples_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": block(candidate=side(5))}, name="100000")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "over 8 baseline sample(s) and 5 candidate sample(s)" in report[0]


def test_one_reading_against_two_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": block(baseline=side(1), candidate=side(2))}, name="100000")
    assert len(arm(tmp_path)) == 1


def test_two_gates_are_two_findings(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": block(baseline=side(3))}, name="100000")
    build(tmp_path, metrics={"decode_b8": block(candidate=side(5))}, name="100001")
    assert len(arm(tmp_path)) == 2


def test_two_cases_in_one_gate_are_two_findings(tmp_path: Path) -> None:
    metrics = {"decode_b1": block(baseline=side(3)), "decode_b8": block(candidate=side(5))}
    build(tmp_path, metrics=metrics, name="100000")
    assert len(arm(tmp_path)) == 2


def test_every_case_of_a_clean_gate_is_walked(tmp_path: Path) -> None:
    metrics = {"decode_b1": block(), "decode_b8": block(), "prefill_512": block()}
    build(tmp_path, metrics=metrics, name="100000")
    assert arm(tmp_path) == []


def test_a_case_without_a_baseline_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": block(baseline={"out_tok_s": 1.0})}, name="100000")
    assert arm(tmp_path) == []


def test_a_case_without_a_candidate_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": block(candidate={"out_tok_s": 1.0})}, name="100000")
    assert arm(tmp_path) == []


def test_a_count_that_is_a_string_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": block(baseline=side("3"))}, name="100000")
    assert arm(tmp_path) == []


def test_a_count_that_is_a_boolean_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": block(baseline=side(True), candidate=side(8))}, name="100000")
    assert arm(tmp_path) == []


def test_a_count_below_one_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": block(baseline=side(0))}, name="100000")
    assert arm(tmp_path) == []


def test_a_side_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": block(baseline="8")}, name="100000")
    assert arm(tmp_path) == []


def test_a_gate_without_a_comparison_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, name="100000", drop="comparison")
    assert arm(tmp_path) == []


def test_the_report_names_the_gate_and_the_case(tmp_path: Path) -> None:
    build(tmp_path, metrics={"prefill_512": block(candidate=side(4))}, name="100000")
    text = arm(tmp_path)[0]
    assert text.startswith("comparison.json: 100000 takes prefill_512")
    assert "4 candidate sample(s)" in text
