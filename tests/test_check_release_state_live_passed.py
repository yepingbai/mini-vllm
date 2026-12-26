"""Tests for the passed-flag reader in ``check_release_state``.

The arm judged here is ``_live_accuracy_passed_is_its_own_fraction_unbound``: the
boolean a plotted round carries must be the one its own ``exact``/``total`` pair
makes.
"""

import json
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_checker():
    spec = spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()


def _write(root, accuracy=None, cycles=None):
    payload = {"cycles": cycles if cycles is not None else [
        {"n": 1, "run_id": "000001",
         "accuracy": accuracy if accuracy is not None else {"exact": 12, "total": 12, "passed": True}},
    ]}
    target = Path(root) / "benchmarks/results/dashboard/live-cycles-data.js"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("window.__LIVE__ = " + json.dumps(payload) + ";\n", encoding="utf-8")


def _arm(root):
    return checker._live_accuracy_passed_is_its_own_fraction_unbound(root)


def test_a_whole_fraction_passes(tmp_path):
    _write(tmp_path)
    assert _arm(tmp_path) == []


def test_a_partial_fraction_marked_passed_is_reported(tmp_path):
    _write(tmp_path, {"exact": 11, "total": 12, "passed": True})
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "11/12" in bad[0]


def test_a_whole_fraction_marked_failed_is_reported(tmp_path):
    _write(tmp_path, {"exact": 12, "total": 12, "passed": False})
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "000001" in bad[0]


def test_a_cycle_without_an_accuracy_block_is_not_judged(tmp_path):
    _write(tmp_path, cycles=[{"n": 1, "run_id": "000002"}])
    assert _arm(tmp_path) == []


def test_a_missing_flag_is_not_judged(tmp_path):
    _write(tmp_path, {"exact": 11, "total": 12})
    assert _arm(tmp_path) == []


def test_a_null_flag_is_not_judged(tmp_path):
    _write(tmp_path, {"exact": 11, "total": 12, "passed": None})
    assert _arm(tmp_path) == []


def test_a_textual_exact_is_not_judged(tmp_path):
    _write(tmp_path, {"exact": "12", "total": 12, "passed": True})
    assert _arm(tmp_path) == []


def test_a_boolean_exact_is_not_judged(tmp_path):
    _write(tmp_path, {"exact": True, "total": 1, "passed": True})
    assert _arm(tmp_path) == []


def test_a_missing_total_is_not_judged(tmp_path):
    _write(tmp_path, {"exact": 12, "passed": True})
    assert _arm(tmp_path) == []


def test_a_missing_dashboard_file_is_not_judged(tmp_path):
    assert _arm(tmp_path) == []


def test_a_document_without_a_cycles_list_is_reported(tmp_path):
    target = Path(tmp_path) / "benchmarks/results/dashboard/live-cycles-data.js"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("window.__LIVE__ = {};\n", encoding="utf-8")
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "no cycles list" in bad[0]


def test_every_cycle_is_read(tmp_path):
    _write(tmp_path, cycles=[
        {"n": 1, "run_id": "000003", "accuracy": {"exact": 12, "total": 12, "passed": True}},
        {"n": 2, "run_id": "000004", "accuracy": {"exact": 3, "total": 12, "passed": True}},
    ])
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "000004" in bad[0]


def test_the_real_archive_still_passes(tmp_path):
    assert _arm(ROOT) == []
