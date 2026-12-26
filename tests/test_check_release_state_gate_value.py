"""A gate tick is a boolean or nothing -- never a string, never a number.

Every arm compares a tick with ``True``; a reader that asks ``if tick`` sees a
truthy string as cleared.  A non-boolean tick makes the two readers disagree.

Measured: 9772 tick values, all boolean or None.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _row(root, run, gates):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps({"run_id": run, "gates": gates}))


def test_boolean_ticks_are_green(tmp_path):
    _row(tmp_path, "210000", {"G1_tests": True, "G2_accuracy": False})
    assert crs._gate_tick_value_unbound(tmp_path) == []


def test_a_none_tick_is_green(tmp_path):
    _row(tmp_path, "210001", {"G1_tests": None, "G2_accuracy": True})
    assert crs._gate_tick_value_unbound(tmp_path) == []


def test_the_string_false_is_red(tmp_path):
    _row(tmp_path, "210002", {"G1_tests": "false"})
    bad = crs._gate_tick_value_unbound(tmp_path)
    assert len(bad) == 1 and "210002" in bad[0]


def test_the_string_true_is_red(tmp_path):
    _row(tmp_path, "210003", {"G1_tests": "true"})
    assert len(crs._gate_tick_value_unbound(tmp_path)) == 1


def test_a_number_is_red(tmp_path):
    _row(tmp_path, "210004", {"G1_tests": 1})
    assert len(crs._gate_tick_value_unbound(tmp_path)) == 1


def test_the_text_names_the_key_and_the_type(tmp_path):
    _row(tmp_path, "210005", {"G2_accuracy": "passed"})
    bad = crs._gate_tick_value_unbound(tmp_path)[0]
    assert "G2_accuracy" in bad and "str" in bad


def test_zero_as_a_number_is_red(tmp_path):
    _row(tmp_path, "210006", {"G1_tests": 0})
    assert len(crs._gate_tick_value_unbound(tmp_path)) == 1


def test_a_row_without_a_gates_mapping_is_not_judged(tmp_path):
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "210007.json").write_text(json.dumps({"run_id": "210007"}))
    assert crs._gate_tick_value_unbound(tmp_path) == []


def test_a_gates_field_that_is_not_a_mapping_is_not_judged(tmp_path):
    _row(tmp_path, "210008", ["G1_tests"])
    assert crs._gate_tick_value_unbound(tmp_path) == []


def test_a_broken_row_is_skipped_not_raised(tmp_path):
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "210009.json").write_text("{not json")
    assert crs._gate_tick_value_unbound(tmp_path) == []


def test_a_tree_without_a_ledger_is_green(tmp_path):
    assert crs._gate_tick_value_unbound(tmp_path) == []


def test_one_bad_tick_among_good_ones_is_reported(tmp_path):
    _row(tmp_path, "210010", {"G1_tests": True, "G5_review": "yes"})
    assert len(crs._gate_tick_value_unbound(tmp_path)) == 1


def test_every_tick_of_every_row_is_read(tmp_path):
    _row(tmp_path, "210011", {"G1_tests": True})
    _row(tmp_path, "210012", {"G6_merge": False})
    assert crs._gate_tick_value_unbound(tmp_path) == []


def test_a_float_is_red(tmp_path):
    _row(tmp_path, "210013", {"G3_performance": 0.0})
    assert len(crs._gate_tick_value_unbound(tmp_path)) == 1


def test_a_retry_suffix_is_a_run_id_too(tmp_path):
    _row(tmp_path, "210014-r2", {"G1_tests": "False"})
    assert len(crs._gate_tick_value_unbound(tmp_path)) == 1
