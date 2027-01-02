"""Tests for the gate's measured-cases-are-its-configured-cases arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_metrics_cover_the_cases_it_was_configured_for_unbound as arm,
)

_CASES = ["decode_b1", "decode_b8", "prefill_512"]


def _write(
    root: Path,
    configured: object = None,
    measured: object = None,
    name: str = "010101",
) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    cases = _CASES if configured is None else configured
    blocks = {case: {} for case in _CASES} if measured is None else measured
    (folder / "comparison.json").write_text(
        json.dumps({"config": {"cases": cases}, "metrics": blocks}),
        encoding="utf-8",
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_matching_cases_are_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_reordered_cases_are_silent(tmp_path: Path) -> None:
    _write(tmp_path, measured={"prefill_512": {}, "decode_b8": {}, "decode_b1": {}})
    assert arm(tmp_path) == []


def test_a_dropped_case_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, measured={"decode_b1": {}, "decode_b8": {}})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/010101/comparison.json" in rows[0]
    assert "measured 2 case(s) but configured 3" in rows[0]
    assert "no numbers for prefill_512" in rows[0]


def test_an_unconfigured_case_is_reported(tmp_path: Path) -> None:
    _write(
        tmp_path,
        measured={"decode_b1": {}, "decode_b8": {}, "prefill_512": {}, "prefill_128": {}},
    )
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "numbers for prefill_128" in rows[0]


def test_both_directions_are_reported(tmp_path: Path) -> None:
    _write(tmp_path, measured={"decode_b1": {}, "prefill_128": {}})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "no numbers for decode_b8,prefill_512" in rows[0]
    assert "numbers for prefill_128" in rows[0]


def test_one_case_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, configured=["decode_b8"], measured={"decode_b1": {}})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "measured 1 case(s) but configured 1" in rows[0]


def test_every_offending_gate_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, measured={"decode_b1": {}}, name="010101")
    _write(tmp_path, measured={"decode_b8": {}}, name="020202")
    rows = arm(tmp_path)
    assert len(rows) == 2


def test_a_gate_without_metrics_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "030303"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"config": {"cases": list(_CASES)}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_gate_without_config_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "040404"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"metrics": {"decode_b8": {}}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_config_whose_cases_are_not_a_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, configured="decode_b8")
    assert arm(tmp_path) == []


def test_an_empty_case_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, configured=[])
    assert arm(tmp_path) == []


def test_a_case_name_that_is_not_text_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, configured=[1, 2, 3])
    assert arm(tmp_path) == []


def test_an_empty_case_name_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, configured=[""])
    assert arm(tmp_path) == []


def test_a_metrics_block_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, measured=["decode_b8"])
    assert arm(tmp_path) == []


def test_a_config_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "050505"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"config": [], "metrics": {"decode_b8": {}}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "060606"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "070707"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_metrics_cover_the_cases_it_was_configured_for_unbound(root)" in text
    assert "bad_gate_metrics_cover_the_cases_it_was_configured_for" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "measured cases are not the cases it configured" in text
