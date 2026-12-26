"""Tests for the arm-wiring arm."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _every_arm_is_computed_and_reported_unbound as arm  # noqa: E402


def _tree(tmp_path: Path, source: str | bytes) -> Path:
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    path = root / "scripts" / "check_release_state.py"
    if isinstance(source, bytes):
        path.write_bytes(source)
    else:
        path.write_text(source, encoding="utf-8")
    return root


GOOD = '''
def _thing_unbound(root):
    return []


def main(root):
    bad_thing = _thing_unbound(root)
    checks = [
        (not bad_thing, "thing: " + "; ".join(bad_thing)),
    ]
'''


def test_a_tree_without_the_script_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_wired_arm_is_silent(tmp_path: Path) -> None:
    assert arm(_tree(tmp_path, GOOD)) == []


def test_an_uncalled_definition_is_one_finding(tmp_path: Path) -> None:
    root = _tree(tmp_path, '''
def _orphan_unbound(root):
    return []
''')
    bad = arm(root)
    assert len(bad) == 1 and "_orphan_unbound" in bad[0] and "never measured" in bad[0]


def test_a_computed_but_unreported_arm_is_one_finding(tmp_path: Path) -> None:
    root = _tree(tmp_path, '''
def _thing_unbound(root):
    return []


def main(root):
    bad_thing = _thing_unbound(root)
    checks = []
''')
    bad = arm(root)
    assert len(bad) == 1 and "bad_thing" in bad[0] and "cannot reach the report" in bad[0]


def test_both_slips_are_two_findings(tmp_path: Path) -> None:
    root = _tree(tmp_path, '''
def _thing_unbound(root):
    return []


def _orphan_unbound(root):
    return []


def main(root):
    bad_thing = _thing_unbound(root)
''')
    assert len(arm(root)) == 2


def test_two_unreported_arms_are_two_findings(tmp_path: Path) -> None:
    root = _tree(tmp_path, '''
def _one_unbound(root):
    return []


def _two_unbound(root):
    return []


def main(root):
    bad_one = _one_unbound(root)
    bad_two = _two_unbound(root)
''')
    assert len(arm(root)) == 2


def test_a_reported_but_unassigned_name_is_not_judged(tmp_path: Path) -> None:
    root = _tree(tmp_path, '''
def main(root):
    checks = [
        (not bad_ghost, "ghost"),
    ]
''')
    assert arm(root) == []


def test_a_helper_that_is_not_unbound_is_ignored(tmp_path: Path) -> None:
    root = _tree(tmp_path, '''
def _thing_checked(root):
    return []
''')
    assert arm(root) == []


def test_a_call_at_another_indent_is_not_read_as_wiring(tmp_path: Path) -> None:
    root = _tree(tmp_path, '''
def _thing_unbound(root):
    return []


def main(root):
        bad_thing = _thing_unbound(root)
    checks = [
        (not bad_thing, "thing"),
    ]
''')
    assert arm(root) == []


def test_a_second_call_beside_a_missing_def_is_not_judged(tmp_path: Path) -> None:
    root = _tree(tmp_path, '''
def main(root):
    bad_thing = _thing_unbound(root)
    checks = [
        (not bad_thing, "thing"),
    ]
''')
    assert arm(root) == []


def test_undecodable_bytes_are_refused_quietly(tmp_path: Path) -> None:
    assert arm(_tree(tmp_path, b"\xff\xfe\x00bad")) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_every_arm_is_computed_and_reported_unbound(root)" in text
    assert "bad_every_arm_is_computed_and_reported" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "measured but not reported" in text
