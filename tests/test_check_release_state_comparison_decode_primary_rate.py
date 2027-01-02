"""A gate comparison's decode cases file the decode rate as the primary rate."""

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

ARM = crs._a_comparison_decode_cases_file_their_decode_rate_as_the_primary_rate_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _side(primary, rate):
    return {"primary_tok_s": primary, "decode_tok_s": rate}


def test_a_matching_decode_case_passes(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": {"baseline": _side(80.0, 80.0)}}})
    assert ARM(tmp_path) == []


def test_a_matching_b1_case_passes(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b1": {"candidate": _side(12.5, 12.5)}}})
    assert ARM(tmp_path) == []


def test_a_primary_rate_off_the_decode_rate_breaks(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": {"baseline": _side(81.0, 80.0)}}})
    assert ARM(tmp_path) == [
        "r1: the baseline of decode_b8 files a primary rate of 81.0 tok/s "
        "where its decode rate is 80.0 tok/s"
    ]


def test_a_candidate_break_is_reported(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b1": {"candidate": _side(1.0, 2.0)}}})
    assert len(ARM(tmp_path)) == 1


def test_a_difference_within_the_tolerance_passes(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": {"baseline": _side(80.0 * (1 + 1e-15), 80.0)}}})
    assert ARM(tmp_path) == []


def test_a_difference_beyond_the_tolerance_breaks(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": {"baseline": _side(80.0 * (1 + 1e-9), 80.0)}}})
    assert len(ARM(tmp_path)) == 1


def test_a_prefill_case_is_not_judged(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {"baseline": _side(500.0, 80.0)}}})
    assert ARM(tmp_path) == []


def test_a_side_without_a_primary_rate_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": {"baseline": {"decode_tok_s": 80.0}}}})
    assert ARM(tmp_path) == []


def test_a_side_without_a_decode_rate_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": {"baseline": {"primary_tok_s": 80.0}}}})
    assert ARM(tmp_path) == []


def test_a_primary_rate_that_is_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": {"baseline": _side("80", 80.0)}}})
    assert ARM(tmp_path) == []


def test_a_decode_rate_that_is_none_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": {"baseline": _side(80.0, None)}}})
    assert ARM(tmp_path) == []


def test_a_non_finite_rate_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": {"baseline": _side(float("inf"), 80.0)}}})
    assert ARM(tmp_path) == []


def test_two_zero_rates_match(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": {"baseline": _side(0.0, 0.0)}}})
    assert ARM(tmp_path) == []


def test_a_zero_decode_rate_against_a_nonzero_primary_breaks(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": {"baseline": _side(3.0, 0.0)}}})
    assert len(ARM(tmp_path)) == 1


def test_a_side_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": {"baseline": 80.0}}})
    assert ARM(tmp_path) == []


def test_a_comparison_without_metrics_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {}})
    assert ARM(tmp_path) == []


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
