"""Every repetition in a raw trace generated a positive token count."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_raw_sample_generated_a_positive_token_count_unbound as arm,
)

CASES = ("decode_b1", "decode_b8")


def sample(count: object = 128) -> dict[str, object]:
    return {"out_tokens": count, "wall_s": 1.5}


def build(
    tmp_path: Path,
    payload: object = None,
    name: str = "085517",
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


def test_a_positive_count_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_zero_count_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [sample(0)]}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "generated 0 token(s)" in report[0]


def test_a_negative_count_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, payload={"candidate": {"decode_b8": [sample(-4)]}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "-4 token(s)" in report[0]


def test_the_finding_names_the_repetition_it_read(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [sample(128), sample(0)]}})
    report = arm(tmp_path)
    assert "gates/085517/raw.json baseline.decode_b1[1]" in report[0]


def test_a_float_count_is_judged(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [sample(0.0)]}})
    assert len(arm(tmp_path)) == 1


def test_a_sample_without_a_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [{"wall_s": 1.5}]}})
    assert arm(tmp_path) == []


def test_a_text_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [sample("128")]}})
    assert arm(tmp_path) == []


def test_a_boolean_count_is_not_a_count(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [sample(False)]}})
    assert arm(tmp_path) == []


def test_a_null_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [sample(None)]}})
    assert arm(tmp_path) == []


def test_a_sample_that_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [0]}})
    assert arm(tmp_path) == []


def test_a_case_that_is_not_a_list_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": sample(0)}})
    assert arm(tmp_path) == []


def test_a_side_that_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": [sample(0)]})
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_tree_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_unparseable_raw_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_every_empty_answer_of_every_run_is_reported(tmp_path: Path) -> None:
    build(tmp_path, payload={"baseline": {"decode_b1": [sample(0)]}}, name="085517")
    build(
        tmp_path,
        payload={
            "baseline": {"decode_b8": [sample(128), sample(0)]},
            "candidate": {"decode_b8": [sample(-1)]},
        },
        name="085518",
    )
    report = arm(tmp_path)
    assert len(report) == 3
    assert sum("gates/085517/" in line for line in report) == 1
    assert sum("gates/085518/" in line for line in report) == 2
