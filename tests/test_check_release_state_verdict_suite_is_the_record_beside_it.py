"""Tests for the verdict-suite-is-the-record-beside-it arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _verdict_suite_is_the_record_beside_it_unbound as arm  # noqa: E402


def _round(root: Path, run: str, verdict="no_gate.json", suite=None, report=None) -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    doc = {"run_id": run}
    if suite is not None:
        doc["test_suite"] = suite
    (gate / verdict).write_text(json.dumps(doc), encoding="utf-8")
    if report is not None:
        (gate / "pytest.json").write_text(json.dumps(report), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_verdict_repeating_the_report_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "200647", suite={"files": 303, "passed": 4765, "failed": 0},
           report={"files": 303, "passed": 4765, "failed": 0})
    assert arm(tmp_path) == []


def test_a_gate_verdict_is_read_too(tmp_path: Path) -> None:
    _round(tmp_path, "200647", verdict="gate.json",
           suite={"files": 303, "passed": 4765, "failed": 0},
           report={"files": 303, "passed": 4765, "failed": 0})
    assert arm(tmp_path) == []


def test_a_pass_count_the_report_does_not_repeat_is_one_finding(tmp_path: Path) -> None:
    _round(tmp_path, "200647", suite={"passed": 4765}, report={"passed": 4760})
    found = arm(tmp_path)
    assert len(found) == 1
    assert "passed=4765" in found[0]
    assert "4760" in found[0]


def test_a_failed_count_the_report_contradicts_is_one_finding(tmp_path: Path) -> None:
    _round(tmp_path, "200647", suite={"failed": 0}, report={"failed": 3})
    found = arm(tmp_path)
    assert len(found) == 1
    assert "failed=0" in found[0]


def test_a_file_count_the_report_contradicts_is_one_finding(tmp_path: Path) -> None:
    _round(tmp_path, "200647", suite={"files": 303}, report={"files": 302})
    assert len(arm(tmp_path)) == 1


def test_every_contradicted_count_is_its_own_finding(tmp_path: Path) -> None:
    _round(tmp_path, "200647", suite={"files": 303, "passed": 1, "failed": 0},
           report={"files": 302, "passed": 2, "failed": 0})
    assert len(arm(tmp_path)) == 2


def test_a_count_only_one_side_states_is_silence(tmp_path: Path) -> None:
    _round(tmp_path, "200647", suite={"files": 303}, report={"passed": 4765})
    assert arm(tmp_path) == []


def test_a_prose_suite_is_silence(tmp_path: Path) -> None:
    _round(tmp_path, "200647", suite="green everywhere", report={"passed": 1})
    assert arm(tmp_path) == []


def test_no_suite_block_is_silence(tmp_path: Path) -> None:
    _round(tmp_path, "200647", report={"passed": 1})
    assert arm(tmp_path) == []


def test_no_report_beside_the_verdict_is_silence(tmp_path: Path) -> None:
    _round(tmp_path, "200647", suite={"passed": 4765})
    assert arm(tmp_path) == []


def test_a_non_integer_count_is_silence(tmp_path: Path) -> None:
    _round(tmp_path, "200647", suite={"passed": 4765}, report={"passed": "4765"})
    assert arm(tmp_path) == []


def test_a_boolean_is_not_a_count(tmp_path: Path) -> None:
    _round(tmp_path, "200647", suite={"passed": True}, report={"passed": 1})
    assert arm(tmp_path) == []


def test_the_grandfather_set_is_the_measured_drift() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        'VERDICT_SUITE_GRANDFATHERED = frozenset({"001511", "010139", "024007", '
        '"065557", "214206"})' in text
    )


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_verdict_suite_is_the_record_beside_it_unbound(root)" in text
    assert "bad_verdict_suite_is_the_record_beside_it" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a verdict's suite is not the report beside it" in text
