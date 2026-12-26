"""A gate's sample count follows from the schedule it records."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _each_side_is_drawn_twice_per_round_it_ran_unbound,
)


_MISSING: object = object()


def build(tmp_path: Path, payload: object, run_id: str = "105909") -> Path:
    path = (
        tmp_path
        / "benchmarks"
        / "results"
        / "gates"
        / run_id
        / "comparison.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, payload: object) -> list[str]:
    return _each_side_is_drawn_twice_per_round_it_ran_unbound(build(tmp_path, payload))


def side(samples: object = _MISSING) -> dict[str, object]:
    payload: dict[str, object] = {"primary_tok_s": 78.76}
    if samples is not _MISSING:
        payload["samples"] = samples
    return payload


def doc(
    rounds: object = _MISSING,
    reps: object = _MISSING,
    block: object = _MISSING,
    metrics: object = _MISSING,
) -> dict[str, object]:
    config: dict[str, object] = {"order": "warm engines, ABBA x rounds, two passes"}
    if rounds is not _MISSING:
        config["rounds"] = rounds
    if reps is not _MISSING:
        config["reps"] = reps
    if block is _MISSING:
        block = {"baseline": side(8), "candidate": side(8)}
    if metrics is _MISSING:
        metrics = {"decode_b8": block}
    return {"config": config, "metrics": metrics}


def test_a_four_round_gate_draws_eight_per_side(tmp_path: Path) -> None:
    assert one(tmp_path, doc(4, 1)) == []


def test_two_reps_double_the_draws_it_expects(tmp_path: Path) -> None:
    block = {"baseline": side(12), "candidate": side(12)}
    assert one(tmp_path, doc(3, 2, block)) == []


def test_a_count_short_of_the_schedule_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, doc(4, 1, {"baseline": side(4)}))
    assert "counts 4 samples over 4 rounds of 1 reps, which is 8 draws" in finding


def test_a_count_over_the_schedule_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, doc(4, 1, {"candidate": side(20)}))
    assert "it counts 20 samples" in finding


def test_the_finding_names_the_case_and_the_side(tmp_path: Path) -> None:
    payload = doc(4, 1, metrics={"decode_b1": {"candidate": side(6)}})
    (finding,) = one(tmp_path, payload)
    assert "gates/105909 decode_b1.candidate" in finding


def test_a_gate_without_rounds_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, doc(reps=1)) == []


def test_a_gate_without_reps_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, doc(rounds=4)) == []


def test_a_non_integer_round_count_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, doc("4", 1)) == []


def test_a_boolean_round_count_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, doc(True, 1)) == []


def test_a_side_without_a_sample_count_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, doc(4, 1, {"baseline": side()})) == []


def test_a_non_integer_sample_count_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, doc(4, 1, {"baseline": side("8")})) == []


def test_zero_rounds_draws_nothing_and_a_zero_count_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, doc(0, 1, {"baseline": side(0)})) == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [doc(4, 1)]) == []


def test_a_tree_without_gates_is_clean(tmp_path: Path) -> None:
    assert _each_side_is_drawn_twice_per_round_it_ran_unbound(tmp_path) == []
