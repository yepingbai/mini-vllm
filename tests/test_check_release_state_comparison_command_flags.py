"""A gate comparison's command names each flag once."""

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

ARM = crs._a_comparison_command_names_each_flag_once_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(doc))


def _doc(argv):
    return {"provenance": {"argv": argv}}


def test_distinct_flags_pass(tmp_path):
    _write(tmp_path, "r1", _doc(["scripts/run_gate.py", "--rounds", "4", "--reps", "1"]))
    assert ARM(tmp_path) == []


def test_a_string_command_passes(tmp_path):
    _write(tmp_path, "r1", _doc("scripts/run_gate.py --rounds 4 --accuracy"))
    assert ARM(tmp_path) == []


def test_a_flag_repeated_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["scripts/run_gate.py", "--rounds", "4", "--rounds", "2"]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json records --rounds 2 times in one command"
    ]


def test_a_flag_repeated_three_times_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["scripts/run_gate.py", "--reps", "1", "--reps", "2", "--reps", "3"]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json records --reps 3 times in one command"
    ]


def test_each_repeated_flag_is_reported(tmp_path):
    _write(tmp_path, "r1", _doc(["g.py", "--model", "a", "--model", "b",
                                 "--out", "x", "--out", "y"]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json records --model 2 times in one command",
        "gates/r1/comparison.json records --out 2 times in one command",
    ]


def test_a_bare_flag_token_is_counted(tmp_path):
    _write(tmp_path, "r1", _doc(["g.py", "--accuracy", "--accuracy"]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json records --accuracy 2 times in one command"
    ]


def test_a_single_dash_token_is_not_a_flag(tmp_path):
    _write(tmp_path, "r1", _doc(["g.py", "-1", "-1", "4", "4"]))
    assert ARM(tmp_path) == []


def test_a_flag_like_value_is_counted_where_it_stands(tmp_path):
    _write(tmp_path, "r1", _doc(["g.py", "--model", "--rounds", "--rounds"]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json records --rounds 2 times in one command"
    ]


def test_an_empty_argv_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc([]))
    assert ARM(tmp_path) == []


def test_an_empty_string_command_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc("   "))
    assert ARM(tmp_path) == []


def test_a_missing_argv_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"provenance": {"env_start": [1.0, 2.0, 3.0]}})
    assert ARM(tmp_path) == []


def test_a_missing_provenance_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {}})
    assert ARM(tmp_path) == []


def test_a_command_that_is_not_a_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"provenance": {"argv": 7}})
    assert ARM(tmp_path) == []


def test_non_string_tokens_are_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(["g.py", 4, None, "--rounds", "4"]))
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text("[]")
    assert ARM(tmp_path) == []


def test_a_missing_gates_directory_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_two_comparisons_are_read_in_name_order(tmp_path):
    _write(tmp_path, "b2", _doc(["g.py", "--out", "a", "--out", "b"]))
    _write(tmp_path, "a1", _doc(["g.py", "--model", "a", "--model", "b"]))
    assert ARM(tmp_path) == [
        "gates/a1/comparison.json records --model 2 times in one command",
        "gates/b2/comparison.json records --out 2 times in one command",
    ]
