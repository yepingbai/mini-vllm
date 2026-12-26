"""A277 -- an arm must stand on its own."""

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
    ce.check_arm_independence(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


TWO_ARMS = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)

def check_beta(rep, paths):
    """A12: the beta claim."""
    add(rep, "scripts", "WARN", "A12-beta", "msg", path, 1)
'''


def test_independent_arms_are_clean(tmp_path):
    rep, counts = _scan(tmp_path, TWO_ARMS)
    assert counts == [2, 2, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_arm_independence(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_nested_arm_warns(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    check_beta(rep, paths)

def check_beta(rep, paths):
    """A12: the beta claim."""
    add(rep, "scripts", "WARN", "A12-beta", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 1, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A277-arm-independence"
    assert rep[0]["level"] == "WARN"


def test_message_names_both_arms(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    check_beta(rep, paths)

def check_beta(rep, paths):
    """A12: the beta claim."""
    add(rep, "scripts", "WARN", "A12-beta", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert "check_alpha" in rep[0]["msg"]
    assert "check_beta" in rep[0]["msg"]


def test_self_call_is_not_a_nest(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    if False:
        check_alpha(rep, paths)
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_helper_call_is_not_a_nest(tmp_path):
    mod = '''def _helper(rep, paths):
    """A helper."""

def check_alpha(rep, paths):
    """A11: the alpha claim."""
    _helper(rep, paths)
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_duplicate_nest_reported_once(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    check_beta(rep, paths)
    check_beta(rep, paths)

def check_beta(rep, paths):
    """A12: the beta claim."""
    add(rep, "scripts", "WARN", "A12-beta", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 1, 1]
    assert rep[0]["msg"].count("check_beta") == 1


def test_attribute_call_is_not_counted(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    self.check_beta(rep, paths)
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)

def check_beta(rep, paths):
    """A12: the beta claim."""
    add(rep, "scripts", "WARN", "A12-beta", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 2, 0]


def test_three_arms_are_three_cells(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    check_gamma(rep, paths)

def check_beta(rep, paths):
    """A12: the beta claim."""
    add(rep, "scripts", "WARN", "A12-beta", "msg", path, 1)

def check_gamma(rep, paths):
    """A13: the gamma claim."""
    add(rep, "scripts", "WARN", "A13-gamma", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [3, 2, 1]


def test_module_without_arms_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def _helper():\n    pass\n")
    assert counts == [0, 0, 0]
    assert rep == []


def test_unparsable_module_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def check_alpha(:\n")
    assert counts == [0, 0, 0]
    assert rep == []


def test_message_points_at_the_calling_arm(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    check_beta(rep, paths)

def check_beta(rep, paths):
    """A12: the beta claim."""
    add(rep, "scripts", "WARN", "A12-beta", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert str(rep[0]["line"]).startswith(":")


def test_message_explains_the_double_count(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    check_beta(rep, paths)

def check_beta(rep, paths):
    """A12: the beta claim."""
    add(rep, "scripts", "WARN", "A12-beta", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert "twice" in rep[0]["msg"]


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_arm_independence(rep, [str(tmp_path / "nope" / "x.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []
