"""A gate comparison's prefill case files no decode rate and its overall rate as primary."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "check_release_state", ROOT / "scripts" / "check_release_state.py"
)
assert SPEC is not None and SPEC.loader is not None
crs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(crs)

ARM = crs._a_comparison_prefill_cases_file_no_decode_rate_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _side(primary, overall, decode=None):
    return {"primary_tok_s": primary, "out_tok_s": overall, "decode_tok_s": decode}


def test_a_prefill_side_with_a_null_decode_rate_passes(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {"baseline": _side(0.75, 0.75, None)}}})
    assert ARM(tmp_path) == []


def test_a_prefill_side_without_the_key_passes(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {"baseline": {"primary_tok_s": 0.75, "out_tok_s": 0.75}}}})
    assert ARM(tmp_path) == []


def test_a_prefill_side_with_a_decode_rate_breaks(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {"baseline": _side(0.75, 0.75, 12.0)}}})
    assert ARM(tmp_path) == [
        "r1: the baseline of prefill_512 files a decode rate of 12.0 tok/s "
        "on a prefill case, which decodes nothing"
    ]


def test_a_candidate_with_a_decode_rate_breaks(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {"candidate": _side(0.75, 0.75, 0.0)}}})
    assert len(ARM(tmp_path)) == 1


def test_a_primary_rate_off_the_overall_rate_breaks(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {"baseline": _side(0.80, 0.75)}}})
    assert ARM(tmp_path) == [
        "r1: the baseline of prefill_512 files a primary rate of 0.8 tok/s "
        "where its overall rate is 0.75 tok/s"
    ]


def test_a_difference_within_the_tolerance_passes(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {"baseline": _side(0.75 * (1 + 1e-15), 0.75)}}})
    assert ARM(tmp_path) == []


def test_a_difference_beyond_the_tolerance_breaks(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {"baseline": _side(0.75 * (1 + 1e-9), 0.75)}}})
    assert len(ARM(tmp_path)) == 1


def test_a_decode_case_is_not_judged(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": {"baseline": _side(80.0, 60.0, 80.0)}}})
    assert ARM(tmp_path) == []


def test_a_side_without_a_primary_rate_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {"baseline": {"out_tok_s": 0.75}}}})
    assert ARM(tmp_path) == []


def test_a_side_without_an_overall_rate_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {"baseline": {"primary_tok_s": 0.75}}}})
    assert ARM(tmp_path) == []


def test_a_primary_rate_that_is_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {"baseline": _side("0.75", 0.75)}}})
    assert ARM(tmp_path) == []


def test_a_non_finite_overall_rate_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {"baseline": _side(float("nan"), float("nan"))}}})
    assert ARM(tmp_path) == []


def test_two_zero_rates_match(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {"baseline": _side(0.0, 0.0)}}})
    assert ARM(tmp_path) == []


def test_a_side_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {"baseline": 0.75}}})
    assert ARM(tmp_path) == []


def test_a_comparison_without_metrics_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {}})
    assert ARM(tmp_path) == []


def test_a_case_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": 0.75}})
    assert ARM(tmp_path) == []


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
