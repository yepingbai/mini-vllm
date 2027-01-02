"""A gate comparison's floors name the cases it measures."""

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

ARM = crs._a_comparison_floors_name_the_cases_it_measures_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(doc))


def _doc(cases, floors):
    return {"config": {"cases": cases, "floors": floors}}


def _floors(*names):
    return {name: 0.98 for name in names}


def test_matching_names_pass(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8", "decode_b1"], _floors("decode_b8", "decode_b1")))
    assert ARM(tmp_path) == []


def test_the_order_of_the_list_does_not_matter(tmp_path):
    _write(tmp_path, "r1", _doc(["prefill_512", "decode_b8"], _floors("decode_b8", "prefill_512")))
    assert ARM(tmp_path) == []


def test_an_extra_floor_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], _floors("decode_b8", "decode_b1")))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json measures cases ['decode_b8'] but declares floors for "
        "['decode_b1', 'decode_b8']"
    ]


def test_a_missing_floor_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8", "prefill_512"], _floors("decode_b8")))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json measures cases ['decode_b8', 'prefill_512'] but declares "
        "floors for ['decode_b8']"
    ]


def test_a_wholly_different_set_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], _floors("decode_b1")))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json measures cases ['decode_b8'] but declares floors for "
        "['decode_b1']"
    ]


def test_no_cases_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"floors": _floors("decode_b8")}})
    assert ARM(tmp_path) == []


def test_no_floors_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"cases": ["decode_b8"]}})
    assert ARM(tmp_path) == []


def test_a_cases_field_that_is_not_a_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"cases": "decode_b8", "floors": _floors("decode_b8")}})
    assert ARM(tmp_path) == []


def test_a_floors_field_that_is_not_a_mapping_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"cases": ["decode_b8"], "floors": ["decode_b8"]}})
    assert ARM(tmp_path) == []


def test_a_missing_config_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {}})
    assert ARM(tmp_path) == []


def test_a_non_string_case_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8", 3], _floors("decode_b8")))
    assert ARM(tmp_path) == []


def test_a_repeated_case_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8", "decode_b8"], _floors("decode_b8")))
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text("[]")
    assert ARM(tmp_path) == []


def test_every_run_reports_its_own_break(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], _floors("decode_b1")))
    _write(tmp_path, "r2", _doc(["decode_b8"], _floors("decode_b8")))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json measures cases ['decode_b8'] but declares floors for "
        "['decode_b1']"
    ]


def test_an_empty_case_list_against_empty_floors_passes(tmp_path):
    _write(tmp_path, "r1", _doc([], {}))
    assert ARM(tmp_path) == []


def test_an_empty_case_list_against_one_floor_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([], _floors("decode_b8")))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json measures cases [] but declares floors for ['decode_b8']"
    ]


def test_a_missing_gates_directory_is_silent(tmp_path):
    assert ARM(tmp_path) == []
