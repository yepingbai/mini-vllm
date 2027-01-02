"""A gate comparison's latency ratio is the quotient of its two readings."""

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

ARM = crs._a_comparison_latency_ratio_follows_its_two_readings_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(doc))


def _doc(ratio=2.0, base=200.0, cand=100.0):
    return {"metrics": {"prefill_512": {
        "ratio_ttft_base_over_candidate": ratio,
        "baseline": {"ttft_p50_ms": base},
        "candidate": {"ttft_p50_ms": cand},
    }}}


def test_the_quotient_passes(tmp_path):
    _write(tmp_path, "r1", _doc())
    assert ARM(tmp_path) == []


def test_a_ratio_of_one_passes(tmp_path):
    _write(tmp_path, "r1", _doc(ratio=1.0, base=118.0, cand=118.0))
    assert ARM(tmp_path) == []


def test_a_fractional_quotient_passes(tmp_path):
    _write(tmp_path, "r1", _doc(ratio=0.5, base=50.0, cand=100.0))
    assert ARM(tmp_path) == []


def test_a_ratio_off_the_quotient_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(ratio=1.01, base=118.0, cand=152.0))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json prints the latency ratio 1.01 on prefill_512"
        " beside a 118.0 ms baseline and a 152.0 ms candidate, which quotient to"
        " 0.7763157894736842"
    ]


def test_a_rounded_ratio_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(ratio=2.0, base=200.0, cand=101.0))
    assert len(ARM(tmp_path)) == 1


def test_a_missing_ratio_skips(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {
        "baseline": {"ttft_p50_ms": 1.0}, "candidate": {"ttft_p50_ms": 2.0}}}})
    assert ARM(tmp_path) == []


def test_a_missing_baseline_skips(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {
        "ratio_ttft_base_over_candidate": 2.0,
        "candidate": {"ttft_p50_ms": 2.0}}}})
    assert ARM(tmp_path) == []


def test_a_missing_candidate_skips(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {
        "ratio_ttft_base_over_candidate": 2.0,
        "baseline": {"ttft_p50_ms": 2.0}}}})
    assert ARM(tmp_path) == []


def test_a_missing_p50_skips(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": {
        "ratio_ttft_base_over_candidate": 2.0,
        "baseline": {}, "candidate": {"ttft_p50_ms": 2.0}}}})
    assert ARM(tmp_path) == []


def test_a_zero_candidate_skips(tmp_path):
    _write(tmp_path, "r1", _doc(ratio=1.0, base=2.0, cand=0.0))
    assert ARM(tmp_path) == []


def test_a_string_ratio_skips(tmp_path):
    _write(tmp_path, "r1", _doc(ratio="2.0"))
    assert ARM(tmp_path) == []


def test_a_bool_ratio_skips(tmp_path):
    _write(tmp_path, "r1", _doc(ratio=True))
    assert ARM(tmp_path) == []


def test_a_string_p50_skips(tmp_path):
    _write(tmp_path, "r1", _doc(base="200.0"))
    assert ARM(tmp_path) == []


def test_a_missing_metrics_skips(tmp_path):
    _write(tmp_path, "r1", {})
    assert ARM(tmp_path) == []


def test_a_side_that_is_not_an_object_skips(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"prefill_512": 3}})
    assert ARM(tmp_path) == []


def test_a_doc_that_is_not_an_object_skips(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps([1, 2]))
    assert ARM(tmp_path) == []


def test_a_missing_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []


def test_each_breaking_side_is_named(tmp_path):
    _write(tmp_path, "r1", _doc(ratio=1.01, base=118.0, cand=152.0))
    _write(tmp_path, "r2", _doc())
    found = ARM(tmp_path)
    assert len(found) == 1
    assert "r1" in found[0]
