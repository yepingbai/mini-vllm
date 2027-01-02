"""A gate comparison reports the same measures for both sides of a case."""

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

ARM = crs._a_comparison_reports_the_same_measures_on_both_sides_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(metrics):
    return {"metrics": metrics}


def _case(baseline, candidate):
    return {"baseline": baseline, "candidate": candidate}


def test_both_sides_reporting_the_same_measures_pass(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": _case({"out_tok_s": 1.0}, {"out_tok_s": 1.1})}))
    assert ARM(tmp_path) == []


def test_a_candidate_missing_a_measure_breaks(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": _case({"out_tok_s": 1.0, "samples": 4}, {"out_tok_s": 1.1})}))
    assert ARM(tmp_path) == [
        "r1: the candidate of decode_b8 reports no samples, which its baseline does"
    ]


def test_a_candidate_reporting_an_extra_measure_breaks(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": _case({"out_tok_s": 1.0}, {"out_tok_s": 1.1, "ttft_cv": 0.1})}))
    assert ARM(tmp_path) == [
        "r1: the candidate of decode_b8 reports ttft_cv, which its baseline does not"
    ]


def test_a_case_without_a_candidate_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": {"out_tok_s": 1.0}}}))
    assert ARM(tmp_path) == []


def test_a_case_without_a_baseline_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"candidate": {"out_tok_s": 1.0}}}))
    assert ARM(tmp_path) == []


def test_a_block_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": 1.0, "candidate": 2.0}}))
    assert ARM(tmp_path) == []


def test_only_the_first_bad_case_per_comparison_is_reported(tmp_path):
    _write(tmp_path, "r1", _doc({
        "decode_b8": _case({"out_tok_s": 1.0}, {"out_tok_s": 1.1}),
        "decode_b1": _case({"out_tok_s": 1.0, "samples": 4}, {"out_tok_s": 1.1}),
    }))
    assert len(ARM(tmp_path)) == 1


def test_cases_are_judged_in_name_order(tmp_path):
    _write(tmp_path, "r1", _doc({
        "z_case": _case({"a": 1.0}, {"a": 1.1, "b": 2.0}),
        "a_case": _case({"a": 1.0}, {"a": 1.1, "b": 2.0}),
    }))
    assert ARM(tmp_path)[0].startswith("r1: the candidate of a_case")


def test_every_comparison_is_judged(tmp_path):
    _write(tmp_path, "a", _doc({"decode_b8": _case({"x": 1.0}, {"x": 1.1})}))
    _write(tmp_path, "b", _doc({"decode_b8": _case({"x": 1.0, "y": 2.0}, {"x": 1.1})}))
    _write(tmp_path, "c", _doc({"decode_b8": _case({"x": 1.0, "y": 2.0}, {"x": 1.1})}))
    bad = ARM(tmp_path)
    assert len(bad) == 2
    assert bad[0].startswith("b: ")
    assert bad[1].startswith("c: ")


def test_a_comparison_without_metrics_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"cases": ["decode_b8"]}})
    assert ARM(tmp_path) == []


def test_metrics_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": [1, 2]})
    assert ARM(tmp_path) == []


def test_a_metric_entry_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": 1.0}))
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", [1, 2, 3])
    assert ARM(tmp_path) == []


def test_an_empty_block_against_an_empty_block_passes(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": _case({}, {})}))
    assert ARM(tmp_path) == []


def test_an_empty_metrics_object_passes(tmp_path):
    _write(tmp_path, "r1", _doc({}))
    assert ARM(tmp_path) == []


def test_a_root_without_a_gates_tree_passes(tmp_path):
    (tmp_path / "elsewhere").mkdir()
    assert ARM(tmp_path) == []


def test_the_worktree_passes_the_arm():
    assert ARM(ROOT) == []
