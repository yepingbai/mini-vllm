"""Every repetition in a raw trace reports a whole number of tokens."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_raw_sample_generated_a_whole_number_of_tokens_unbound as arm,
)

CASES = ("decode_b1", "decode_b8")


def sample(count: object = 128) -> dict[str, object]:
    return {"out_tokens": count, "wall_s": 1.5}


def build(
    tmp_path: Path,
    payload: object = None,
    name: str = "094134",
    raw: object = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    if payload is None:
        payload = {
            "baseline": {case: [sample()] for case in CASES},
            "candidate": {case: [sample()] for case in CASES},
        }
    text = raw if raw is not None else json.dumps(payload)
    (base / "raw.json").write_text(text, encoding="utf-8")
    return tmp_path


def test_a_whole_count_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_fractional_count_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [sample(128.5)]}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "128.5 tokens" in report[0]


def test_a_negative_fraction_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, payload={"candidate": {"decode_b8": [sample(-0.25)]}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "-0.25 tokens" in report[0]


def test_the_finding_names_the_repetition_it_read(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [sample(128), sample(1.5)]}})
    report = arm(tmp_path)
    assert "gates/094134/raw.json baseline.decode_b1[1]" in report[0]


def test_a_float_that_holds_a_whole_count_is_clean(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [sample(128.0)]}})
    assert arm(tmp_path) == []


def test_a_sample_without_a_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [{"wall_s": 1.5}]}})
    assert arm(tmp_path) == []


def test_a_text_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [sample("128")]}})
    assert arm(tmp_path) == []


def test_a_boolean_count_is_not_a_count(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [sample(True)]}})
    assert arm(tmp_path) == []


def test_a_null_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [sample(None)]}})
    assert arm(tmp_path) == []


def test_a_sample_that_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [1.5]}})
    assert arm(tmp_path) == []


def test_a_case_that_is_not_a_list_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": sample(1.5)}})
    assert arm(tmp_path) == []


def test_a_side_that_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": [sample(1.5)]})
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_tree_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_unparseable_raw_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_every_fractional_count_of_every_run_is_reported(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [sample(1.5)]}}, name="094134")
    build(
        tmp_path,
        payload={
            "baseline": {"decode_b8": [sample(128), sample(2.5)]},
            "candidate": {"decode_b8": [sample(-0.5)]},
        },
        name="094135",
    )
    report = arm(tmp_path)
    assert len(report) == 3
    assert sum("gates/094134/" in line for line in report) == 1
    assert sum("gates/094135/" in line for line in report) == 2
