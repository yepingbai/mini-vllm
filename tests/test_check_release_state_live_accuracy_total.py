"""Tests for the accuracy-denominator reader in ``check_release_state``.

The arm judged here is
``_live_cycle_accuracy_total_is_the_golden_sweep_unbound``: the denominator a
plotted cycle divides its accuracy by must be the number of cases the golden set
holds.
"""

import json
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

GOLDEN_CASES = [{"id": f"acc-0{i}", "prompt": "p", "expected_token_ids": [1]} for i in range(1, 13)]


def _load_checker():
    spec = spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()


def _write(root, accuracy=None, golden=GOLDEN_CASES):
    golden_path = Path(root) / "benchmarks/golden/golden.json"
    golden_path.parent.mkdir(parents=True, exist_ok=True)
    golden_path.write_text(json.dumps({"accuracy_cases": golden, "perf_cases": []}), encoding="utf-8")
    cycle = {"n": 1, "run_id": "000001"}
    if accuracy is not False:
        cycle["accuracy"] = accuracy if accuracy is not None else {"exact": 12, "total": 12, "passed": True}
    payload = {"cycles": [cycle]}
    target = Path(root) / "benchmarks/results/dashboard/live-cycles-data.js"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("window.__LIVE__ = " + json.dumps(payload) + ";\n", encoding="utf-8")


def _arm(root):
    return checker._live_cycle_accuracy_total_is_the_golden_sweep_unbound(root)


def test_the_golden_denominator_passes(tmp_path):
    _write(tmp_path)
    assert _arm(tmp_path) == []


def test_a_larger_denominator_is_reported(tmp_path):
    _write(tmp_path, {"exact": 12, "total": 14, "passed": True})
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "000001" in bad[0]
    assert "14" in bad[0]


def test_a_smaller_denominator_is_reported(tmp_path):
    _write(tmp_path, {"exact": 8, "total": 8})
    assert len(_arm(tmp_path)) == 1


def test_a_cycle_without_an_accuracy_block_is_not_judged(tmp_path):
    _write(tmp_path, False)
    assert _arm(tmp_path) == []


def test_a_null_denominator_is_not_judged(tmp_path):
    _write(tmp_path, {"exact": 12, "total": None})
    assert _arm(tmp_path) == []


def test_a_boolean_denominator_is_not_judged(tmp_path):
    _write(tmp_path, {"exact": 1, "total": True})
    assert _arm(tmp_path) == []


def test_a_textual_denominator_is_not_judged(tmp_path):
    _write(tmp_path, {"exact": 12, "total": "12"})
    assert _arm(tmp_path) == []


def test_a_missing_golden_set_is_not_judged(tmp_path):
    target = Path(tmp_path) / "benchmarks/results/dashboard/live-cycles-data.js"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text('window.__LIVE__ = {"cycles": [{"run_id": "1", "accuracy": {"total": 99}}]};\n',
                      encoding="utf-8")
    assert _arm(tmp_path) == []


def test_an_empty_golden_set_is_not_judged(tmp_path):
    _write(tmp_path, {"exact": 12, "total": 99}, golden=[])
    assert _arm(tmp_path) == []


def test_a_golden_set_of_another_length_moves_the_bar(tmp_path):
    _write(tmp_path, {"exact": 2, "total": 2}, golden=GOLDEN_CASES[:2])
    assert _arm(tmp_path) == []


def test_a_document_without_a_cycles_list_is_reported(tmp_path):
    golden_path = Path(tmp_path) / "benchmarks/golden/golden.json"
    golden_path.parent.mkdir(parents=True, exist_ok=True)
    golden_path.write_text(json.dumps({"accuracy_cases": GOLDEN_CASES}), encoding="utf-8")
    target = Path(tmp_path) / "benchmarks/results/dashboard/live-cycles-data.js"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("window.__LIVE__ = {};\n", encoding="utf-8")
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "no cycles list" in bad[0]


def test_a_missing_dashboard_file_is_not_judged(tmp_path):
    golden_path = Path(tmp_path) / "benchmarks/golden/golden.json"
    golden_path.parent.mkdir(parents=True, exist_ok=True)
    golden_path.write_text(json.dumps({"accuracy_cases": GOLDEN_CASES}), encoding="utf-8")
    assert _arm(tmp_path) == []


def test_the_real_archive_still_passes(tmp_path):
    assert _arm(ROOT) == []
