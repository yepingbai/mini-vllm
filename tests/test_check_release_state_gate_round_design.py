"""Tests for the gate round-design arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_round_design_unbound as arm  # noqa: E402


DESIGN = [
    ("ABBA", "baseline-first"),
    ("BAAB", "baseline-first"),
    ("ABBA", "candidate-first"),
    ("BAAB", "candidate-first"),
]


def _gate(root: Path, run: str, rounds=None) -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document: dict = {"run_id": run}
    if rounds is not None:
        document["rounds"] = [
            {"round": index + 1, "order": order, "start_order": start}
            for index, (order, start) in enumerate(rounds)
        ]
    (gate / "comparison.json").write_text(json.dumps(document), encoding="utf-8")


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_full_design_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "181234", DESIGN)
    assert arm(tmp_path) == []


def test_a_shuffled_full_design_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "181234", [DESIGN[2], DESIGN[0], DESIGN[3], DESIGN[1]])
    assert arm(tmp_path) == []


def test_a_repeated_corner_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "181234", [DESIGN[0], DESIGN[0], DESIGN[2], DESIGN[3]])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/181234/comparison.json" in rows[0]
    assert "ABBA" in rows[0]


def test_two_corners_only_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "181234", [DESIGN[0], DESIGN[0], DESIGN[0], DESIGN[0]])
    assert len(arm(tmp_path)) == 1


def test_an_unknown_spelling_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "181234", [DESIGN[0], DESIGN[1], DESIGN[2], ("ABAB", "candidate-first")])
    assert len(arm(tmp_path)) == 1


def test_five_rounds_are_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "181234", DESIGN + [DESIGN[0]])
    assert arm(tmp_path) == []


def test_two_rounds_are_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "181234", DESIGN[:2])
    assert arm(tmp_path) == []


def test_no_rounds_are_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "181234", None)
    assert arm(tmp_path) == []


def test_a_missing_order_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "181234", DESIGN)
    gate = tmp_path / "benchmarks" / "results" / "gates" / "181234" / "comparison.json"
    document = json.loads(gate.read_text(encoding="utf-8"))
    document["rounds"][1].pop("order")
    gate.write_text(json.dumps(document), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_start_order_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "181234", DESIGN)
    gate = tmp_path / "benchmarks" / "results" / "gates" / "181234" / "comparison.json"
    document = json.loads(gate.read_text(encoding="utf-8"))
    document["rounds"][3].pop("start_order")
    gate.write_text(json.dumps(document), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_string_order_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "181234", DESIGN)
    gate = tmp_path / "benchmarks" / "results" / "gates" / "181234" / "comparison.json"
    document = json.loads(gate.read_text(encoding="utf-8"))
    document["rounds"][0]["order"] = 1
    gate.write_text(json.dumps(document), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_dict_round_is_not_judged(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "181234"
    gate.mkdir(parents=True)
    (gate / "comparison.json").write_text(
        json.dumps({"rounds": ["ABBA", "BAAB", "ABBA", "BAAB"]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_gate_without_rounds_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "181234", None)
    gate = tmp_path / "benchmarks" / "results" / "gates" / "181234" / "comparison.json"
    document = json.loads(gate.read_text(encoding="utf-8"))
    document["rounds"] = {"round": 1}
    gate.write_text(json.dumps(document), encoding="utf-8")
    assert arm(tmp_path) == []


def test_one_bad_gate_does_not_hide_another(tmp_path: Path) -> None:
    _gate(tmp_path, "181234", [DESIGN[0], DESIGN[0], DESIGN[2], DESIGN[3]])
    _gate(tmp_path, "182000", DESIGN)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "181234" in rows[0]
