"""Every repetition in a gate's primary series measured a positive rate."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_gate_series_repetition_measured_a_positive_rate_unbound as arm,
)

CASES = ("decode_b1", "decode_b8")


def block(values: object = (70.0, 71.5, 69.25)) -> dict[str, object]:
    return {
        "baseline": {"primary_tok_s_values": list(values)},
        "candidate": {"primary_tok_s_values": list(values)},
    }


def build(tmp_path: Path, metrics: object = None, name: str = "081958", raw: object = None) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    payload = {"metrics": {case: block() for case in CASES}}
    if metrics is not None:
        payload = {"metrics": metrics}
    if raw is None:
        (base / "comparison.json").write_text(json.dumps(payload), encoding="utf-8")
    else:
        (base / "comparison.json").write_text(raw, encoding="utf-8")
    return tmp_path


def test_a_positive_series_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_zero_reading_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b1": {"baseline": {"primary_tok_s_values": [70.0, 0.0]}}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "measured 0.0 tok/s" in report[0]


def test_a_negative_reading_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b8": {"candidate": {"primary_tok_s_values": [-3.5]}}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "-3.5 tok/s" in report[0]


def test_the_finding_names_the_repetition_it_read(tmp_path: Path) -> None:
    build(
        tmp_path,
        metrics={"decode_b1": {"baseline": {"primary_tok_s_values": [70.0, 0.0]}}},
    )
    report = arm(tmp_path)
    assert "gates/081958/comparison.json decode_b1.baseline[1]" in report[0]


def test_an_integer_reading_is_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b1": {"baseline": {"primary_tok_s_values": [0]}}})
    assert len(arm(tmp_path)) == 1


def test_a_series_without_values_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b1": {"baseline": {"samples": 8}}})
    assert arm(tmp_path) == []


def test_a_series_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b1": {"baseline": {"primary_tok_s_values": 70.0}}})
    assert arm(tmp_path) == []


def test_a_text_reading_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b1": {"baseline": {"primary_tok_s_values": ["70"]}}})
    assert arm(tmp_path) == []


def test_a_boolean_reading_is_not_a_reading(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b1": {"baseline": {"primary_tok_s_values": [False]}}})
    assert arm(tmp_path) == []


def test_a_null_reading_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b1": {"baseline": {"primary_tok_s_values": [None]}}})
    assert arm(tmp_path) == []


def test_a_side_that_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b1": {"baseline": [0.0]}})
    assert arm(tmp_path) == []


def test_a_case_that_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b1": [0.0]})
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_tree_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_unparseable_comparison_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_every_rate_less_repetition_of_every_run_is_reported(tmp_path: Path) -> None:
    build(tmp_path, metrics={"decode_b1": {"baseline": {"primary_tok_s_values": [0.0]}}}, name="081958")
    build(
        tmp_path,
        metrics={
            "decode_b8": {
                "baseline": {"primary_tok_s_values": [70.0, 0.0]},
                "candidate": {"primary_tok_s_values": [-1.0]},
            }
        },
        name="081959",
    )
    report = arm(tmp_path)
    assert len(report) == 3
    assert sum("gates/081958/" in line for line in report) == 1
    assert sum("gates/081959/" in line for line in report) == 2
