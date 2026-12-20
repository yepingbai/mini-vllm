"""Tests for the single-definition arm of check_release_state."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _scripts_define_once_unbound as arm  # noqa: E402


def _scripts(tmp_path: Path, files: dict[str, str]) -> Path:
    directory = tmp_path / "scripts"
    directory.mkdir(parents=True, exist_ok=True)
    for name, body in files.items():
        (directory / name).write_text(body, encoding="utf-8")
    return tmp_path


def test_missing_scripts_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_module_without_functions_is_silent(tmp_path: Path) -> None:
    root = _scripts(tmp_path, {"tools.py": "VALUE = 1\n"})
    assert arm(root) == []


def test_one_definition_is_silent(tmp_path: Path) -> None:
    root = _scripts(tmp_path, {"tools.py": "def one():\n    return 1\n"})
    assert arm(root) == []


def test_two_definition_of_one_name_is_reported(tmp_path: Path) -> None:
    root = _scripts(
        tmp_path,
        {"tools.py": "def one():\n    return 1\n\ndef one():\n    return 2\n"},
    )
    assert arm(root) == ["scripts/tools.py defines one 2 times"]


def test_three_definitions_report_the_count(tmp_path: Path) -> None:
    root = _scripts(
        tmp_path,
        {"tools.py": "def one():\n    pass\n\ndef one():\n    pass\n\ndef one():\n    pass\n"},
    )
    assert arm(root) == ["scripts/tools.py defines one 3 times"]


def test_distinct_names_are_silent(tmp_path: Path) -> None:
    root = _scripts(tmp_path, {"tools.py": "def one():\n    pass\n\ndef two():\n    pass\n"})
    assert arm(root) == []


def test_indented_definitions_are_not_top_level(tmp_path: Path) -> None:
    root = _scripts(
        tmp_path,
        {"tools.py": "def outer():\n    def inner():\n        pass\n    return inner\n"},
    )
    assert arm(root) == []


def test_nested_shadowing_is_not_reported(tmp_path: Path) -> None:
    root = _scripts(
        tmp_path,
        {"tools.py": "def outer():\n    def inner():\n        pass\n    def inner():\n        pass\n"},
    )
    assert arm(root) == []


def test_each_module_is_judged_on_its_own(tmp_path: Path) -> None:
    root = _scripts(
        tmp_path,
        {
            "a.py": "def one():\n    pass\n\ndef one():\n    pass\n",
            "b.py": "def one():\n    pass\n",
        },
    )
    assert arm(root) == ["scripts/a.py defines one 2 times"]


def test_two_modules_each_report_their_own_duplicate(tmp_path: Path) -> None:
    root = _scripts(
        tmp_path,
        {
            "a.py": "def one():\n    pass\n\ndef one():\n    pass\n",
            "b.py": "def two():\n    pass\n\ndef two():\n    pass\n",
        },
    )
    assert arm(root) == [
        "scripts/a.py defines one 2 times",
        "scripts/b.py defines two 2 times",
    ]


def test_the_gate_runner_is_not_read(tmp_path: Path) -> None:
    root = _scripts(
        tmp_path,
        {"run_gate.py": "def one():\n    pass\n\ndef one():\n    pass\n"},
    )
    assert arm(root) == []


def test_a_class_method_named_like_the_function_is_not_a_def(tmp_path: Path) -> None:
    root = _scripts(
        tmp_path,
        {"tools.py": "class Box:\n    def one(self):\n        pass\n"},
    )
    assert arm(root) == []


def test_a_name_used_as_a_value_is_not_a_definition(tmp_path: Path) -> None:
    root = _scripts(
        tmp_path,
        {"tools.py": "def one():\n    pass\n\nother = one\n"},
    )
    assert arm(root) == []


def test_the_real_scripts_define_each_name_once() -> None:
    root = Path(__file__).resolve().parents[1]
    assert arm(root) == []
