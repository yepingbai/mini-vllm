"""A gate comparison's latency sample list is as long as the count it files."""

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

ARM = crs._a_comparison_ttft_samples_count_the_samples_they_file_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(samples, values):
    return {"metrics": {"decode_b8": {"baseline": {"samples": samples, "ttft_values": values}}}}


def test_a_list_as_long_as_the_count_passes(tmp_path):
    _write(tmp_path, "r1", _doc(3, [1.0, 2.0, 3.0]))
    assert ARM(tmp_path) == []


def test_a_list_shorter_than_the_count_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(3, [1.0, 2.0]))
    assert ARM(tmp_path) == [
        "r1: the baseline of decode_b8 declares 3 samples where it files 2 latency readings"
    ]


def test_a_list_longer_than_the_count_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(2, [1.0, 2.0, 3.0]))
    assert len(ARM(tmp_path)) == 1


def test_the_candidate_side_is_read(tmp_path):
    doc = {"metrics": {"decode_b1": {"candidate": {"samples": 2, "ttft_values": [4.0]}}}}
    _write(tmp_path, "r1", doc)
    assert ARM(tmp_path) == [
        "r1: the candidate of decode_b1 declares 2 samples where it files 1 latency readings"
    ]


def test_a_side_without_a_count_is_skipped(tmp_path):
    doc = {"metrics": {"decode_b8": {"baseline": {"ttft_values": [1.0]}}}}
    _write(tmp_path, "r1", doc)
    assert ARM(tmp_path) == []


def test_a_side_without_a_list_is_skipped(tmp_path):
    doc = {"metrics": {"decode_b8": {"baseline": {"samples": 4}}}}
    _write(tmp_path, "r1", doc)
    assert ARM(tmp_path) == []


def test_a_count_that_is_not_an_integer_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc("3", [1.0]))
    assert ARM(tmp_path) == []


def test_a_boolean_count_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(True, [1.0]))
    assert ARM(tmp_path) == []


def test_a_list_that_is_not_a_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(2, "1.0,2.0"))
    assert ARM(tmp_path) == []


def test_an_empty_list_against_a_zero_count_passes(tmp_path):
    _write(tmp_path, "r1", _doc(0, []))
    assert ARM(tmp_path) == []


def test_an_empty_list_against_a_positive_count_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(1, []))
    assert len(ARM(tmp_path)) == 1


def test_a_comparison_without_metrics_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {}})
    assert ARM(tmp_path) == []


def test_a_case_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": 7}})
    assert ARM(tmp_path) == []


def test_each_comparison_is_reported_by_its_directory(tmp_path):
    _write(tmp_path, "r1", _doc(2, [1.0, 2.0]))
    _write(tmp_path, "r2", _doc(2, [1.0]))
    assert len(ARM(tmp_path)) == 1
    assert ARM(tmp_path)[0].startswith("r2: ")


def test_every_comparison_is_read(tmp_path):
    _write(tmp_path, "r1", _doc(2, [1.0]))
    _write(tmp_path, "r2", _doc(3, [1.0, 2.0]))
    assert len(ARM(tmp_path)) == 2


def test_a_directory_without_a_comparison_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "no_gate.json").write_text(json.dumps(_doc(2, [1.0])))
    assert ARM(tmp_path) == []


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
