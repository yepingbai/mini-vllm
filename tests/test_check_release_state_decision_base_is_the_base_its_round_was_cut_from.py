"""Tests for the decision-base-is-the-base-its-round-was-cut-from arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _decision_base_is_the_base_its_round_was_cut_from_unbound as arm,
)

BASE = "379b509a68b1d4faf17c125cb8a2c58c19eda9c9"


def _gate(root: Path, run: str, decision_base=None, verdict=None, row_base=None) -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    doc = {"run_id": run}
    if decision_base is not None:
        doc["base_sha"] = decision_base
    (gate / "proposals_decision.json").write_text(json.dumps(doc), encoding="utf-8")
    for name, base in (("no_gate.json", verdict), ("gate.json", verdict)):
        if base is not None:
            (gate / name).write_text(json.dumps({"base_sha": base}), encoding="utf-8")
            break
    if row_base is not None:
        ledger = root / "benchmarks" / "ledger"
        ledger.mkdir(parents=True, exist_ok=True)
        (ledger / f"{run}.json").write_text(
            json.dumps({"run_id": run, "base_sha": row_base}), encoding="utf-8"
        )


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_decision_naming_its_verdict_base_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "191429", BASE, verdict=BASE, row_base=BASE)
    assert arm(tmp_path) == []


def test_a_short_sha_is_a_prefix_of_the_long_one(tmp_path: Path) -> None:
    _gate(tmp_path, "191429", BASE[:10], verdict=BASE, row_base=BASE)
    assert arm(tmp_path) == []


def test_a_verdict_naming_another_base_is_one_finding(tmp_path: Path) -> None:
    _gate(tmp_path, "191429", BASE, verdict="dba070db8d98ae59e7adc19fc951195c7736421a")
    found = arm(tmp_path)
    assert len(found) == 1
    assert "no_gate.json" in found[0]
    assert "191429" in found[0]


def test_a_row_naming_another_base_is_one_finding(tmp_path: Path) -> None:
    _gate(tmp_path, "191429", BASE, row_base="d" * 40)
    found = arm(tmp_path)
    assert len(found) == 1
    assert f"ledger/191429.json" in found[0]


def test_both_sides_disagreeing_is_two_findings(tmp_path: Path) -> None:
    _gate(tmp_path, "191429", BASE, verdict="c" * 40, row_base="d" * 40)
    assert len(arm(tmp_path)) == 2


def test_a_decision_without_a_base_is_silence(tmp_path: Path) -> None:
    _gate(tmp_path, "191429", None, verdict=BASE, row_base=BASE)
    assert arm(tmp_path) == []


def test_a_blank_decision_base_is_silence(tmp_path: Path) -> None:
    _gate(tmp_path, "191429", "   ", verdict=BASE, row_base=BASE)
    assert arm(tmp_path) == []


def test_a_verdict_without_a_base_is_silence(tmp_path: Path) -> None:
    _gate(tmp_path, "191429", BASE, verdict="", row_base=None)
    assert arm(tmp_path) == []


def test_a_decision_without_siblings_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "191429", BASE)
    assert arm(tmp_path) == []


def test_a_gate_verdict_is_read_when_there_is_no_no_gate(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "191429"
    gate.mkdir(parents=True)
    (gate / "proposals_decision.json").write_text(
        json.dumps({"base_sha": BASE}), encoding="utf-8"
    )
    (gate / "gate.json").write_text(json.dumps({"base_sha": "c" * 40}), encoding="utf-8")
    found = arm(tmp_path)
    assert len(found) == 1
    assert "gate.json" in found[0]


def test_a_non_string_base_is_silence(tmp_path: Path) -> None:
    _gate(tmp_path, "191429", 379, verdict=BASE, row_base=BASE)
    assert arm(tmp_path) == []


def test_a_list_shaped_record_is_not_a_decision(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "191429"
    gate.mkdir(parents=True)
    (gate / "proposals_decision.json").write_text("[]", encoding="utf-8")
    (gate / "no_gate.json").write_text(json.dumps({"base_sha": "c" * 40}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_one_finding_beside_clean_rounds_is_one(tmp_path: Path) -> None:
    _gate(tmp_path, "191429", BASE, verdict=BASE, row_base=BASE)
    _gate(tmp_path, "191500", BASE, verdict="c" * 40)
    _gate(tmp_path, "191501", BASE, verdict=BASE, row_base=BASE)
    assert len(arm(tmp_path)) == 1


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_decision_base_is_the_base_its_round_was_cut_from_unbound(root)" in text
    assert "bad_decision_base_is_the_base_its_round_was_cut_from" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a decision's base is not the base its round was cut from" in text
