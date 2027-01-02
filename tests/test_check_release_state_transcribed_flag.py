"""Every record's transcribed flag must be a JSON boolean."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _transcribed_is_a_boolean_unbound


def build(tmp_path: Path, rounds: dict[str, object]) -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates"
    for rel, doc in rounds.items():
        path = gates / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_false_flag_is_clean(tmp_path: Path) -> None:
    root = build(tmp_path, {"154825/lane_p1.json": {"transcribed": False}})
    assert _transcribed_is_a_boolean_unbound(root) == []


def test_a_true_flag_is_clean(tmp_path: Path) -> None:
    root = build(tmp_path, {"154825/lane_p1.json": {"transcribed": True}})
    assert _transcribed_is_a_boolean_unbound(root) == []


def test_a_string_flag_is_flagged(tmp_path: Path) -> None:
    root = build(tmp_path, {"154825/lane_p1.json": {"transcribed": "yes"}})
    (finding,) = _transcribed_is_a_boolean_unbound(root)
    assert "gates/154825/lane_p1.json states transcribed='yes'" in finding
    assert "not a boolean" in finding


def test_a_null_flag_is_flagged(tmp_path: Path) -> None:
    root = build(tmp_path, {"154825/lane_p1.json": {"transcribed": None}})
    assert len(_transcribed_is_a_boolean_unbound(root)) == 1


def test_a_count_flag_is_flagged(tmp_path: Path) -> None:
    root = build(tmp_path, {"154825/lane_p1.json": {"transcribed": 1}})
    assert len(_transcribed_is_a_boolean_unbound(root)) == 1


def test_a_record_without_the_flag_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"154825/lane_p1.json": {"lane": "verification"}})
    assert _transcribed_is_a_boolean_unbound(root) == []


def test_a_non_object_record_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"154825/lane_p1.json": ["transcribed"]})
    assert _transcribed_is_a_boolean_unbound(root) == []


def test_the_no_gate_record_is_read_too(tmp_path: Path) -> None:
    root = build(tmp_path, {"154825/no_gate.json": {"transcribed": "false"}})
    assert len(_transcribed_is_a_boolean_unbound(root)) == 1


def test_every_offending_record_is_reported(tmp_path: Path) -> None:
    root = build(
        tmp_path,
        {
            "154825/lane_p1.json": {"transcribed": "no"},
            "150756/lane_p1.json": {"transcribed": 0},
            "140604/lane_p1.json": {"transcribed": True},
        },
    )
    assert len(_transcribed_is_a_boolean_unbound(root)) == 2


def test_the_finding_names_the_offending_value(tmp_path: Path) -> None:
    root = build(tmp_path, {"154825/lane_p2.json": {"transcribed": {"copied": True}}})
    (finding,) = _transcribed_is_a_boolean_unbound(root)
    assert "copied" in finding


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _transcribed_is_a_boolean_unbound(root) == []
