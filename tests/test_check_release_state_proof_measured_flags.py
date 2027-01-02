"""A proof that measured this round says the path was measured."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_proof_that_measured_this_round_says_it_measured_unbound as arm,
)


def build(
    tmp_path: Path,
    proof: dict[str, object] | None = None,
    run_id: str = "063702",
    raw: str | None = None,
    name: str = "timed_path_proof.json",
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / name).write_text(raw, encoding="utf-8")
        return tmp_path
    if proof is None:
        proof = {"measured": True, "measured_this_round": True}
    (base / name).write_text(json.dumps(proof), encoding="utf-8")
    return tmp_path


def test_both_flags_true_are_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_both_flags_false_are_clean(tmp_path: Path) -> None:
    build(tmp_path, proof={"measured": False, "measured_this_round": False})
    assert arm(tmp_path) == []


def test_a_proof_with_no_flags_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"note": "release-safety round"})
    assert arm(tmp_path) == []


def test_only_one_flag_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"measured": True})
    assert arm(tmp_path) == []


def test_only_the_round_flag_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"measured_this_round": False})
    assert arm(tmp_path) == []


def test_a_string_measured_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"measured": "false", "measured_this_round": False})
    assert arm(tmp_path) == []


def test_a_numeric_round_flag_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"measured": True, "measured_this_round": 1})
    assert arm(tmp_path) == []


def test_false_beside_true_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, proof={"measured": False, "measured_this_round": True})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "timed_path_proof.json" in report[0]
    assert "measured=False" in report[0]


def test_true_beside_false_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, proof={"measured": True, "measured_this_round": False})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "measured_this_round=False" in report[0]


def test_the_message_names_the_run(tmp_path: Path) -> None:
    build(tmp_path, proof={"measured": True, "measured_this_round": False})
    assert "gates/063702/" in arm(tmp_path)[0]


def test_one_bad_proof_beside_a_good_one_is_one_finding(tmp_path: Path) -> None:
    build(tmp_path)
    build(
        tmp_path,
        proof={"measured": False, "measured_this_round": True},
        run_id="063702-r2",
    )
    report = arm(tmp_path)
    assert len(report) == 1
    assert "gates/063702-r2/" in report[0]


def test_a_proof_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="[]")
    assert arm(tmp_path) == []


def test_a_corrupt_proof_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    build(
        tmp_path,
        proof={"measured": True, "measured_this_round": False},
        run_id="063702-r2",
    )
    report = arm(tmp_path)
    assert len(report) == 1
    assert "gates/063702-r2/" in report[0]


def test_a_missing_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_second_round_is_judged_on_its_own_proof(tmp_path: Path) -> None:
    build(tmp_path)
    build(tmp_path, proof={"measured": False, "measured_this_round": False}, run_id="063702-r2")
    assert arm(tmp_path) == []
