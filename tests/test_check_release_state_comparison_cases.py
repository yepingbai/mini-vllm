"""A gate comparison declares exactly the cases its metrics file, in order."""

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

ARM = crs._a_comparison_config_cases_name_the_metrics_it_files_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(cases, keys=None):
    metrics = {key: {} for key in (cases if keys is None else keys)}
    return {"config": {"cases": list(cases)}, "metrics": metrics}


def test_a_declaration_that_matches_its_metrics_passes(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8", "prefill_512"]))
    assert ARM(tmp_path) == []


def test_a_single_case_declaration_passes(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b1"]))
    assert ARM(tmp_path) == []


def test_a_declaration_in_a_different_order_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8", "prefill_512"], ["prefill_512", "decode_b8"]))
    assert ARM(tmp_path) == [
        "r1: its config declares the cases ['decode_b8', 'prefill_512'] where its metrics "
        "file ['prefill_512', 'decode_b8']"
    ]


def test_a_declared_case_that_was_never_measured_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8", "decode_b1"], ["decode_b8"]))
    assert len(ARM(tmp_path)) == 1


def test_a_measured_case_that_was_never_declared_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], ["decode_b8", "decode_b1"]))
    assert len(ARM(tmp_path)) == 1


def test_a_case_declared_twice_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8", "decode_b8"]))
    assert ARM(tmp_path) == ["r1: its config declares ['decode_b8'] more than once"]


def test_a_comparison_without_a_config_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": {}}})
    assert ARM(tmp_path) == []


def test_a_comparison_without_metrics_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"cases": ["decode_b8"]}})
    assert ARM(tmp_path) == []


def test_a_config_without_a_case_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"threads": 8}, "metrics": {"decode_b8": {}}})
    assert ARM(tmp_path) == []


def test_an_empty_case_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"cases": []}, "metrics": {}})
    assert ARM(tmp_path) == []


def test_a_case_list_that_is_not_a_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"cases": "decode_b8"}, "metrics": {"decode_b8": {}}})
    assert ARM(tmp_path) == []


def test_a_case_name_that_is_not_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"cases": ["decode_b8", 3]}, "metrics": {"decode_b8": {}}})
    assert ARM(tmp_path) == []


def test_metrics_that_are_not_an_object_are_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"cases": ["decode_b8"]}, "metrics": []})
    assert ARM(tmp_path) == []


def test_each_comparison_is_reported_by_its_directory(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"]))
    _write(tmp_path, "r2", _doc(["decode_b8", "decode_b1"], ["decode_b8"]))
    assert len(ARM(tmp_path)) == 1
    assert ARM(tmp_path)[0].startswith("r2: ")


def test_a_directory_without_a_comparison_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "no_gate.json").write_text(json.dumps(_doc(["decode_b8"])))
    assert ARM(tmp_path) == []


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", ["decode_b8"])
    assert ARM(tmp_path) == []
