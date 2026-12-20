"""Tests for the trend board's cumulative-chain arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _dashboard_cumulative_is_the_product_of_its_chain_unbound as arm,
)


def _write(root: Path, points, summary=None) -> None:
    d = root / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True, exist_ok=True)
    doc = {"cycles": points}
    if summary is not None:
        doc["summary"] = summary
    (d / "dashboard.json").write_text(json.dumps(doc), encoding="utf-8")


def _point(run="010008", decision="accepted", ratio=1.05, cumulative=1.05):
    return {
        "n": 1,
        "run_id": run,
        "decision": decision,
        "perf_index": ratio,
        "cumulative": cumulative,
    }


def test_no_board_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_true_chain_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_point(), _point(run="020000", ratio=1.1, cumulative=1.155)],
           summary={"cumulative": 1.155})
    assert arm(tmp_path) == []


def test_a_cumulative_that_skips_a_ratio_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_point(), _point(run="020000", ratio=1.1, cumulative=1.05)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "multiply to" in rows[0]


def test_a_point_without_a_cumulative_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [{"n": 1, "run_id": "010008", "decision": "accepted",
                       "perf_index": 1.05}])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "no numeric cumulative" in rows[0]


def test_a_rejected_round_does_not_move_the_product(tmp_path: Path) -> None:
    _write(tmp_path, [
        _point(),
        _point(run="020000", decision="rejected", ratio=3.0, cumulative=1.05),
    ])
    assert arm(tmp_path) == []


def test_a_rejected_round_with_a_stale_cumulative_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [
        _point(),
        _point(run="020000", decision="rejected", ratio=3.0, cumulative=3.15),
    ])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "020000" in rows[0]


def test_a_summary_that_disagrees_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_point()], summary={"cumulative": 9.0})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "summary" in rows[0]


def test_a_summary_without_a_figure_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_point()], summary={"cycles": 1})
    assert arm(tmp_path) == []


def test_an_acceptance_without_a_ratio_leaves_the_product_alone(tmp_path: Path) -> None:
    _write(tmp_path, [{"n": 1, "run_id": "010008", "decision": "accepted",
                       "perf_index": None, "cumulative": 1.0}])
    assert arm(tmp_path) == []


def test_a_float_sum_that_is_off_by_a_hair_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_point(ratio=0.1 + 0.2, cumulative=0.30000000000000004)])
    assert arm(tmp_path) == []


def test_a_board_without_cycles_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True, exist_ok=True)
    (d / "dashboard.json").write_text(json.dumps({"summary": {"cumulative": 2.0}}),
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


def test_a_non_dict_point_is_skipped(tmp_path: Path) -> None:
    _write(tmp_path, ["junk", _point()])
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_dashboard_cumulative_is_the_product_of_its_chain_unbound(root)" in text
    assert "bad_dashboard_cumulative_is_the_product_of_its_chain" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "the trend board's running product is not the product of its own points" in text
