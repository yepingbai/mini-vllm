"""Tests for the verdict-proposals-record arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _verdict_proposals_record_is_the_file_beside_it_unbound as arm,
)


def _gate(root: Path, name: str, record: object, verdict: str = "no_gate.json") -> Path:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / verdict).write_text(
        json.dumps({"proposals": {"approved": 1, "filed": 3, "record": record}}),
        encoding="utf-8",
    )
    return folder


def _filing(root: Path, relative: str) -> None:
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"proposals": []}), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_sibling_filing_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "033801", "benchmarks/results/gates/033801/proposals.json")
    _filing(tmp_path, "benchmarks/results/gates/033801/proposals.json")
    assert arm(tmp_path) == []


def test_the_tooling_filing_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "033801", ".orchestrator/proposals/033801/proposals.json")
    _filing(tmp_path, ".orchestrator/proposals/033801/proposals.json")
    assert arm(tmp_path) == []


def test_a_gate_verdict_is_read_too(tmp_path: Path) -> None:
    _gate(tmp_path, "033801", "benchmarks/results/gates/033801/proposals.json", verdict="gate.json")
    _filing(tmp_path, "benchmarks/results/gates/033801/proposals.json")
    assert arm(tmp_path) == []


def test_a_missing_filing_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "033801", "benchmarks/results/gates/033801/proposals.json")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "does not exist" in bad[0]
    assert "nobody can open" in bad[0]


def test_another_rounds_filing_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "033801", "benchmarks/results/gates/033802/proposals.json")
    _filing(tmp_path, "benchmarks/results/gates/033802/proposals.json")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "somebody else's filing" in bad[0]
    assert "033802" in bad[0]


def test_a_path_that_climbs_out_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "033801", "../033802/proposals.json")
    _filing(tmp_path, "benchmarks/results/gates/033802/proposals.json")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "does not exist" in bad[0]


def test_an_empty_record_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "033801", "")
    assert arm(tmp_path) == []


def test_a_numeric_record_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "033801", 42)
    assert arm(tmp_path) == []


def test_a_null_record_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "033801", None)
    assert arm(tmp_path) == []


def test_a_missing_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "033801"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text(
        json.dumps({"proposals": {"approved": 1, "filed": 3}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_proposals_block_that_is_not_a_mapping_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "033801"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text(
        json.dumps({"proposals": ["a"]}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_verdict_without_proposals_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "033801"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text(json.dumps({"kind": "no_gate"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_verdict_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "033801"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_one_dangling_verdict_among_good_ones_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "033801", "benchmarks/results/gates/033801/proposals.json")
    _filing(tmp_path, "benchmarks/results/gates/033801/proposals.json")
    _gate(tmp_path, "033802", "benchmarks/results/gates/033802/proposals.json")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "gates/033802/no_gate.json" in bad[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_verdict_proposals_record_is_the_file_beside_it_unbound(root)" in text
    assert "bad_verdict_proposals_record_is_the_file_beside_it" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a verdict's proposal record is not the filing beside it" in text
