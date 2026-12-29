"""Tests for the module-to-arm arm: a test module calls an arm the checker defines."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = getattr(crs, "_a_test_module_names_an_arm_the_checker_defines_unbound")

ARM_SOURCE = """
def _a_real_arm_unbound(root) -> list[str]:
    return []
"""


def write_repo(root: Path, checker: str, modules: dict) -> None:
    (root / "scripts").mkdir(parents=True, exist_ok=True)
    (root / "scripts" / "check_release_state.py").write_text(checker, encoding="utf-8")
    tests = root / "tests"
    tests.mkdir(parents=True, exist_ok=True)
    for name, text in modules.items():
        (tests / name).write_text(text.replace("@@", "crs."), encoding="utf-8")


def test_a_called_arm_that_is_defined_is_silent(tmp_path: Path) -> None:
    write_repo(tmp_path, ARM_SOURCE, {"test_x.py": "arm = @@_a_real_arm_unbound\n"})
    assert arm(tmp_path) == []


def test_a_called_arm_that_is_missing_is_reported(tmp_path: Path) -> None:
    write_repo(tmp_path, ARM_SOURCE, {"test_x.py": "arm = @@_a_gone_arm_unbound\n"})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "test_x.py" in bad[0]
    assert "_a_gone_arm_unbound" in bad[0]


def test_two_missing_arms_in_one_module_are_both_reported(tmp_path: Path) -> None:
    write_repo(
        tmp_path,
        ARM_SOURCE,
        {"test_x.py": "a = @@_a_gone_unbound\nb = @@_b_gone_unbound\n"},
    )
    assert len(arm(tmp_path)) == 2


def test_a_defined_arm_beside_a_missing_one_reports_only_the_missing(tmp_path: Path) -> None:
    write_repo(
        tmp_path,
        ARM_SOURCE,
        {"test_x.py": "a = @@_a_real_arm_unbound\nb = @@_a_gone_unbound\n"},
    )
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "_a_gone_unbound" in bad[0]


def test_two_modules_with_one_missing_arm_report_once(tmp_path: Path) -> None:
    write_repo(
        tmp_path,
        ARM_SOURCE,
        {"test_x.py": "arm = @@_a_gone_unbound\n", "test_y.py": "arm = @@_a_gone_unbound\n"},
    )
    assert len(arm(tmp_path)) == 2


def test_a_module_that_calls_no_arm_is_skipped(tmp_path: Path) -> None:
    write_repo(tmp_path, ARM_SOURCE, {"test_x.py": "import json\n"})
    assert arm(tmp_path) == []


def test_a_module_calling_a_helper_that_is_not_an_arm_is_skipped(tmp_path: Path) -> None:
    write_repo(tmp_path, ARM_SOURCE, {"test_x.py": "f = crs.load\n"})
    assert arm(tmp_path) == []


def test_a_name_without_the_unbound_suffix_is_not_read(tmp_path: Path) -> None:
    write_repo(tmp_path, ARM_SOURCE, {"test_x.py": "f = crs._a_real_arm\n"})
    assert arm(tmp_path) == []


def test_a_non_python_file_is_not_read(tmp_path: Path) -> None:
    write_repo(tmp_path, ARM_SOURCE, {"notes.txt": "arm = @@_a_gone_unbound\n"})
    assert arm(tmp_path) == []


def test_a_module_in_a_subdirectory_is_not_read(tmp_path: Path) -> None:
    write_repo(tmp_path, ARM_SOURCE, {})
    (tmp_path / "tests" / "sub").mkdir()
    (tmp_path / "tests" / "sub" / "test_deep.py").write_text(
        "arm = @@_a_gone_unbound\n", encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_an_arm_defined_without_a_body_is_not_defined(tmp_path: Path) -> None:
    write_repo(tmp_path, "# def _a_gone_unbound(root):\n", {"test_x.py": "arm = @@_a_gone_unbound\n"})
    assert len(arm(tmp_path)) == 1


def test_a_missing_tests_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "check_release_state.py").write_text(ARM_SOURCE, encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_checker_is_silent(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("arm = @@_a_gone_unbound\n", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_repo_root_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path / "nowhere") == []


def test_the_same_missing_arm_twice_in_one_module_is_reported_once(tmp_path: Path) -> None:
    write_repo(
        tmp_path,
        ARM_SOURCE,
        {"test_x.py": "a = @@_a_gone_unbound\nb = @@_a_gone_unbound\n"},
    )
    assert len(arm(tmp_path)) == 1


def test_a_missing_arm_is_reported_by_its_module_name(tmp_path: Path) -> None:
    write_repo(tmp_path, ARM_SOURCE, {"test_named.py": "arm = @@_a_gone_unbound\n"})
    assert "tests/test_named.py" in arm(tmp_path)[0]


def test_an_arm_defined_only_in_a_string_is_not_defined(tmp_path: Path) -> None:
    write_repo(
        tmp_path,
        'DOC = "def _a_gone_unbound(root): pass"\n',
        {"test_x.py": "arm = @@_a_gone_unbound\n"},
    )
    assert len(arm(tmp_path)) == 1


def test_an_arm_defined_indented_is_not_read_as_a_module_level_definition(tmp_path: Path) -> None:
    write_repo(
        tmp_path,
        "def outer():\n    def _a_gone_unbound(root):\n        return []\n",
        {"test_x.py": "arm = @@_a_gone_unbound\n"},
    )
    assert len(arm(tmp_path)) == 1
