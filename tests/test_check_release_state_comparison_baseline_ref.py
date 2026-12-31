"""A gate comparison's command names the baseline it compared against."""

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

ARM = crs._a_comparison_command_names_the_baseline_it_compared_against_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(doc))


def _doc(argv, ref="prerelease"):
    doc = {"provenance": {"argv": argv}}
    if ref is not None:
        doc["baseline"] = {"ref": ref}
    return doc


def test_a_named_baseline_passes(tmp_path):
    _write(tmp_path, "r1", _doc(["scripts/run_gate.py", "--baseline-ref", "prerelease"]))
    assert ARM(tmp_path) == []


def test_a_command_without_the_flag_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(["scripts/run_gate.py", "--rounds", "4"]))
    assert ARM(tmp_path) == []


def test_another_baseline_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["scripts/run_gate.py", "--baseline-ref", "main"]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json was launched against --baseline-ref main, but it "
        "records baseline.ref 'prerelease'"
    ]


def test_a_string_command_is_split(tmp_path):
    _write(tmp_path, "r1", _doc("scripts/run_gate.py --baseline-ref main"))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json was launched against --baseline-ref main, but it "
        "records baseline.ref 'prerelease'"
    ]


def test_a_missing_ref_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(["scripts/run_gate.py", "--baseline-ref", "main"], ref=None))
    assert ARM(tmp_path) == []


def test_a_non_string_ref_is_skipped(tmp_path):
    doc = {"provenance": {"argv": ["--baseline-ref", "main"]}, "baseline": {"ref": 3}}
    _write(tmp_path, "r1", doc)
    assert ARM(tmp_path) == []


def test_a_dangling_flag_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(["scripts/run_gate.py", "--baseline-ref"]))
    assert ARM(tmp_path) == []


def test_a_missing_argv_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"provenance": {}, "baseline": {"ref": "prerelease"}})
    assert ARM(tmp_path) == []


def test_an_empty_argv_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc([]))
    assert ARM(tmp_path) == []


def test_a_missing_provenance_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"baseline": {"ref": "prerelease"}})
    assert ARM(tmp_path) == []


def test_a_baseline_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"provenance": {"argv": ["--baseline-ref", "main"]},
                            "baseline": "prerelease"})
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text("[]")
    assert ARM(tmp_path) == []


def test_each_naming_of_the_flag_is_read(tmp_path):
    _write(tmp_path, "r1", _doc(["scripts/run_gate.py", "--baseline-ref", "prerelease",
                                 "--baseline-ref", "main"]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json was launched against --baseline-ref main, but it "
        "records baseline.ref 'prerelease'"
    ]


def test_every_run_reports_its_own_break(tmp_path):
    _write(tmp_path, "r1", _doc(["--baseline-ref", "main"]))
    _write(tmp_path, "r2", _doc(["--baseline-ref", "prerelease"]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json was launched against --baseline-ref main, but it "
        "records baseline.ref 'prerelease'"
    ]


def test_a_leading_string_token_is_compared_as_text(tmp_path):
    _write(tmp_path, "r1", _doc(["scripts/run_gate.py", "--baseline-ref", "main"], ref="main"))
    assert ARM(tmp_path) == []


def test_a_missing_model_of_the_flag_inside_a_list_of_ints_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"provenance": {"argv": [1, 2, 3]}, "baseline": {"ref": "prerelease"}})
    assert ARM(tmp_path) == []


def test_a_missing_gates_directory_is_silent(tmp_path):
    assert ARM(tmp_path) == []
