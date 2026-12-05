"""A276 -- an arm that cannot report cannot hold its invariant."""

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
    ce.check_arm_can_report(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


MODULE = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)
'''


def test_reporting_arm_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, MODULE)
    assert counts == [1, 1, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_arm_can_report(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_mute_arm_warns(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    counts[0] += 1
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A276-arm-cannot-report"
    assert rep[0]["level"] == "WARN"


def test_message_names_the_arm(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    counts[0] += 1
'''
    rep, counts = _scan(tmp_path, mod)
    assert "check_alpha" in rep[0]["msg"]


def test_non_check_function_is_ignored(tmp_path):
    mod = '''def helper(rep, paths):
    counts[0] += 1
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [0, 0, 0]
    assert rep == []


def test_nested_add_call_still_counts(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    for one in paths:
        add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_add_inside_a_helper_nested_in_the_arm_counts(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    def inner():
        add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)
    inner()
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]


def test_two_arms_are_two_cells(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)

def check_beta(rep, paths):
    """A12: the beta claim."""
    counts[1] += 1
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 1, 1]
    assert len(rep) == 1


def test_non_add_call_does_not_count_as_reporting(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    report(rep, "scripts", "WARN", "A11-alpha", "msg")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]


def test_unparsable_module_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def check_alpha(:\n")
    assert counts == [0, 0, 0]
    assert rep == []


def test_message_points_at_the_mute_arm(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    counts[0] += 1
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert str(rep[0]["line"]).startswith(":")


def test_message_explains_the_quiet_counter(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    counts[0] += 1
'''
    rep, counts = _scan(tmp_path, mod)
    assert "counter" in rep[0]["msg"]


def test_module_without_arms_is_silent(tmp_path):
    mod = '''def helper(rep, paths):
    """A helper."""
    pass
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [0, 0, 0]
    assert rep == []


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_arm_can_report(rep, [str(tmp_path / "nope" / "x.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []
