"""A gate comparison's metrics cover the cases its config names."""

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

ARM = crs._a_comparison_metrics_cover_the_cases_it_configured_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(cases, metrics):
    return {"config": {"cases": cases}, "metrics": metrics}


THREE = {"decode_b8": {}, "decode_b1": {}, "prefill_512": {}}


def test_metrics_that_cover_the_configured_cases_pass(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8", "decode_b1", "prefill_512"], dict(THREE)))
    assert ARM(tmp_path) == []


def test_metrics_missing_a_configured_case_break(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8", "decode_b1"], {"decode_b8": {}}))
    assert ARM(tmp_path) == ["r1: files no metrics for the case decode_b1 its config names"]


def test_metrics_for_an_unconfigured_case_break(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], {"decode_b8": {}, "prefill_512": {}}))
    assert ARM(tmp_path) == ["r1: files metrics for the case prefill_512 its config does not name"]


def test_the_missing_case_is_reported_before_the_extra_one(tmp_path):
    _write(tmp_path, "r1", _doc(["alpha", "beta"], {"gamma": {}}))
    assert ARM(tmp_path) == ["r1: files no metrics for the case alpha its config names"]


def test_every_comparison_is_judged(tmp_path):
    _write(tmp_path, "a", _doc(["decode_b8"], {"decode_b8": {}}))
    _write(tmp_path, "b", _doc(["decode_b8"], {}))
    _write(tmp_path, "c", _doc(["decode_b8"], {"decode_b1": {}}))
    bad = ARM(tmp_path)
    assert len(bad) == 2
    assert bad[0].startswith("b: files no metrics")
    assert bad[1].startswith("c: files no metrics")


def test_metric_values_are_not_judged(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], {"decode_b8": {"perf_index": None}}))
    assert ARM(tmp_path) == []


def test_a_comparison_without_a_config_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": dict(THREE)})
    assert ARM(tmp_path) == []


def test_a_comparison_without_metrics_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"cases": ["decode_b8"]}})
    assert ARM(tmp_path) == []


def test_a_comparison_without_cases_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"threads": 8}, "metrics": dict(THREE)})
    assert ARM(tmp_path) == []


def test_an_empty_case_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc([], {"decode_b8": {}}))
    assert ARM(tmp_path) == []


def test_a_case_list_without_names_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc([1, 2], {"decode_b8": {}}))
    assert ARM(tmp_path) == []


def test_an_empty_metrics_object_is_missing_every_case(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], {}))
    assert ARM(tmp_path) == ["r1: files no metrics for the case decode_b8 its config names"]


def test_a_metrics_value_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], {"decode_b8": 1.0}))
    assert ARM(tmp_path) == []


def test_a_config_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": [1], "metrics": dict(THREE)})
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", [1, 2, 3])
    assert ARM(tmp_path) == []


def test_an_empty_root_passes(tmp_path):
    assert ARM(tmp_path) == []


def test_the_worktree_passes_the_arm():
    assert ARM(ROOT) == []
