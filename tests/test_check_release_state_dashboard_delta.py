"""Tests for the arm that recomputes the dashboard's delta strings."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_dashboard_delta_is_the_ratio_of_the_numbers_beside_it_unbound"


def _module():
    spec = importlib.util.spec_from_file_location(
        "release_state_under_test", ROOT / "scripts" / "check_release_state.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _board(first_b8: float = 38.209, last_b8: float = 78.764,
           delta: str = "+106.1% vs #1") -> dict:
    return {
        "summary": {
            "cycles": 2,
            "b1": 15.9,
            "b8": last_b8,
            "prefill_ms": 901.6,
            "b8_delta": delta,
        },
        "cycles": [
            {"n": 1, "run_id": "20261130-004831", "b1": 5.5, "b8": first_b8,
             "prefill_ms": 1387.7},
            {"n": 2, "run_id": "010008", "b1": 15.9, "b8": last_b8,
             "prefill_ms": 901.6},
        ],
    }


def _root(tmp_path: Path, board: object | None = None) -> Path:
    results = tmp_path / "benchmarks" / "results" / "dashboard"
    results.mkdir(parents=True, exist_ok=True)
    if board is None:
        return tmp_path
    (results / "dashboard.json").write_text(json.dumps(board), encoding="utf-8")
    return tmp_path


def test_a_delta_of_its_own_series_is_silent(arm, tmp_path):
    assert arm(_root(tmp_path, _board())) == []


def test_a_percentage_that_drifted_breaks(arm, tmp_path):
    assert len(arm(_root(tmp_path, _board(delta="+106.9% vs #1")))) == 1


def test_a_percentage_from_the_previous_series_breaks(arm, tmp_path):
    assert len(arm(_root(tmp_path, _board(delta="+189.7% vs #1")))) == 1


def test_a_negative_change_must_carry_its_sign(arm, tmp_path):
    board = _board()
    board["summary"]["b8"] = 19.1
    board["summary"]["b8_delta"] = "-50.0% vs #1"
    assert arm(_root(tmp_path, board)) == []


def test_a_positive_sign_on_a_falling_series_breaks(arm, tmp_path):
    board = _board()
    board["summary"]["b8"] = 19.1
    board["summary"]["b8_delta"] = "+50.0% vs #1"
    assert len(arm(_root(tmp_path, board))) == 1


def test_a_flat_series_states_zero(arm, tmp_path):
    board = _board()
    board["summary"]["b8"] = 38.2
    board["summary"]["b8_delta"] = "+0.0% vs #1"
    assert arm(_root(tmp_path, board)) == []


def test_the_rounding_is_one_decimal(arm, tmp_path):
    board = _board(first_b8=38.2, last_b8=38.24, delta="+0.1% vs #1")
    assert arm(_root(tmp_path, board)) == []


def test_the_rounding_is_not_looser_than_a_tenth(arm, tmp_path):
    board = _board(first_b8=38.2, last_b8=38.24, delta="+0.2% vs #1")
    assert len(arm(_root(tmp_path, board))) == 1


def test_a_delta_naming_a_cycle_the_board_does_not_plot_breaks(arm, tmp_path):
    assert len(arm(_root(tmp_path, _board(delta="+106.1% vs #7")))) == 1


def test_the_break_names_the_stated_string(arm, tmp_path):
    message = arm(_root(tmp_path, _board(delta="+106.9% vs #1")))[0]
    assert "+106.9% vs #1" in message


def test_the_break_names_the_percentage_it_computed(arm, tmp_path):
    message = arm(_root(tmp_path, _board(delta="+106.9% vs #1")))[0]
    assert "+106.1%" in message


def test_the_break_names_the_series(arm, tmp_path):
    message = arm(_root(tmp_path, _board(delta="+106.9% vs #1")))[0]
    assert "b8_delta" in message


def test_a_delta_without_the_expected_shape_is_skipped(arm, tmp_path):
    assert arm(_root(tmp_path, _board(delta="a lot vs #1"))) == []


def test_a_series_that_is_not_a_number_is_skipped(arm, tmp_path):
    board = _board()
    board["summary"]["b8"] = "lots"
    assert arm(_root(tmp_path, board)) == []


def test_a_board_without_cycles_is_silent(arm, tmp_path):
    board = _board()
    board["cycles"] = []
    assert arm(_root(tmp_path, board)) == []


def test_a_missing_board_is_silent(arm, tmp_path):
    assert arm(_root(tmp_path, None)) == []


def test_the_boards_hold_their_own_percentages_and_the_arm_is_wired(arm):
    assert arm(ROOT) == []
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_dashboard_delta_is_the_ratio_beside_it = "
        "_dashboard_delta_is_the_ratio_of_the_numbers_beside_it_unbound(root)\n"
    ) in source
    assert "a dashboard quotes a delta its own series does not show: " in source
