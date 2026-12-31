"""A gate comparison's case ratio is the ratio of the rates it files."""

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

ARM = crs._a_comparison_ratios_follow_the_rates_it_files_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(metrics):
    return {"metrics": metrics}


def _case(ratio, base, cand, case_extra=None):
    entry = {
        "ratio_tok_s": ratio,
        "baseline": {"primary_tok_s": base},
        "candidate": {"primary_tok_s": cand},
    }
    if case_extra:
        entry.update(case_extra)
    return entry


def test_a_ratio_that_follows_its_rates_passes(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": _case(1.25, 80.0, 100.0)}))
    assert ARM(tmp_path) == []


def test_a_ratio_that_is_too_high_breaks(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": _case(1.5, 80.0, 100.0)}))
    assert ARM(tmp_path) == ["r1: files a ratio of 1.5 for decode_b8 where its own rates give 1.25"]


def test_a_ratio_that_is_too_low_breaks(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": _case(1.0, 80.0, 100.0)}))
    assert ARM(tmp_path) == ["r1: files a ratio of 1.0 for decode_b8 where its own rates give 1.25"]


def test_a_ratio_of_zero_breaks_when_the_rates_do_not_give_zero(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b1": _case(0.0, 40.0, 60.0)}))
    assert ARM(tmp_path) == ["r1: files a ratio of 0.0 for decode_b1 where its own rates give 1.5"]


def test_a_ratio_of_zero_passes_when_the_candidate_rate_is_zero(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b1": _case(0.0, 40.0, 0.0)}))
    assert ARM(tmp_path) == []


def test_a_ratio_matching_within_the_tolerance_passes(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": _case(1.25 + 1e-12, 80.0, 100.0)}))
    assert ARM(tmp_path) == []


def test_a_ratio_off_by_more_than_the_tolerance_breaks(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": _case(1.25 + 1e-6, 80.0, 100.0)}))
    assert len(ARM(tmp_path)) == 1


def test_a_null_ratio_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"prefill_512": _case(None, 0.87, 1.11)}))
    assert ARM(tmp_path) == []


def test_a_ratio_that_is_not_a_number_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": _case("1.25", 80.0, 100.0)}))
    assert ARM(tmp_path) == []


def test_a_baseline_rate_that_is_not_a_number_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": _case(1.25, None, 100.0)}))
    assert ARM(tmp_path) == []


def test_a_candidate_rate_that_is_not_a_number_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": _case(1.25, 80.0, "100")}))
    assert ARM(tmp_path) == []


def test_a_zero_baseline_rate_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": _case(2.0, 0.0, 100.0)}))
    assert ARM(tmp_path) == []


def test_a_case_without_a_candidate_block_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"ratio_tok_s": 2.0, "baseline": {"primary_tok_s": 80.0}}}))
    assert ARM(tmp_path) == []


def test_a_case_without_a_baseline_block_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"ratio_tok_s": 2.0, "candidate": {"primary_tok_s": 80.0}}}))
    assert ARM(tmp_path) == []


def test_an_entry_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": [1.0, 2.0]}))
    assert ARM(tmp_path) == []


def test_a_comparison_without_metrics_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"run_id": "r1"})
    assert ARM(tmp_path) == []


def test_only_the_first_case_that_breaks_is_reported(tmp_path):
    _write(tmp_path, "r1", _doc({
        "decode_b1": _case(1.0, 80.0, 100.0),
        "decode_b8": _case(2.0, 80.0, 100.0),
    }))
    assert ARM(tmp_path) == ["r1: files a ratio of 1.0 for decode_b1 where its own rates give 1.25"]


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
