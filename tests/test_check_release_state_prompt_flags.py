"""Tests for the cycle prompt's CLI-flag arm.

``_prompt_commands_name_flags_the_script_parses_unbound`` binds every ``--flag``
the prompt hands to a ``python scripts/<x>.py`` command to that script's own
``add_argument`` literals.
"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_prompt_commands_name_flags_the_script_parses_unbound"

PAGE = """# 循环指令

先 `python scripts/cycle_guard.py start --agent agent1`；
再 `python scripts/gate.py --rounds 4 --accuracy`；
然后 `python scripts/ledger.py --run-id 000000 --decision rejected`。
"""


def _module():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _script(tmp_path, name, flags):
    body = "import argparse\n\nparser = argparse.ArgumentParser()\n"
    for flag in flags:
        body += "parser.add_argument(%r)\n" % flag
    (tmp_path / "scripts" / name).write_text(body, encoding="utf-8")


def _root(tmp_path, page=PAGE):
    (tmp_path / "docs").mkdir()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "docs" / "SCHEDULED_CYCLE_PROMPT.md").write_text(page, encoding="utf-8")
    _script(tmp_path, "cycle_guard.py", ["--agent", "--run-id"])
    _script(tmp_path, "gate.py", ["--rounds", "--accuracy", "--reps"])
    _script(tmp_path, "ledger.py", ["--run-id", "--decision", "--comparison"])
    return tmp_path


def test_the_real_prompt_names_real_flags(arm):
    assert arm(ROOT) == []


def test_a_missing_page_is_not_judged(arm, tmp_path):
    assert arm(tmp_path) == []


def test_accepted_flags_are_fine(arm, tmp_path):
    assert arm(_root(tmp_path)) == []


def test_an_unparsed_flag_is_reported(arm, tmp_path):
    page = "# 循环指令\n\n先 `python scripts/gate.py --rounds 4 --sentinel-cases`。\n"
    bad = arm(_root(tmp_path, page=page))
    assert bad == ["docs/SCHEDULED_CYCLE_PROMPT.md hands scripts/gate.py the flag "
                   "--sentinel-cases, but scripts/gate.py declares no such add_argument"]


def test_two_unparsed_flags_on_one_command_are_both_reported(arm, tmp_path):
    page = "# 循环指令\n\n先 `python scripts/gate.py --nope --also-nope`。\n"
    bad = arm(_root(tmp_path, page=page))
    assert len(bad) == 2
    assert any("--nope" in one for one in bad)
    assert any("--also-nope" in one for one in bad)


def test_a_flag_declared_with_an_equals_form_is_accepted(arm, tmp_path):
    root = _root(tmp_path)
    _script(root, "eq.py", ["--rounds=4"])
    page = "# 循环指令\n\n先 `python scripts/eq.py --rounds 4`。\n"
    (root / "docs" / "SCHEDULED_CYCLE_PROMPT.md").write_text(page, encoding="utf-8")
    assert arm(root) == []


def test_a_script_missing_from_the_tree_is_skipped(arm, tmp_path):
    page = "# 循环指令\n\n先 `python scripts/gone.py --whatever 1`。\n"
    assert arm(_root(tmp_path, page=page)) == []


def test_a_script_without_a_parser_reports_every_flag(arm, tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "docs" / "SCHEDULED_CYCLE_PROMPT.md").write_text(
        "# 循环指令\n\n先 `python scripts/plain.py --a 1 --b 2`。\n", encoding="utf-8"
    )
    (tmp_path / "scripts" / "plain.py").write_text("x = 1\n", encoding="utf-8")
    assert len(arm(tmp_path)) == 2


def test_a_flag_in_prose_is_not_judged(arm, tmp_path):
    page = "# 循环指令\n\n不要用 `--sentinel-cases`，它在这条路上没有意义。\n"
    assert arm(_root(tmp_path, page=page)) == []


def test_a_short_flag_is_not_judged(arm, tmp_path):
    page = "# 循环指令\n\n先 `python scripts/gate.py --rounds 4 -q`。\n"
    assert arm(_root(tmp_path, page=page)) == []


def test_every_invocation_is_checked(arm, tmp_path):
    page = ("# 循环指令\n\n先 `python scripts/gate.py --nope`；\n"
            "再 `python scripts/ledger.py --also-nope`。\n")
    bad = arm(_root(tmp_path, page=page))
    assert len(bad) == 2
    assert any("scripts/gate.py" in one for one in bad)
    assert any("scripts/ledger.py" in one for one in bad)


def test_an_unparseable_script_is_skipped(arm, tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "docs" / "SCHEDULED_CYCLE_PROMPT.md").write_text(
        "# 循环指令\n\n先 `python scripts/broken.py --x 1`。\n", encoding="utf-8"
    )
    (tmp_path / "scripts" / "broken.py").write_text("def (:\n", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_real_prompt_hands_over_many_flags(arm):
    import re

    text = (ROOT / "docs" / "SCHEDULED_CYCLE_PROMPT.md").read_text(encoding="utf-8")
    cmds = re.findall(r"python\s+(scripts/[A-Za-z0-9_]+\.py)([^`\n]*)", text)
    flags = [f for _, rest in cmds for f in re.findall(r"(--[A-Za-z0-9_-]+)", rest)]
    assert len(cmds) >= 7
    assert len(flags) >= 19
    assert len(set(flags)) >= 16


def test_the_arm_is_wired_into_the_run(arm):
    text = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "bad_prompt_flags = %s(root)" % ARM in text
    assert "the cycle prompt names a flag its script does not parse: " in text


def test_the_docstring_states_what_it_measured(arm):
    doc = arm.__doc__ or ""
    assert "Measured: seven invocations name 19 flags" in doc
    assert "Not judged:" in doc
