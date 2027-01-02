"""Tests for the cv_max reader in ``check_release_state``.

The arm judged here is
``_live_cycle_cv_max_is_the_worst_case_it_plots_unbound``: the headline noise
figure a plotted cycle carries must be the largest ``cv`` among its own cases.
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


def _cases(**cvs):
    return {
        name: {"label": name, "kind": "tok_s", "baseline": 1.0, "candidate": 1.1, "ratio": 1.1, "cv": cv}
        for name, cv in cvs.items()
    }


def _write(root, cycles=None):
    payload = {"cycles": cycles if cycles is not None else [
        {"n": 1, "run_id": "000001", "decision": "accepted", "cv_max": 0.02,
         "cases": _cases(decode_b1=0.01, decode_b8=0.02, prefill_512=0.015)},
    ]}
    target = Path(root) / "benchmarks/results/dashboard/live-cycles-data.js"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("window.__LIVE__ = " + json.dumps(payload) + ";\n", encoding="utf-8")


def _arm(root):
    return checker._live_cycle_cv_max_is_the_worst_case_it_plots_unbound(root)


def test_the_worst_case_passes(tmp_path):
    _write(tmp_path)
    assert _arm(tmp_path) == []


def test_a_cv_max_below_the_worst_case_is_reported(tmp_path):
    _write(tmp_path, [{"n": 1, "run_id": "000002", "cv_max": 0.01,
                      "cases": _cases(decode_b1=0.01, decode_b8=0.03)}])
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "000002" in bad[0]
    assert "decode_b8" in bad[0]


def test_a_cv_max_above_every_case_is_reported(tmp_path):
    _write(tmp_path, [{"n": 1, "run_id": "000003", "cv_max": 0.09,
                      "cases": _cases(decode_b1=0.01, decode_b8=0.02)}])
    assert len(_arm(tmp_path)) == 1


def test_a_missing_dashboard_file_is_not_judged(tmp_path):
    assert _arm(tmp_path) == []


def test_a_cycle_without_cv_max_is_not_judged(tmp_path):
    _write(tmp_path, [{"n": 1, "run_id": "000004", "cases": _cases(decode_b1=0.01)}])
    assert _arm(tmp_path) == []


def test_a_null_cv_max_is_not_judged(tmp_path):
    _write(tmp_path, [{"n": 1, "run_id": "000005", "cv_max": None,
                      "cases": _cases(decode_b1=0.01)}])
    assert _arm(tmp_path) == []


def test_a_boolean_cv_max_is_not_judged(tmp_path):
    _write(tmp_path, [{"n": 1, "run_id": "000006", "cv_max": True,
                      "cases": _cases(decode_b1=0.01)}])
    assert _arm(tmp_path) == []


def test_a_cv_max_over_no_cases_is_reported(tmp_path):
    _write(tmp_path, [{"n": 1, "run_id": "000007", "cv_max": 0.01, "cases": {}}])
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "carries a cv" in bad[0]


def test_a_cv_max_over_cases_without_cv_is_reported(tmp_path):
    _write(tmp_path, [{"n": 1, "run_id": "000008", "cv_max": 0.01,
                      "cases": {"decode_b1": {"ratio": 1.1}}}])
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "carries a cv" in bad[0]


def test_a_case_with_a_textual_cv_does_not_set_the_maximum(tmp_path):
    _write(tmp_path, [{"n": 1, "run_id": "000009", "cv_max": 0.01,
                      "cases": _cases(decode_b1=0.01, decode_b8="0.5")}])
    assert _arm(tmp_path) == []


def test_the_worst_case_is_reported_by_name(tmp_path):
    _write(tmp_path, [{"n": 1, "run_id": "000010", "cv_max": 0.005,
                      "cases": _cases(prefill_512=0.04, decode_b1=0.01)}])
    bad = _arm(tmp_path)
    assert "prefill_512" in bad[0]


def test_a_document_without_a_cycles_list_is_reported(tmp_path):
    target = Path(tmp_path) / "benchmarks/results/dashboard/live-cycles-data.js"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("window.__LIVE__ = {};\n", encoding="utf-8")
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "no cycles list" in bad[0]


def test_the_real_archive_still_passes(tmp_path):
    assert _arm(ROOT) == []
