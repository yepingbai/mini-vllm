"""Tests for the trend board's point-sequence arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _dashboard_point_sequence_is_numbered_and_unique_unbound as arm,
)


def _write(root: Path, points, summary=None) -> None:
    d = root / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True, exist_ok=True)
    doc = {"cycles": points}
    if summary is not None:
        doc["summary"] = summary
    (d / "dashboard.json").write_text(json.dumps(doc), encoding="utf-8")


def _point(n=1, run="010008", decision="accepted"):
    return {"n": n, "run_id": run, "decision": decision, "perf_index": 1.05,
            "cumulative": 1.05}


def test_no_board_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_numbered_sequence_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_point(1), _point(2, "020000", "rejected")],
           summary={"cycles": 2, "accepted": 1})
    assert arm(tmp_path) == []


def test_a_repeated_cycle_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_point(1), _point(2, "010008")])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "twice" in rows[0]


def test_a_missing_number_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_point(1), {"run_id": "020000", "decision": "accepted"}])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "n=" in rows[0]


def test_a_number_out_of_order_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_point(1), _point(3, "020000")])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "carries n=3" in rows[0]


def test_a_summary_cycle_count_that_disagrees_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_point(1)], summary={"cycles": 7})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "7 cycles" in rows[0]


def test_a_summary_acceptance_tally_that_disagrees_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_point(1), _point(2, "020000", "rejected")],
           summary={"cycles": 2, "accepted": 2})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "accepted rounds" in rows[0]


def test_a_summary_without_tallies_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_point(1)], summary={"cumulative": 1.05})
    assert arm(tmp_path) == []


def test_an_empty_sequence_with_a_zero_summary_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [], summary={"cycles": 0, "accepted": 0})
    assert arm(tmp_path) == []


def test_cycles_of_different_shapes_still_number_from_one(tmp_path: Path) -> None:
    _write(tmp_path, [{"n": 1, "run_id": "a"}, _point(2, "b"), _point(3, "c", "timeout")])
    assert arm(tmp_path) == []


def test_a_non_dict_point_does_not_break_the_ordinals(tmp_path: Path) -> None:
    _write(tmp_path, [_point(1), "junk", _point(3, "030000")])
    assert arm(tmp_path) == []


def test_a_board_without_cycles_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True, exist_ok=True)
    (d / "dashboard.json").write_text(json.dumps({"summary": {"cycles": 3}}),
                                      encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_board_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True, exist_ok=True)
    (d / "dashboard.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_dict_document_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True, exist_ok=True)
    (d / "dashboard.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_dashboard_point_sequence_is_numbered_and_unique_unbound(root)" in text
    assert "bad_dashboard_point_sequence_is_numbered_and_unique" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "the trend board's points are not one numbered pass over distinct cycles" in text
