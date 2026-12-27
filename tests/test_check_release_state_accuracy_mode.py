"""A gate's accuracy block states the exact mode it was scored in."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_gate_accuracy_states_the_mode_it_scored_unbound as arm,
)


def block(mode: object = "exact") -> dict[str, object]:
    row: dict[str, object] = {"total": 12, "exact": 12}
    if mode is not None:
        row["mode"] = mode
    return row


def build(
    tmp_path: Path,
    sidecar: object = None,
    embedded: object = None,
    name: str = "132347",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates"
    base.mkdir(parents=True, exist_ok=True)
    target = base / name
    target.mkdir(parents=True, exist_ok=True)
    if sidecar is not None:
        (target / "accuracy.json").write_text(
            sidecar if isinstance(sidecar, str) else json.dumps(sidecar), encoding="utf-8"
        )
    if embedded is not None:
        (target / "comparison.json").write_text(json.dumps(embedded), encoding="utf-8")
    if raw is not None:
        (target / "accuracy.json").write_text(raw, encoding="utf-8")
    return tmp_path


def test_an_exact_sidecar_is_clean(tmp_path: Path) -> None:
    build(tmp_path, sidecar=block("exact"))
    assert arm(tmp_path) == []


def test_an_exact_embedded_block_is_clean(tmp_path: Path) -> None:
    build(tmp_path, embedded={"accuracy": block("exact")})
    assert arm(tmp_path) == []


def test_a_sidecar_in_another_mode_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, sidecar=block("token-agreement"))
    report = arm(tmp_path)
    assert len(report) == 1
    assert "accuracy.json" in report[0]
    assert "'token-agreement'" in report[0]


def test_an_embedded_block_in_another_mode_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, embedded={"accuracy": block("prefix")})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "comparison.json" in report[0]
    assert "'prefix'" in report[0]


def test_both_blocks_are_judged(tmp_path: Path) -> None:
    build(tmp_path, sidecar=block("rough"), embedded={"accuracy": block("loose")})
    assert len(arm(tmp_path)) == 2


def test_a_bad_sidecar_beside_a_clean_embedded_block_is_flagged_once(tmp_path: Path) -> None:
    build(tmp_path, sidecar=block("rough"), embedded={"accuracy": block("exact")})
    assert len(arm(tmp_path)) == 1


def test_a_mode_is_compared_case_sensitively(tmp_path: Path) -> None:
    build(tmp_path, sidecar=block("Exact"))
    assert len(arm(tmp_path)) == 1


def test_a_block_without_a_mode_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, sidecar=block(None))
    assert arm(tmp_path) == []


def test_a_mode_that_is_not_a_string_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, sidecar=block(1))
    assert arm(tmp_path) == []


def test_a_mode_that_is_null_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, sidecar={"mode": None, "total": 12})
    assert arm(tmp_path) == []


def test_an_accuracy_block_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, sidecar=["exact"], embedded={"accuracy": "exact"})
    assert arm(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, embedded=["exact"])
    assert arm(tmp_path) == []


def test_an_unreadable_sidecar_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_missing_archive_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_empty_archive_is_clean(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results" / "gates").mkdir(parents=True)
    assert arm(tmp_path) == []
