"""A285 -- a call must hand each arm the argument its parameter expects."""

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
    ce.check_call_binding(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


TWO_ARMS = '''def check_alpha(rep, paths, alpha_counts=None):
    return

def check_beta(rep, paths, beta_counts=None):
    return

def run(rep, paths):
    alpha_counts = []
    beta_counts = []
    check_alpha(rep, paths, alpha_counts)
    check_beta(rep, paths, beta_counts)
'''


def test_bound_calls_are_clean(tmp_path):
    rep, counts = _scan(tmp_path, TWO_ARMS)
    assert counts == [2, 2, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_call_binding(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_swapped_counter_errors(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    return

def check_beta(rep, paths, beta_counts=None):
    return

def run(rep, paths):
    alpha_counts = []
    beta_counts = []
    check_alpha(rep, paths, beta_counts)
    check_beta(rep, paths, alpha_counts)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 0, 2]
    assert {f["check"] for f in rep} == {"A285-call-binding"}
    assert all(f["level"] == "ERROR" for f in rep)


def test_message_names_the_arm_and_both_counters(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    return

def run(rep, paths):
    beta_counts = []
    check_alpha(rep, paths, beta_counts)
'''
    rep, _ = _scan(tmp_path, mod)
    msg = rep[0]["msg"]
    assert "check_alpha" in msg and "beta_counts" in msg and "alpha_counts" in msg


def test_error_points_into_the_module(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    return

def run(rep, paths):
    beta_counts = []
    check_alpha(rep, paths, beta_counts)
'''
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["path"].endswith("check_evidence.py")
    assert rep[0]["line"].startswith(":")


def test_generic_parameter_name_is_not_a_swap(tmp_path):
    mod = '''def check_alpha(rep, paths, counts=None):
    return

def run(rep, paths):
    alpha_counts = []
    check_alpha(rep, paths, alpha_counts)
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [1, 1, 0]


def test_keyword_calls_bind(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    return

def run(rep, paths):
    alpha_counts = []
    check_alpha(rep, paths, alpha_counts=alpha_counts)
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [1, 1, 0]


def test_unknown_keyword_errors(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    return

def run(rep, paths):
    check_alpha(rep, paths, other_counts=[])
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert "other_counts" in rep[0]["msg"]


def test_too_few_arguments_errors(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    return

def run(rep, paths):
    check_alpha(rep)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert len(rep) == 1


def test_optional_parameter_may_be_omitted(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None, extra=None):
    return

def run(rep, paths):
    alpha_counts = []
    check_alpha(rep, paths, alpha_counts)
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [1, 1, 0]


def test_non_arm_calls_are_ignored(tmp_path):
    mod = '''def helper(rep, paths, alpha_counts=None):
    return

def run(rep, paths):
    helper(rep, paths, [])
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_module_without_run_is_silent(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    return
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_unparsable_module_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def check_alpha(:\n")
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_call_binding(rep, [str(tmp_path / "nope.json")], counts)
    assert rep == []
    assert counts == [0, 0, 0]
