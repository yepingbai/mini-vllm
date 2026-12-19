"""A287 -- an arm id must be declared by exactly one arm."""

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
    ce.check_id_uniqueness(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


TWO_ARMS = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: alpha rule."""
    return

def check_beta(rep, paths, beta_counts=None):
    """A12: beta rule."""
    return
'''


def test_distinct_declarations_are_clean(tmp_path):
    rep, counts = _scan(tmp_path, TWO_ARMS)
    assert counts == [2, 2, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_id_uniqueness(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_shared_declaration_errors(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: alpha rule."""
    return

def check_beta(rep, paths, beta_counts=None):
    """A11: beta rule."""
    return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 0, 1]
    assert {f["check"] for f in rep} == {"A287-id-uniqueness"}
    assert all(f["level"] == "ERROR" for f in rep)


def test_message_names_both_arms_and_the_id(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: alpha rule."""
    return

def check_beta(rep, paths, beta_counts=None):
    """A11: beta rule."""
    return
'''
    rep, _ = _scan(tmp_path, mod)
    msg = rep[0]["msg"]
    assert "A11" in msg and "check_alpha" in msg and "check_beta" in msg


def test_error_points_into_the_module(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: alpha rule."""
    return

def check_beta(rep, paths, beta_counts=None):
    """A11: beta rule."""
    return
'''
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["path"].endswith("check_evidence.py")
    assert rep[0]["line"].startswith(":")
    assert int(rep[0]["line"][1:]) > 0


def test_docstring_without_colon_is_a_declaration(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11"""
    return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_three_arms_sharing_an_id_report_once(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: alpha rule."""
    return

def check_beta(rep, paths, beta_counts=None):
    """A11: beta rule."""
    return

def check_gamma(rep, paths, gamma_counts=None):
    """A11: gamma rule."""
    return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [3, 0, 1]
    assert len(rep) == 1


def test_arm_without_an_id_is_ignored(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """no id here."""
    return
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_non_arm_functions_are_ignored(tmp_path):
    mod = '''def helper(rep):
    """A11: not an arm."""
    return

def check_alpha(rep, paths, alpha_counts=None):
    """A11: alpha rule."""
    return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_two_shared_ids_report_twice(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: alpha rule."""
    return

def check_beta(rep, paths, beta_counts=None):
    """A11: beta rule."""
    return

def check_gamma(rep, paths, gamma_counts=None):
    """A12: gamma rule."""
    return

def check_delta(rep, paths, delta_counts=None):
    """A12: delta rule."""
    return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [4, 0, 2]
    assert len(rep) == 2


def test_module_without_arms_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "X = 1\n")
    assert rep == []
    assert counts == [0, 0, 0]


def test_unparsable_module_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def check_alpha(:\n")
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_id_uniqueness(rep, [str(tmp_path / "nope.json")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_id_in_the_body_is_not_a_declaration(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """alpha rule."""
    add(rep, "scripts", "ERROR", "A11-alpha", "alpha broke")
    return
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]
