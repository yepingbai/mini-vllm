"""Tests for the archived gate round-record arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_round_records_unbound as arm  # noqa: E402


def _round(index: int, **extra) -> dict:
    record = {
        "round": index,
        "order": "ABBA",
        "start_order": "candidate",
        "perf_index": 1.0,
        "decode_b1": {"ratio_tok_s": 1.0},
        "decode_b8": {"ratio_tok_s": 1.0},
        "prefill_512": {"ratio_ttft": 1.0},
    }
    record.update(extra)
    return record


def _gate(root: Path, run: str, rounds, configured=...) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    payload = {"run_id": run}
    if rounds is not ...:
        payload["rounds"] = rounds
    if configured is not ...:
        payload["config"] = {"rounds": configured}
    (gates / "comparison.json").write_text(json.dumps(payload), encoding="utf-8")
    return root


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_configured_rounds_recorded_in_order_are_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "133248", [_round(1), _round(2), _round(3), _round(4)], configured=4)
    assert arm(tmp_path) == []


def test_a_file_without_rounds_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "054005", ...)
    assert arm(tmp_path) == []


def test_an_empty_round_list_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "054005", [], configured=4)
    assert arm(tmp_path) == []


def test_a_config_without_a_round_count_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "054005", [_round(1)], configured=...)
    assert arm(tmp_path) == []


def test_a_non_mapping_round_is_not_judged_for_its_cases(tmp_path: Path) -> None:
    _gate(tmp_path, "133248", [_round(1, round=1)], configured=1)
    assert arm(tmp_path) == []


def test_fewer_rounds_than_configured_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "133248", [_round(1), _round(2)], configured=4)
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "133248" in problems[0] and "2 round(s)" in problems[0] and "4" in problems[0]


def test_more_rounds_than_configured_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "133248", [_round(i) for i in (1, 2, 3)], configured=2)
    problems = arm(tmp_path)
    assert len(problems) == 1 and "3 round(s)" in problems[0]


def test_misnumbered_rounds_are_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "133248", [_round(1), _round(3)], configured=2)
    problems = arm(tmp_path)
    assert len(problems) == 1 and "numbers its rounds 1,3" in problems[0]


def test_rounds_starting_at_zero_are_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "133248", [_round(0), _round(1)], configured=2)
    problems = arm(tmp_path)
    assert len(problems) == 1 and "0,1" in problems[0]


def test_a_round_missing_a_case_is_reported(tmp_path: Path) -> None:
    record = _round(1)
    del record["decode_b8"]
    _gate(tmp_path, "133248", [record], configured=1)
    problems = arm(tmp_path)
    assert len(problems) == 1 and "round 1 does not name decode_b8" in problems[0]


def test_a_round_missing_two_cases_names_both(tmp_path: Path) -> None:
    record = _round(1)
    del record["decode_b1"]
    del record["prefill_512"]
    _gate(tmp_path, "133248", [record], configured=1)
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "decode_b1" in problems[0] and "prefill_512" in problems[0]


def test_a_round_record_that_is_not_a_mapping_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "133248", [_round(1), "round two"], configured=2)
    problems = arm(tmp_path)
    assert len(problems) == 1 and "not a mapping" in problems[0]


def test_the_count_is_judged_before_the_numbering(tmp_path: Path) -> None:
    _gate(tmp_path, "133248", [_round(1), _round(2), _round(3)], configured=4)
    problems = arm(tmp_path)
    assert len(problems) == 1 and "round(s)" in problems[0] and "numbers" not in problems[0]


def test_the_real_archive_records_the_rounds_it_configured(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    if not (root / "benchmarks" / "results" / "gates").is_dir():
        return
    assert arm(root) == []
