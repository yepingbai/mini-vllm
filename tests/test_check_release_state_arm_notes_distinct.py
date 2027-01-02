"""No two checker arms may answer "what does this read?" with one same line."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._arm_notes_are_distinct_unbound


def _script(tmp_path, text):
    path = tmp_path / "scripts" / "check_release_state.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _arm(name, docstring=None):
    body = ""
    if docstring is not None:
        body = '    """' + docstring + '"""\n'
    return f"def {name}(root) -> list[str]:\n{body}    return []\n"


def test_a_tree_without_the_script_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_source_that_does_not_parse_is_silent(tmp_path):
    _script(tmp_path, "def broken(:\n")
    assert ARM(tmp_path) == []


def test_a_script_with_no_arms_is_silent(tmp_path):
    _script(tmp_path, "def main():\n    return 0\n")
    assert ARM(tmp_path) == []


def test_one_documented_arm_is_silent(tmp_path):
    _script(tmp_path, _arm("_one_unbound", "It reads a thing."))
    assert ARM(tmp_path) == []


def test_two_arms_with_different_notes_are_silent(tmp_path):
    _script(tmp_path, _arm("_one_unbound", "It reads a thing.")
            + _arm("_two_unbound", "It reads another thing."))
    assert ARM(tmp_path) == []


def test_two_arms_with_one_same_note_are_a_break(tmp_path):
    _script(tmp_path, _arm("_one_unbound", "It reads a thing.")
            + _arm("_two_unbound", "It reads a thing."))
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "_two_unbound" in bad[0]
    assert "_one_unbound" in bad[0]


def test_three_arms_sharing_a_note_file_two_breaks(tmp_path):
    _script(tmp_path, _arm("_one_unbound", "It reads a thing.")
            + _arm("_two_unbound", "It reads a thing.")
            + _arm("_three_unbound", "It reads a thing."))
    assert len(ARM(tmp_path)) == 2


def test_the_first_arm_of_a_shared_note_is_not_blamed(tmp_path):
    _script(tmp_path, _arm("_one_unbound", "It reads a thing.")
            + _arm("_two_unbound", "It reads a thing."))
    assert ARM(tmp_path)[0].startswith(
        "scripts/check_release_state.py declares _two_unbound"
    )


def test_the_message_carries_the_shared_line(tmp_path):
    _script(tmp_path, _arm("_one_unbound", "It reads a thing.")
            + _arm("_two_unbound", "It reads a thing."))
    assert "It reads a thing." in ARM(tmp_path)[0]


def test_an_arm_without_a_docstring_is_not_judged(tmp_path):
    _script(tmp_path, _arm("_one_unbound") + _arm("_two_unbound", "It reads a thing."))
    assert ARM(tmp_path) == []


def test_two_arms_without_docstrings_are_not_judged(tmp_path):
    _script(tmp_path, _arm("_one_unbound") + _arm("_two_unbound"))
    assert ARM(tmp_path) == []


def test_an_empty_docstring_is_not_judged(tmp_path):
    _script(tmp_path, _arm("_one_unbound", "") + _arm("_two_unbound", ""))
    assert ARM(tmp_path) == []


def test_a_whitespace_docstring_is_not_judged(tmp_path):
    _script(tmp_path, _arm("_one_unbound", "   ") + _arm("_two_unbound", "   "))
    assert ARM(tmp_path) == []


def test_only_the_first_line_is_compared(tmp_path):
    _script(tmp_path, _arm("_one_unbound", "It reads a thing.\n\nSame body.")
            + _arm("_two_unbound", "It reads a thing.\n\nSame body."))
    assert len(ARM(tmp_path)) == 1


def test_a_shared_second_line_alone_is_silent(tmp_path):
    _script(tmp_path, _arm("_one_unbound", "It reads a thing.\n\nSame body.")
            + _arm("_two_unbound", "It reads another thing.\n\nSame body."))
    assert ARM(tmp_path) == []


def test_a_surrounding_blank_line_does_not_hide_a_collision(tmp_path):
    _script(tmp_path, _arm("_one_unbound", "\nIt reads a thing.\n")
            + _arm("_two_unbound", "It reads a thing."))
    assert len(ARM(tmp_path)) == 1


def test_a_plain_helper_is_not_an_arm(tmp_path):
    _script(tmp_path, "def _helper_one(root):\n    \"\"\"It reads a thing.\"\"\"\n    return []\n"
            + _arm("_one_unbound", "It reads a thing."))
    assert ARM(tmp_path) == []


def test_an_async_arm_is_judged_too(tmp_path):
    _script(tmp_path, "async def _later_unbound(root) -> list[str]:\n"
            '    """It reads a thing."""\n    return []\n'
            + _arm("_one_unbound", "It reads a thing."))
    assert len(ARM(tmp_path)) == 1


def test_a_grandfathered_arm_of_the_docstring_rule_is_still_judged_here(tmp_path):
    _script(tmp_path, _arm("_scripts_define_once_unbound", "It reads a thing.")
            + _arm("_one_unbound", "It reads a thing."))
    assert len(ARM(tmp_path)) == 1
