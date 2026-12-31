"""A gate comparison's command runs the gate script."""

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

ARM = crs._a_comparison_command_runs_the_gate_script_unbound

GATE = "scripts/run_gate.py"


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(doc))


def _doc(argv):
    return {"provenance": {"argv": argv}}


def _message(name, first):
    return (
        f"gates/{name}/comparison.json records a command that runs {first!r}, not "
        "scripts/run_gate.py"
    )


def test_a_relative_gate_path_passes(tmp_path):
    _write(tmp_path, "r1", _doc([GATE, "--model", "m"]))
    assert ARM(tmp_path) == []


def test_an_absolute_gate_path_passes(tmp_path):
    _write(tmp_path, "r1", _doc(["/data/home/lucasbai/code/mini-vllm/" + GATE]))
    assert ARM(tmp_path) == []


def test_a_string_command_passes(tmp_path):
    _write(tmp_path, "r1", _doc(GATE + " --model m --rounds 4"))
    assert ARM(tmp_path) == []


def test_a_leading_space_in_a_string_command_passes(tmp_path):
    _write(tmp_path, "r1", _doc("   " + GATE + " --reps 1"))
    assert ARM(tmp_path) == []


def test_a_trailing_space_on_the_token_passes(tmp_path):
    _write(tmp_path, "r1", _doc([GATE + "  ", "--model", "m"]))
    assert ARM(tmp_path) == []


def test_another_script_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["tools/gate.py", "--model", "m"]))
    assert ARM(tmp_path) == [_message("r1", "tools/gate.py")]


def test_a_bare_file_name_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["run_gate.py"]))
    assert ARM(tmp_path) == [_message("r1", "run_gate.py")]


def test_python_as_the_program_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["python", GATE]))
    assert ARM(tmp_path) == [_message("r1", "python")]


def test_a_same_named_script_on_another_path_passes(tmp_path):
    named = "/tmp/scripts/run_gate.py"
    _write(tmp_path, "r1", _doc([named]))
    assert ARM(tmp_path) == []


def test_a_deceptively_named_script_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["scripts/run_gate.py.bak"]))
    assert ARM(tmp_path) == [_message("r1", "scripts/run_gate.py.bak")]


def test_a_missing_argv_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"provenance": {}})
    assert ARM(tmp_path) == []


def test_an_empty_command_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc([]))
    assert ARM(tmp_path) == []


def test_an_empty_string_command_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc("   "))
    assert ARM(tmp_path) == []


def test_a_command_that_is_not_a_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"provenance": {"argv": 3}})
    assert ARM(tmp_path) == []


def test_a_missing_provenance_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {}})
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text("[]")
    assert ARM(tmp_path) == []


def test_a_missing_gates_directory_is_silent(tmp_path):
    assert ARM(tmp_path) == []
