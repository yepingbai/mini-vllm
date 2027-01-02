"""A266 -- a check's docstring arm id must be one it emits."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, source):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    scripts = root / "scripts"
    scripts.mkdir()
    if source is not None:
        (scripts / "check_evidence.py").write_text(source, encoding="utf-8")
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, source):
    rep = []
    counts = []
    ce.check_arm_id_emission(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


GOOD = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""


def _unused():
    add(rep, "scripts", "WARN", "A11-alpha", "msg")
'''


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, None)
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_matching_arm_is_clean(tmp_path):
    src = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg")
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 1, 1, 0]
    assert rep == []


def test_mismatched_arm_warns(tmp_path):
    src = '''def check_alpha(rep, paths):
    """A77: the alpha claim."""
    add(rep, "scripts", "WARN", "A88-alpha", "msg")
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A266-arm-id-emission"
    assert rep[0]["level"] == "WARN"


def test_message_names_both_ids(tmp_path):
    src = '''def check_alpha(rep, paths):
    """A77: the alpha claim."""
    add(rep, "scripts", "WARN", "A88-alpha", "msg")
'''
    rep, counts = _scan(tmp_path, src)
    assert "A77" in rep[0]["msg"]
    assert "A88" in rep[0]["msg"]


def test_companion_id_is_allowed(tmp_path):
    src = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg")
    add(rep, "scripts", "WARN", "A12-alpha", "msg")
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 2, 1, 0]
    assert rep == []


def test_undocumented_function_is_ignored(tmp_path):
    src = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "msg")
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [0, 0, 0, 0]


def test_non_checker_function_is_ignored(tmp_path):
    src = '''def helper(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A99-alpha", "msg")
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [0, 0, 0, 0]


def test_dynamic_tag_is_not_an_emission(tmp_path):
    src = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    tag = "A11-alpha"
    add(rep, "scripts", "WARN", tag, "msg")
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 0, 0, 1]


def test_short_add_call_is_ignored(tmp_path):
    src = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN")
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 0, 0, 1]


def test_two_functions_are_two_cells(tmp_path):
    src = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg")


def check_beta(rep, paths):
    """A22: the beta claim."""
    add(rep, "scripts", "WARN", "A33-beta", "msg")
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [2, 2, 1, 1]


def test_leading_token_only(tmp_path):
    src = '''def check_alpha(rep, paths):
    """Reads A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg")
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [0, 0, 0, 0]


def test_message_points_at_the_definition(tmp_path):
    src = '''"""Module."""


def check_alpha(rep, paths):
    """A77: the alpha claim."""
    add(rep, "scripts", "WARN", "A88-alpha", "msg")
'''
    rep, counts = _scan(tmp_path, src)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert rep[0]["line"].endswith(":4")


def test_unparsable_source_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def check_alpha(:\n")
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_arm_id_emission(rep, [str(tmp_path / "nope" / "x.json")], counts)
    assert counts == [0, 0, 0, 0]
    assert rep == []
