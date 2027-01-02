"""Tests for the decision base-sha agreement arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _decision_base_sha_is_the_base_its_row_registers_unbound as arm,
)


def _decision(root: Path, run: str, payload) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "proposals_decision.json").write_text(json.dumps(payload), encoding="utf-8")


def _row(root: Path, run: str, payload) -> None:
    folder = root / "benchmarks" / "ledger"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{run}.json").write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_ledger_directory_is_silent(tmp_path: Path) -> None:
    _decision(tmp_path, "152745", {"base_sha": "beae1d96"})
    assert arm(tmp_path) == []


def test_a_decision_without_a_base_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "152745", {"run_id": "152745"})
    _row(tmp_path, "152745", {"base_sha": "beae1d96"})
    assert arm(tmp_path) == []


def test_a_row_without_a_base_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "152745", {"base_sha": "beae1d96"})
    _row(tmp_path, "152745", {"run_id": "152745"})
    assert arm(tmp_path) == []


def test_a_round_without_a_row_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "152745", {"base_sha": "beae1d96"})
    assert arm(tmp_path) == []


def test_the_same_sha_is_silent(tmp_path: Path) -> None:
    _decision(tmp_path, "152745", {"base_sha": "beae1d96f4f0"})
    _row(tmp_path, "152745", {"base_sha": "beae1d96f4f0"})
    assert arm(tmp_path) == []


def test_a_short_sha_against_the_long_one_is_silent(tmp_path: Path) -> None:
    _decision(tmp_path, "152745", {"base_sha": "beae1d96"})
    _row(tmp_path, "152745", {"base_sha": "beae1d96f4f0aa11"})
    assert arm(tmp_path) == []


def test_a_long_sha_against_the_short_one_is_silent(tmp_path: Path) -> None:
    _decision(tmp_path, "152745", {"base_sha": "beae1d96f4f0aa11"})
    _row(tmp_path, "152745", {"base_sha": "beae1d96"})
    assert arm(tmp_path) == []


def test_two_different_bases_are_one_finding(tmp_path: Path) -> None:
    _decision(tmp_path, "152745", {"base_sha": "aaaa1111"})
    _row(tmp_path, "152745", {"base_sha": "bbbb2222"})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "aaaa1111" in bad[0] and "bbbb2222" in bad[0]


def test_a_base_that_is_not_a_string_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "152745", {"base_sha": 7})
    _row(tmp_path, "152745", {"base_sha": "beae1d96"})
    assert arm(tmp_path) == []


def test_a_blank_base_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "152745", {"base_sha": "  "})
    _row(tmp_path, "152745", {"base_sha": "beae1d96"})
    assert arm(tmp_path) == []


def test_one_contradiction_among_agreeing_decisions_is_one_finding(tmp_path: Path) -> None:
    _decision(tmp_path, "152745", {"base_sha": "aaaa1111"})
    _row(tmp_path, "152745", {"base_sha": "aaaa1111"})
    _decision(tmp_path, "152800", {"base_sha": "cccc3333"})
    _row(tmp_path, "152800", {"base_sha": "dddd4444"})
    _decision(tmp_path, "152900", {"base_sha": "eeee5555"})
    _row(tmp_path, "152900", {"base_sha": "eeee5555"})
    assert len(arm(tmp_path)) == 1


def test_a_list_shaped_decision_is_refused_by_the_reader(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "152745"
    folder.mkdir(parents=True)
    (folder / "proposals_decision.json").write_text("[]", encoding="utf-8")
    _row(tmp_path, "152745", {"base_sha": "beae1d96"})
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_decision_base_sha_is_the_base_its_row_registers_unbound(root)" in text
    assert "bad_decision_base_sha_is_the_base_its_row_registers" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a decision names a base its ledger row does not register" in text
