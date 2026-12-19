"""A281 -- a counter belongs to one arm."""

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
    ce.check_counter_owner(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


TWO_ARMS = '''def check_alpha(rep, paths, alpha_counts=None):
    alpha_counts = alpha_counts if alpha_counts is not None else []
    alpha_counts[:] = [0, 0]
    alpha_counts[0] += 1

def check_beta(rep, paths, beta_counts=None):
    beta_counts = beta_counts if beta_counts is not None else []
    beta_counts[:] = [0, 0]
    beta_counts[1] += 1
'''


def test_one_counter_per_arm_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, TWO_ARMS)
    assert counts == [2, 2, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_counter_owner(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_two_counters_in_one_arm_errors(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None, beta_counts=None):
    alpha_counts[:] = [0, 0]
    beta_counts[:] = [0, 0]
'''
    rep, counts = _scan(tmp_path, mod)
    assert [f["check"] for f in rep] == ["A281-counter-owner"]
    assert rep[0]["level"] == "ERROR"
    assert counts == [1, 2, 1]


def test_shared_counter_errors(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    alpha_counts[:] = [0, 0]

def check_beta(rep, paths, alpha_counts=None):
    alpha_counts[0] += 1
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 0, 1]
    assert len(rep) == 1
    assert "alpha_counts" in rep[0]["msg"]


def test_message_names_both_arms_of_a_shared_counter(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    alpha_counts[:] = [0, 0]

def check_beta(rep, paths, alpha_counts=None):
    alpha_counts[0] += 1
'''
    rep, _ = _scan(tmp_path, mod)
    assert "check_alpha" in rep[0]["msg"] and "check_beta" in rep[0]["msg"]


def test_message_names_the_counters_of_a_greedy_arm(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None, beta_counts=None):
    alpha_counts[:] = [0, 0]
    beta_counts[:] = [0, 0]
'''
    rep, _ = _scan(tmp_path, mod)
    msg = rep[0]["msg"]
    assert "check_alpha" in msg and "alpha_counts" in msg and "beta_counts" in msg


def test_error_points_at_the_arm(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None, beta_counts=None):
    alpha_counts[:] = [0, 0]
    beta_counts[:] = [0, 0]
'''
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["line"].endswith(":1")
    assert rep[0]["path"].endswith("check_evidence.py")


def test_arm_without_a_counter_is_skipped(tmp_path):
    mod = '''def check_alpha(rep, paths):
    return

def check_beta(rep, paths, beta_counts=None):
    beta_counts[:] = [0, 0]
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [1, 1, 0]


def test_non_check_function_is_ignored(tmp_path):
    mod = '''def helper(rep, paths, alpha_counts=None, beta_counts=None):
    alpha_counts[:] = [0, 0]
    beta_counts[:] = [0, 0]
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_local_list_is_not_a_counter(tmp_path):
    mod = '''def check_alpha(rep, paths):
    tmp_counts = []
    tmp_counts.append(1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_augmented_cell_write_counts_as_ownership(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    alpha_counts[0] += 1
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_unparsable_module_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def check_alpha(:\n")
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_counter_owner(rep, [str(tmp_path / "nope.json")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_three_arms_fill_three_cells(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    alpha_counts[:] = [0, 0]

def check_beta(rep, paths, beta_counts=None, alpha_counts=None):
    beta_counts[:] = [0, 0]
    alpha_counts[:] = [0, 0]

def check_gamma(rep, paths):
    return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 1, 2]
    assert len(rep) == 2
