"""Tests for the ratio reader in ``check_release_state``.

The arm judged here is
``_live_case_ratio_is_recomputable_from_its_own_readings_unbound``: a plotted
case's ratio must be the one its own baseline and candidate make, in the
direction its kind names.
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


def _case(kind="tok_s", baseline=100.0, candidate=110.0, ratio=None):
    if ratio is None:
        ratio = candidate / baseline if kind == "tok_s" else baseline / candidate
    return {"label": "x", "kind": kind, "baseline": baseline, "candidate": candidate, "ratio": ratio}


def _write(root, cases=None):
    payload = {"cycles": [{"n": 1, "run_id": "000001", "cases": cases if cases is not None else {
        "decode_b8": _case("tok_s"), "prefill_512": _case("ttft")}}]}
    target = Path(root) / "benchmarks/results/dashboard/live-cycles-data.js"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("window.__LIVE__ = " + json.dumps(payload) + ";\n", encoding="utf-8")


def _arm(root):
    return checker._live_case_ratio_is_recomputable_from_its_own_readings_unbound(root)


def test_both_directions_pass(tmp_path):
    _write(tmp_path)
    assert _arm(tmp_path) == []


def test_a_tok_s_ratio_below_the_pair_is_reported(tmp_path):
    _write(tmp_path, {"decode_b8": _case("tok_s", ratio=1.0)})
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "decode_b8" in bad[0]


def test_a_ttft_ratio_that_inverts_the_direction_is_reported(tmp_path):
    _write(tmp_path, {"prefill_512": _case("ttft", baseline=900.0, candidate=1000.0, ratio=1000.0 / 900.0)})
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "prefill_512" in bad[0]


def test_a_ttft_speed_up_passes(tmp_path):
    _write(tmp_path, {"prefill_512": _case("ttft", baseline=1000.0, candidate=900.0)})
    assert _arm(tmp_path) == []


def test_a_missing_dashboard_file_is_not_judged(tmp_path):
    assert _arm(tmp_path) == []


def test_a_case_without_a_ratio_is_not_judged(tmp_path):
    case = _case("tok_s")
    case.pop("ratio")
    _write(tmp_path, {"decode_b8": case})
    assert _arm(tmp_path) == []


def test_a_case_without_a_baseline_is_not_judged(tmp_path):
    case = _case("tok_s")
    case.pop("baseline")
    _write(tmp_path, {"decode_b8": case})
    assert _arm(tmp_path) == []


def test_a_textual_ratio_is_not_judged(tmp_path):
    _write(tmp_path, {"decode_b8": _case("tok_s", ratio="1.1")})
    assert _arm(tmp_path) == []


def test_an_unnamed_kind_is_not_judged(tmp_path):
    _write(tmp_path, {"decode_b8": _case(kind="other", ratio=99.0)})
    assert _arm(tmp_path) == []


def test_a_zero_candidate_is_not_judged(tmp_path):
    _write(tmp_path, {"decode_b8": _case("tok_s", candidate=0.0, ratio=1.0)})
    assert _arm(tmp_path) == []


def test_a_case_without_readings_is_not_judged(tmp_path):
    _write(tmp_path, {"decode_b8": {"label": "x", "kind": "tok_s"}})
    assert _arm(tmp_path) == []


def test_a_document_without_a_cycles_list_is_reported(tmp_path):
    target = Path(tmp_path) / "benchmarks/results/dashboard/live-cycles-data.js"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("window.__LIVE__ = {};\n", encoding="utf-8")
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "no cycles list" in bad[0]


def test_the_real_archive_still_passes(tmp_path):
    assert _arm(ROOT) == []
