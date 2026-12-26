"""A273 -- a check function reports only under the arm it declares."""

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
    ce.check_arm_id_ownership(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


MODULE = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg")
'''


def test_own_id_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, MODULE)
    assert counts == [1, 1, 0]
    assert rep == []


def test_starting_counters_are_zeroed(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_arm_id_ownership(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_foreign_id_warns(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg")
    add(rep, "scripts", "ERROR", "A12-beta", "other")

def check_beta(rep, paths):
    """A12: the beta claim."""
    add(rep, "scripts", "WARN", "A12-beta", "msg")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 2, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A273-arm-id-ownership"
    assert rep[0]["level"] == "WARN"


def test_message_names_both_functions(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""

def check_beta(rep, paths):
    """A12: the beta claim."""
    add(rep, "scripts", "WARN", "A12-beta", "msg")
    add(rep, "scripts", "WARN", "A11-alpha", "cross")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 1, 1]
    assert "check_beta" in rep[0]["msg"]
    assert "check_alpha" in rep[0]["msg"]


def test_declaring_nothing_emits_nothing_is_not_counted(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """The alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [0, 0, 0]
    assert rep == []


def test_no_add_call_leaves_own_id_unemitted(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 0]
    assert rep == []


def test_companion_suffix_counts_as_own_id(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha-extra", "msg")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]


def test_id_owned_by_nobody_is_not_foreign(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A99-unowned", "msg")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 0]
    assert rep == []


def test_dynamic_tag_is_ignored(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""

def check_beta(rep, paths):
    """A12: the beta claim."""
    tag = "A11-alpha"
    add(rep, "scripts", "WARN", tag, "msg")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 0, 0]


def test_two_functions_are_two_cells(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg")

def check_beta(rep, paths):
    """A12: the beta claim."""
    add(rep, "scripts", "WARN", "A12-beta", "msg")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 2, 0]


def test_duplicate_foreign_id_reported_once(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""

def check_beta(rep, paths):
    """A12: the beta claim."""
    add(rep, "scripts", "WARN", "A12-beta", "own")
    add(rep, "scripts", "WARN", "A11-alpha", "one")
    add(rep, "scripts", "WARN", "A11-beta", "two")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 1, 1]
    assert "A11-alpha, A11-beta" not in rep[0]["msg"]
    assert rep[0]["msg"].count("A11") == 1


def test_unparsable_module_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def check_alpha(:\n")
    assert counts == [0, 0, 0]
    assert rep == []


def test_message_points_at_the_offending_function(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""

def check_beta(rep, paths):
    """A12: the beta claim."""
    add(rep, "scripts", "WARN", "A12-beta", "msg")
    add(rep, "scripts", "WARN", "A11-alpha", "cross")
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert rep[0]["line"].endswith(":4")


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_arm_id_ownership(rep, [str(tmp_path / "nope" / "x.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []
