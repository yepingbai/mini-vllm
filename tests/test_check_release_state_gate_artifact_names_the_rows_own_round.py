"""Tests for the gate-artifact-names-the-rows-own-round arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_artifact_names_the_rows_own_round_unbound as arm,
)


def _gate(root: Path, name: str = "220059") -> Path:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "no_gate.json").write_text(json.dumps({"run_id": name}), encoding="utf-8")
    return folder


def _row(root: Path, run: str, citation: object) -> None:
    folder = root / "benchmarks" / "ledger"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{run}.json").write_text(json.dumps({"gate_artifact": citation}), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_row_citing_its_own_round_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path)
    _row(tmp_path, "220059", "benchmarks/results/gates/220059/no_gate.json")
    assert arm(tmp_path) == []


def test_a_row_citing_another_round_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "153703")
    _row(tmp_path, "220059", "benchmarks/results/gates/153703/no_gate.json")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "220059" in bad[0]
    assert "153703" in bad[0]


def test_the_message_quotes_the_citation(tmp_path: Path) -> None:
    _gate(tmp_path, "153703")
    _row(tmp_path, "220059", "benchmarks/results/gates/153703/no_gate.json")
    assert "gates/153703/no_gate.json" in arm(tmp_path)[0]


def test_an_absolute_citation_is_judged_on_the_same_rule(tmp_path: Path) -> None:
    _gate(tmp_path, "153703")
    _row(tmp_path, "220059", str(tmp_path / "benchmarks" / "results" / "gates" / "153703" / "no_gate.json"))
    assert len(arm(tmp_path)) == 1


def test_a_row_without_the_field_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path)
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    (tmp_path / "benchmarks" / "ledger" / "220059.json").write_text(json.dumps({"run_id": "220059"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_blank_citation_is_silent(tmp_path: Path) -> None:
    _row(tmp_path, "220059", "   ")
    assert arm(tmp_path) == []


def test_a_citation_that_is_not_text_is_silent(tmp_path: Path) -> None:
    _row(tmp_path, "220059", 42)
    assert arm(tmp_path) == []


def test_a_dangling_citation_is_not_this_arms_business(tmp_path: Path) -> None:
    _row(tmp_path, "220059", "benchmarks/results/gates/153703/no_gate.json")
    assert arm(tmp_path) == []


def test_evidence_filed_outside_the_gate_tree_is_not_judged(tmp_path: Path) -> None:
    other = tmp_path / "benchmarks" / "results" / "elsewhere"
    other.mkdir(parents=True)
    (other / "no_gate.json").write_text(json.dumps({}), encoding="utf-8")
    _row(tmp_path, "220059", "benchmarks/results/elsewhere/no_gate.json")
    assert arm(tmp_path) == []


def test_a_grandfathered_row_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "153703")
    _row(tmp_path, "160133", "benchmarks/results/gates/153703/no_gate.json")
    assert arm(tmp_path) == []


def test_every_grandfathered_row_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "153703")
    for run in ("160133", "162206", "163340"):
        _row(tmp_path, run, "benchmarks/results/gates/153703/no_gate.json")
    assert arm(tmp_path) == []


def test_an_unreadable_row_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "ledger"
    folder.mkdir(parents=True)
    (folder / "220059.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_row_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "ledger"
    folder.mkdir(parents=True)
    (folder / "220059.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_folder_not_named_like_a_round_is_not_judged(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "bundle"
    folder.mkdir(parents=True)
    (folder / "row.json").write_text(json.dumps({"run_id": "220059"}), encoding="utf-8")
    _row(tmp_path, "220059", "benchmarks/results/gates/bundle/row.json")
    assert arm(tmp_path) == []


def test_a_retry_suffix_still_names_its_own_round(tmp_path: Path) -> None:
    _gate(tmp_path, "232002-r4")
    _row(tmp_path, "232002-r4", "benchmarks/results/gates/232002-r4/no_gate.json")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_artifact_names_the_rows_own_round_unbound(root)" in text
    assert "bad_gate_artifact_names_the_rows_own_round" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a ledger row cites evidence filed under another round" in text
