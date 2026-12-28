"""A proof that calls its change no speed claim cannot claim it measured."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_proof_that_calls_it_no_speed_claim_claims_no_measurement_unbound as arm,
)

CLAIM = "只改了 LICENSE 的措辞，不是速度声明"


def build(
    tmp_path: Path,
    proof: dict[str, object] | None = None,
    run_id: str = "100117",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "timed_path_proof.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if proof is None:
        proof = {"timed_path_check": {"licence_is_not_a_speed_claim": CLAIM}, "measured": False}
    (base / "timed_path_proof.json").write_text(json.dumps(proof), encoding="utf-8")
    return tmp_path


def test_a_licence_proof_that_measured_nothing_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_proof_with_no_nested_check_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"measured": True})
    assert arm(tmp_path) == []


def test_a_nested_check_that_is_not_a_mapping_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": CLAIM, "measured": True})
    assert arm(tmp_path) == []


def test_a_proof_without_the_sentence_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": {"counting_method": "wall"}, "measured": True})
    assert arm(tmp_path) == []


def test_a_sentence_that_says_nothing_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": {"licence_is_not_a_speed_claim": "  "}, "measured": True})
    assert arm(tmp_path) == []


def test_a_sentence_that_is_not_text_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": {"licence_is_not_a_speed_claim": ["x"]}, "measured": True})
    assert arm(tmp_path) == []


def test_an_absent_measured_flag_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": {"licence_is_not_a_speed_claim": CLAIM}})
    assert arm(tmp_path) == []


def test_a_measured_flag_that_is_not_a_boolean_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": {"licence_is_not_a_speed_claim": CLAIM}, "measured": "true"})
    assert arm(tmp_path) == []


def test_a_licence_proof_that_claims_a_measurement_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": {"licence_is_not_a_speed_claim": CLAIM}, "measured": True})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "timed_path_proof.json" in report[0]


def test_the_message_names_the_run(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": {"licence_is_not_a_speed_claim": CLAIM}, "measured": True})
    assert "gates/100117/" in arm(tmp_path)[0]


def test_the_message_carries_both_statements(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": {"licence_is_not_a_speed_claim": CLAIM}, "measured": True})
    message = arm(tmp_path)[0]
    assert "not a speed claim" in message
    assert "measured=true" in message


def test_a_missing_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_corrupt_proof_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    build(tmp_path, proof={"timed_path_check": {"licence_is_not_a_speed_claim": CLAIM}, "measured": True}, run_id="100117-r2")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "gates/100117-r2/" in report[0]


def test_two_licence_proofs_that_measured_nothing_are_clean(tmp_path: Path) -> None:
    build(tmp_path)
    build(tmp_path, proof={"timed_path_check": {"licence_is_not_a_speed_claim": "LICENSE 措辞"}, "measured": False}, run_id="100117-r2")
    assert arm(tmp_path) == []


def test_a_proof_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="[]")
    assert arm(tmp_path) == []
