"""Every checker arm must open its docstring with a line saying what it reads."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._every_arm_states_the_reading_it_makes_unbound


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


def test_a_documented_arm_is_silent(tmp_path):
    _script(tmp_path, _arm("_something_unbound", "It reads a thing."))
    assert ARM(tmp_path) == []


def test_an_arm_without_a_docstring_is_a_break(tmp_path):
    _script(tmp_path, _arm("_something_unbound"))
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "_something_unbound" in bad[0]


def test_an_empty_docstring_is_a_break(tmp_path):
    _script(tmp_path, _arm("_something_unbound", ""))
    assert len(ARM(tmp_path)) == 1


def test_a_whitespace_docstring_is_a_break(tmp_path):
    _script(tmp_path, _arm("_something_unbound", "   "))
    assert len(ARM(tmp_path)) == 1


def test_a_first_line_without_a_full_stop_is_a_break(tmp_path):
    _script(tmp_path, _arm("_something_unbound", "It reads a thing"))
    assert len(ARM(tmp_path)) == 1


def test_a_first_line_that_asks_a_question_is_a_break(tmp_path):
    _script(tmp_path, _arm("_something_unbound", "Does it read a thing?"))
    assert len(ARM(tmp_path)) == 1


def test_only_the_first_line_is_judged(tmp_path):
    _script(tmp_path, _arm("_something_unbound", "It reads a thing.\n\nNo stop here"))
    assert ARM(tmp_path) == []


def test_a_grandfathered_arm_without_a_docstring_is_silent(tmp_path):
    _script(tmp_path, _arm("_proposal_outcome_word_unbound"))
    assert ARM(tmp_path) == []


def test_a_grandfathered_arm_without_a_full_stop_is_silent(tmp_path):
    _script(tmp_path, _arm("_scripts_define_once_unbound", "It reads a thing"))
    assert ARM(tmp_path) == []


def test_a_grandfathered_arm_that_documents_itself_is_silent(tmp_path):
    _script(tmp_path, _arm("_runbook_heading_sequence_unbound", "It reads a thing."))
    assert ARM(tmp_path) == []


def test_a_documented_arm_beside_a_grandfathered_one_is_still_judged(tmp_path):
    _script(tmp_path, _arm("_proposal_outcome_word_unbound")
            + _arm("_another_unbound", "It reads a thing"))
    assert len(ARM(tmp_path)) == 1


def test_two_undocumented_arms_file_two_messages(tmp_path):
    _script(tmp_path, _arm("_one_unbound") + _arm("_two_unbound"))
    assert len(ARM(tmp_path)) == 2


def test_the_message_names_the_arm_and_what_the_note_says(tmp_path):
    _script(tmp_path, _arm("_something_unbound"))
    assert "a note that says nothing" in ARM(tmp_path)[0]


def test_the_dangling_note_message_says_it_reads_as_a_fragment(tmp_path):
    _script(tmp_path, _arm("_something_unbound", "It reads a thing"))
    assert "its note reads as a fragment" in ARM(tmp_path)[0]


def test_a_plain_helper_is_not_an_arm(tmp_path):
    _script(tmp_path, "def _helper(root):\n    return []\n")
    assert ARM(tmp_path) == []


def test_an_async_arm_is_judged_too(tmp_path):
    _script(tmp_path, "async def _later_unbound(root) -> list[str]:\n    return []\n")
    assert len(ARM(tmp_path)) == 1
