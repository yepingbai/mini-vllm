"""Tests for the pytest command / scope file binding arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _pytest_command_scope_unbound as arm  # noqa: E402


def _artifact(root: Path, run: str, document) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "pytest.json").write_text(json.dumps(document), encoding="utf-8")
    return root


def _run(root: Path, run: str, **over) -> Path:
    document = {
        "run_id": run,
        "scope_file": f"/tmp/scope{run}.txt",
        "command": f"python -m pytest -q $(cat /tmp/scope{run}.txt)",
    }
    document.update(over)
    return _artifact(root, run, document)


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_command_reading_its_own_scope_is_silent(tmp_path: Path) -> None:
    _run(tmp_path, "141346")
    assert arm(tmp_path) == []


def test_a_command_reading_another_scope_is_reported(tmp_path: Path) -> None:
    _run(tmp_path, "141346", command="python -m pytest -q $(cat /tmp/scope135321.txt)")
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "gates/141346/pytest.json" in problems[0]
    assert "/tmp/scope141346.txt" in problems[0]
    assert "reads something else" in problems[0]


def test_a_scope_whose_stem_names_another_run_is_reported(tmp_path: Path) -> None:
    _run(tmp_path, "141346",
         scope_file="/tmp/scope103158.txt",
         command="python -m pytest -q $(cat /tmp/scope103158.txt)")
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "does not carry run id 141346" in problems[0]


def test_a_run_id_taken_from_the_directory_name_is_judged(tmp_path: Path) -> None:
    _run(tmp_path, "141346", run_id=None)
    assert arm(tmp_path) == []


def test_an_artifact_without_a_scope_is_not_judged(tmp_path: Path) -> None:
    _artifact(tmp_path, "141346", {"run_id": "141346", "command": "python -m pytest -q x"})
    assert arm(tmp_path) == []


def test_an_artifact_without_a_command_is_not_judged(tmp_path: Path) -> None:
    _artifact(tmp_path, "141346", {"run_id": "141346", "scope_file": "/tmp/scope141346.txt"})
    assert arm(tmp_path) == []


def test_a_no_rerun_artifact_is_not_judged(tmp_path: Path) -> None:
    _artifact(tmp_path, "105130", {
        "run_id": "105130",
        "scope_file": "/tmp/scope103158.txt",
        "command": "not run: no file changed this cycle",
    })
    assert arm(tmp_path) == []


def test_a_no_rerun_artifact_that_inherits_a_scope_is_not_judged(tmp_path: Path) -> None:
    _artifact(tmp_path, "112445", {
        "run_id": "112445",
        "scope_file": "/tmp/scope110539.txt",
        "command": "not run: no code or test file changed this cycle",
    })
    assert arm(tmp_path) == []


def test_a_scope_as_a_non_string_is_not_judged(tmp_path: Path) -> None:
    _artifact(tmp_path, "141346", {"run_id": "141346", "scope_file": 122,
                                   "command": "python -m pytest -q x"})
    assert arm(tmp_path) == []


def test_a_command_as_a_non_string_is_not_judged(tmp_path: Path) -> None:
    _artifact(tmp_path, "141346", {"run_id": "141346",
                                   "scope_file": "/tmp/scope141346.txt",
                                   "command": ["pytest"]})
    assert arm(tmp_path) == []


def test_a_non_mapping_artifact_is_not_judged(tmp_path: Path) -> None:
    _artifact(tmp_path, "141346", ["python -m pytest -q $(cat /tmp/scope141346.txt)"])
    assert arm(tmp_path) == []


def test_an_int_shaped_files_field_does_not_matter(tmp_path: Path) -> None:
    _run(tmp_path, "141346", files=122)
    assert arm(tmp_path) == []


def test_every_artifact_is_judged_separately(tmp_path: Path) -> None:
    _run(tmp_path, "135321")
    _run(tmp_path, "141346", command="python -m pytest -q $(cat /tmp/scope135321.txt)")
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "141346" in problems[0]


def test_the_problems_are_named_in_run_id_order(tmp_path: Path) -> None:
    _run(tmp_path, "141346", command="python -m pytest -q $(cat /tmp/scope0.txt)")
    _run(tmp_path, "120804", command="python -m pytest -q $(cat /tmp/scope1.txt)")
    problems = arm(tmp_path)
    assert [p.split("/")[1] for p in problems] == ["120804", "141346"]
