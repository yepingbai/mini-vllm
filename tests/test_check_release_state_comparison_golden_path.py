"""A gate comparison's config names the frozen golden set."""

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

ARM = crs._a_comparison_golden_config_names_the_frozen_archive_unbound

FROZEN = "benchmarks/golden/golden.json"


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(doc))


def _doc(named):
    return {"config": {"golden": named}}


def _message(name, named):
    return (
        f"gates/{name}/comparison.json scores against {named!r}, which does not name the "
        "frozen golden set benchmarks/golden/golden.json"
    )


def test_the_relative_frozen_path_passes(tmp_path):
    _write(tmp_path, "r1", _doc(FROZEN))
    assert ARM(tmp_path) == []


def test_the_clones_absolute_path_passes(tmp_path):
    _write(tmp_path, "r1", _doc("/data/home/lucasbai/code/mini-vllm/" + FROZEN))
    assert ARM(tmp_path) == []


def test_a_dot_slash_prefix_passes(tmp_path):
    _write(tmp_path, "r1", _doc("./" + FROZEN))
    assert ARM(tmp_path) == []


def test_a_trailing_slash_still_names_the_file(tmp_path):
    _write(tmp_path, "r1", _doc(FROZEN + "/"))
    assert ARM(tmp_path) == []


def test_a_doubled_separator_passes(tmp_path):
    _write(tmp_path, "r1", _doc("benchmarks//golden//golden.json"))
    assert ARM(tmp_path) == []


def test_a_directory_of_the_same_name_outside_the_archive_breaks(tmp_path):
    _write(tmp_path, "r1", _doc("golden/golden.json"))
    assert ARM(tmp_path) == [_message("r1", "golden/golden.json")]


def test_surrounding_space_is_trimmed(tmp_path):
    _write(tmp_path, "r1", _doc("  " + FROZEN + "  "))
    assert ARM(tmp_path) == []


def test_a_bare_file_name_breaks(tmp_path):
    _write(tmp_path, "r1", _doc("golden.json"))
    assert ARM(tmp_path) == [_message("r1", "golden.json")]


def test_another_file_in_the_golden_directory_breaks(tmp_path):
    _write(tmp_path, "r1", _doc("benchmarks/golden/answers.json"))
    assert ARM(tmp_path) == [_message("r1", "benchmarks/golden/answers.json")]


def test_a_scratch_copy_breaks(tmp_path):
    _write(tmp_path, "r1", _doc("/tmp/golden/golden.json"))
    assert ARM(tmp_path) == [_message("r1", "/tmp/golden/golden.json")]


def test_a_differently_named_directory_breaks(tmp_path):
    _write(tmp_path, "r1", _doc("benchmarks/golds/golden.json"))
    assert ARM(tmp_path) == [_message("r1", "benchmarks/golds/golden.json")]


def test_a_parent_traversal_out_of_the_archive_breaks(tmp_path):
    named = "benchmarks/../golden/golden.json"
    _write(tmp_path, "r1", _doc(named))
    assert ARM(tmp_path) == [_message("r1", named)]


def test_a_parent_traversal_out_of_a_decoy_breaks(tmp_path):
    named = "benchmarks/golden/../golds/golden.json"
    _write(tmp_path, "r1", _doc(named))
    assert ARM(tmp_path) == [_message("r1", named)]


def test_a_null_golden_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"golden": None}})
    assert ARM(tmp_path) == []


def test_an_empty_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc("   "))
    assert ARM(tmp_path) == []


def test_a_number_golden_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"golden": 3}})
    assert ARM(tmp_path) == []


def test_a_config_that_is_not_a_mapping_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": [FROZEN]})
    assert ARM(tmp_path) == []


def test_a_missing_gates_directory_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text("[]")
    assert ARM(tmp_path) == []
