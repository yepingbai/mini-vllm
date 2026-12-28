"""A proof may not name a change on the timed path and call the path untouched."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_proof_does_not_say_the_path_was_touched_and_untouched_unbound as arm,
)

CLAIM = "只换了 tests/ 下的一个模块，计时路径没动"


def build(
    tmp_path: Path,
    proof: dict[str, object] | None = None,
    run_id: str = "081044",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "timed_path_proof.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if proof is None:
        proof = {
            "timed_path_check": {"what_changed_on_the_timed_path": CLAIM},
            "timed_path_untouched": False,
        }
    (base / "timed_path_proof.json").write_text(json.dumps(proof), encoding="utf-8")
    return tmp_path


def test_a_proof_that_names_a_change_and_no_untouched_flag_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_proof_with_no_nested_check_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_untouched": True, "measured": False})
    assert arm(tmp_path) == []


def test_a_nested_check_that_is_not_a_mapping_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": "checked", "timed_path_untouched": True})
    assert arm(tmp_path) == []


def test_a_proof_that_writes_no_change_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": {"counting_method": "wall"}, "timed_path_untouched": True})
    assert arm(tmp_path) == []


def test_a_claim_that_says_nothing_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": {"what_changed_on_the_timed_path": "   "}, "timed_path_untouched": True})
    assert arm(tmp_path) == []


def test_a_claim_that_is_not_text_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": {"what_changed_on_the_timed_path": ["x"]}, "timed_path_untouched": True})
    assert arm(tmp_path) == []


def test_an_absent_untouched_flag_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": {"what_changed_on_the_timed_path": CLAIM}})
    assert arm(tmp_path) == []


def test_a_non_boolean_untouched_flag_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": {"what_changed_on_the_timed_path": CLAIM}, "timed_path_untouched": "false"})
    assert arm(tmp_path) == []


def test_a_proof_that_says_both_things_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": {"what_changed_on_the_timed_path": CLAIM}, "timed_path_untouched": True})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "timed_path_proof.json" in report[0]


def test_the_message_names_the_run(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": {"what_changed_on_the_timed_path": CLAIM}, "timed_path_untouched": True})
    assert "gates/081044/" in arm(tmp_path)[0]


def test_the_message_says_which_two_statements_clash(tmp_path: Path) -> None:
    build(tmp_path, proof={"timed_path_check": {"what_changed_on_the_timed_path": CLAIM}, "timed_path_untouched": True})
    message = arm(tmp_path)[0]
    assert "what changed" in message
    assert "timed_path_untouched=true" in message


def test_a_missing_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_corrupt_proof_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    build(
        tmp_path,
        proof={"timed_path_check": {"what_changed_on_the_timed_path": CLAIM}, "timed_path_untouched": True},
        run_id="081044-r2",
    )
    report = arm(tmp_path)
    assert len(report) == 1
    assert "gates/081044-r2/" in report[0]


def test_two_proofs_that_both_name_a_change_are_clean(tmp_path: Path) -> None:
    build(tmp_path)
    build(
        tmp_path,
        proof={"timed_path_check": {"what_changed_on_the_timed_path": "只动了 tests/"}, "timed_path_untouched": False},
        run_id="081044-r2",
    )
    assert arm(tmp_path) == []


def test_a_proof_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="[]")
    assert arm(tmp_path) == []
