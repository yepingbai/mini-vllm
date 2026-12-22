"""Tests for the pytest run id is the round its verdict names arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _pytest_run_id_is_the_round_its_verdict_names_unbound as arm  # noqa: E402


def _dir(root: Path, run: str) -> Path:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _pytest(root: Path, run: str, payload) -> None:
    (_dir(root, run) / "pytest.json").write_text(json.dumps(payload), encoding="utf-8")


def _verdict(root: Path, run: str, payload, name: str = "no_gate.json") -> None:
    (_dir(root, run) / name).write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_directory_without_a_pytest_record_is_silent(tmp_path: Path) -> None:
    _verdict(tmp_path, "094814", {"run_id": "094814"})
    assert arm(tmp_path) == []


def test_a_pytest_record_without_a_verdict_is_silent(tmp_path: Path) -> None:
    _pytest(tmp_path, "094814", {"run_id": "094814"})
    assert arm(tmp_path) == []


def test_a_pytest_record_without_a_run_id_is_ignored(tmp_path: Path) -> None:
    _pytest(tmp_path, "094814", {})
    _verdict(tmp_path, "094814", {"run_id": "094814"})
    assert arm(tmp_path) == []


def test_a_blank_pytest_run_id_is_ignored(tmp_path: Path) -> None:
    _pytest(tmp_path, "094814", {"run_id": "  "})
    _verdict(tmp_path, "094814", {"run_id": "094814"})
    assert arm(tmp_path) == []


def test_a_verdict_without_a_run_id_is_ignored(tmp_path: Path) -> None:
    _pytest(tmp_path, "094814", {"run_id": "094814"})
    _verdict(tmp_path, "094814", {})
    assert arm(tmp_path) == []


def test_a_verdict_run_id_that_is_not_a_string_is_ignored(tmp_path: Path) -> None:
    _pytest(tmp_path, "094814", {"run_id": "094814"})
    _verdict(tmp_path, "094814", {"run_id": 94814})
    assert arm(tmp_path) == []


def test_matching_ids_are_silent(tmp_path: Path) -> None:
    _pytest(tmp_path, "094814", {"run_id": "094814"})
    _verdict(tmp_path, "094814", {"run_id": "094814"})
    assert arm(tmp_path) == []


def test_surrounding_space_is_not_a_difference(tmp_path: Path) -> None:
    _pytest(tmp_path, "094814", {"run_id": " 094814 "})
    _verdict(tmp_path, "094814", {"run_id": "094814"})
    assert arm(tmp_path) == []


def test_a_gate_verdict_is_read_too(tmp_path: Path) -> None:
    _pytest(tmp_path, "094814", {"run_id": "094814"})
    _verdict(tmp_path, "094814", {"run_id": "094813"}, "gate.json")
    assert len(arm(tmp_path)) == 1


def test_a_verdict_naming_another_round_is_reported(tmp_path: Path) -> None:
    _pytest(tmp_path, "094814", {"run_id": "094814"})
    _verdict(tmp_path, "094814", {"run_id": "094813"})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "094814" in bad[0] and "094813" in bad[0]


def test_the_report_quotes_both_ids(tmp_path: Path) -> None:
    _pytest(tmp_path, "094814", {"run_id": "094814"})
    _verdict(tmp_path, "094814", {"run_id": "094813"})
    finding = arm(tmp_path)[0]
    assert "'094814'" in finding and "'094813'" in finding


def test_one_mismatched_directory_among_good_ones_is_one_finding(tmp_path: Path) -> None:
    _pytest(tmp_path, "094814", {"run_id": "094814"})
    _verdict(tmp_path, "094814", {"run_id": "094814"})
    _pytest(tmp_path, "094815", {"run_id": "094815"})
    _verdict(tmp_path, "094815", {"run_id": "094814"})
    assert len(arm(tmp_path)) == 1


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_pytest_run_id_is_the_round_its_verdict_names_unbound(root)" in text
    assert "bad_pytest_run_id_is_the_round_its_verdict_names" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a pytest record names a different round than its verdict" in text
