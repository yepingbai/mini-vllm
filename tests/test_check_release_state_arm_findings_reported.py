"""An arm's findings are findings the run reports."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_arm_findings_are_reported_by_the_run_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _root(tmp_path: Path) -> Path:
    (tmp_path / "scripts").mkdir(parents=True)
    return tmp_path


def _script(root: Path, text: str) -> None:
    (root / "scripts" / "check_release_state.py").write_text(text, encoding="utf-8")


def _call(name: str, var: str) -> str:
    return f"    {var} = {name}(root)\n"


def _pair(var: str) -> str:
    return f'        (not {var},\n         "message: " + "; ".join({var})),\n'


def test_an_arm_whose_findings_are_reported_is_not_reported(checked, tmp_path):
    root = _root(tmp_path)
    _script(
        root,
        "def _one_unbound(root):\n    return []\n\n\ndef main():\n"
        + _call("_one_unbound", "bad_one")
        + "    findings = [\n"
        + _pair("bad_one")
        + "    ]\n",
    )
    assert checked._arm_findings_are_reported_by_the_run_unbound(root) == []


def test_an_arm_whose_findings_are_dropped_is_reported(checked, tmp_path):
    root = _root(tmp_path)
    _script(
        root,
        "def _one_unbound(root):\n    return []\n\n\ndef main():\n"
        + _call("_one_unbound", "bad_one")
        + "    findings = []\n",
    )
    findings = checked._arm_findings_are_reported_by_the_run_unbound(root)
    assert len(findings) == 1
    assert "bad_one" in findings[0]


def test_a_pair_reading_a_local_no_arm_fills_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _script(
        root,
        "def _helper():\n    return []\n\n\ndef main():\n"
        + _call("_helper", "bad_helper")
        + "    findings = [\n"
        + _pair("bad_helper")
        + "    ]\n",
    )
    assert checked._arm_findings_are_reported_by_the_run_unbound(root) == []


def test_a_prose_mention_does_not_count_as_a_report(checked, tmp_path):
    root = _root(tmp_path)
    _script(
        root,
        "def _one_unbound(root):\n    return []\n\n\ndef main():\n"
        + _call("_one_unbound", "bad_one")
        + "    # not bad_one, the run never states it\n"
        + "    findings = []\n",
    )
    findings = checked._arm_findings_are_reported_by_the_run_unbound(root)
    assert len(findings) == 1
    assert "bad_one" in findings[0]


def test_every_one_of_several_dropped_arms_is_reported(checked, tmp_path):
    root = _root(tmp_path)
    _script(
        root,
        "def _one_unbound(root):\n    return []\n\n\ndef _two_unbound(root):\n    return []\n\n\ndef main():\n"
        + _call("_one_unbound", "bad_one")
        + _call("_two_unbound", "bad_two")
        + "    findings = [\n"
        + _pair("bad_one")
        + "    ]\n",
    )
    findings = checked._arm_findings_are_reported_by_the_run_unbound(root)
    assert len(findings) == 1
    assert "bad_two" in findings[0]


def test_an_assignment_from_a_plain_call_is_not_an_arm(checked, tmp_path):
    root = _root(tmp_path)
    _script(
        root,
        "def helper(root):\n    return []\n\n\ndef main():\n"
        + _call("helper", "bad_plain")
        + "    findings = []\n",
    )
    assert checked._arm_findings_are_reported_by_the_run_unbound(root) == []


def test_an_indented_assignment_inside_a_function_is_read(checked, tmp_path):
    root = _root(tmp_path)
    _script(
        root,
        "def _one_unbound(root):\n    return []\n\n\ndef main():\n"
        + "        bad_one = _one_unbound(root)\n"
        + "    findings = []\n",
    )
    findings = checked._arm_findings_are_reported_by_the_run_unbound(root)
    assert len(findings) == 1
    assert "bad_one" in findings[0]


def test_an_empty_script_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _script(root, "")
    assert checked._arm_findings_are_reported_by_the_run_unbound(root) == []


def test_a_missing_scripts_tree_is_not_judged(checked, tmp_path):
    assert checked._arm_findings_are_reported_by_the_run_unbound(tmp_path) == []


def test_the_archive_itself_reports_nothing(checked):
    assert checked._arm_findings_are_reported_by_the_run_unbound(ROOT) == []


def test_the_archive_fills_and_reports_the_same_locals(checked):
    import re

    text = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    filled = set(
        re.findall(
            r"^\s*(bad_[A-Za-z0-9_]+)\s*=\s*_[A-Za-z0-9_]+_unbound\(", text, re.M
        )
    )
    reported = set(re.findall(r"\(\s*not\s+(bad_[A-Za-z0-9_]+)", text))
    assert filled
    assert filled <= reported


def test_it_is_wired_into_the_run():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "= " + ARM + "(root)" in source
    assert "an arm's findings never reach the report: " in source


def test_the_docstring_states_what_it_measured():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    start = source.index(f"def {ARM}")
    body = source[start : start + 2200]
    assert "Read one relation per local" in body
    assert "Measured: 355" in body
    assert "Not judged" in body
