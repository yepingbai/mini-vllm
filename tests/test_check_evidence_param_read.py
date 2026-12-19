"""A284 -- every parameter handed to an arm must be read by it."""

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
    ce.check_param_read(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


TWO_ARMS = '''def check_alpha(rep, paths, alpha_counts=None):
    alpha_counts[:] = [0, 0]
    rep.append(paths)

def check_beta(rep, beta_counts=None):
    beta_counts[:] = [0]
    rep.append(1)
'''


def test_read_parameters_are_clean(tmp_path):
    rep, counts = _scan(tmp_path, TWO_ARMS)
    assert counts == [2, 5, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_param_read(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_unread_counter_warns(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    rep.append(paths)
'''
    rep, counts = _scan(tmp_path, mod)
    assert [f["check"] for f in rep] == ["A284-param-read"]
    assert rep[0]["level"] == "WARN"
    assert counts == [1, 2, 1]


def test_message_names_the_function_and_the_parameter(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    rep.append(paths)
'''
    rep, _ = _scan(tmp_path, mod)
    msg = rep[0]["msg"]
    assert "check_alpha" in msg and "alpha_counts" in msg


def test_warning_points_at_the_arm(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    rep.append(paths)
'''
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["line"].endswith(":1")
    assert rep[0]["path"].endswith("check_evidence.py")


def test_parameter_read_only_for_its_own_name_is_not_a_read(tmp_path):
    mod = '''def check_alpha(rep, paths):
    alpha_counts = 1
    rep.append(paths)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 2, 0]
    assert rep == []


def test_kwonly_parameter_counts(tmp_path):
    mod = '''def check_alpha(rep, paths, *, alpha_counts=None):
    rep.append(paths)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 2, 1]
    assert len(rep) == 1


def test_arm_without_parameters_is_skipped(tmp_path):
    mod = '''def check_alpha():
    return 1
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_non_check_function_is_ignored(tmp_path):
    mod = '''def helper(rep, paths, alpha_counts=None):
    rep.append(paths)
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_two_dead_parameters_are_both_named(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    rep.append(1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 2]
    assert "paths" in rep[0]["msg"] and "alpha_counts" in rep[0]["msg"]


def test_unparsable_module_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def check_alpha(:\n")
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_param_read(rep, [str(tmp_path / "nope.json")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_three_arms_fill_three_cells(tmp_path):
    mod = '''def check_alpha(rep):
    rep.append(1)

def check_beta(rep, paths, beta_counts=None):
    rep.append(paths)

def check_gamma(rep, paths):
    rep.append(paths)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [3, 5, 1]
    assert len(rep) == 1


def test_store_context_is_not_a_read(tmp_path):
    mod = '''def check_alpha(rep, paths):
    paths = 1
    rep.append(paths)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 2, 0]
    assert rep == []
