"""A264 -- every check the module defines must be one run() reaches."""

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
    ce.check_checker_reachability(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


GOOD = """def add(rep):
    rep.append(1)


def check_alpha(rep):
    pass


def run(rep):
    check_alpha(rep)
"""


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, None)
    assert counts == [0, 0, 0]
    assert rep == []


def test_reached_check_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, GOOD)
    assert counts == [1, 1, 0]
    assert rep == []


def test_unreached_check_warns(tmp_path):
    src = GOOD + """

def check_beta(rep):
    pass
"""
    rep, counts = _scan(tmp_path, src)
    assert counts == [2, 1, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A264-checker-reachability"
    assert rep[0]["level"] == "WARN"


def test_helper_is_not_a_check(tmp_path):
    rep, counts = _scan(tmp_path, GOOD)
    assert counts[0] == 1


def test_no_run_means_nothing_is_reached(tmp_path):
    src = """def check_alpha(rep):
    pass
"""
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 0, 1]
    assert len(rep) == 1


def test_call_inside_a_loop_is_reached(tmp_path):
    src = """def check_alpha(rep):
    pass


def run(rep):
    for _ in range(2):
        check_alpha(rep)
"""
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 1, 0]
    assert rep == []


def test_call_inside_a_conditional_is_reached(tmp_path):
    src = """def check_alpha(rep):
    pass


def run(rep, flag=False):
    if flag:
        check_alpha(rep)
"""
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 1, 0]


def test_nested_definition_is_not_counted(tmp_path):
    src = """def run(rep):
    def check_inner(rep):
        pass
    check_inner(rep)
"""
    rep, counts = _scan(tmp_path, src)
    assert counts == [0, 0, 0]
    assert rep == []


def test_attribute_call_does_not_reach(tmp_path):
    src = """def check_alpha(rep):
    pass


def run(rep):
    module.check_alpha(rep)
"""
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 0, 1]
    assert len(rep) == 1


def test_two_definitions_of_one_name_count_once(tmp_path):
    src = GOOD + """

def check_alpha(rep):
    pass
"""
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 1, 0]


def test_message_names_the_function(tmp_path):
    src = GOOD + """

def check_gamma(rep):
    pass
"""
    rep, counts = _scan(tmp_path, src)
    assert "check_gamma" in rep[0]["msg"]


def test_message_points_at_the_module(tmp_path):
    src = GOOD + """

def check_gamma(rep):
    pass
"""
    rep, counts = _scan(tmp_path, src)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert rep[0]["line"].endswith(":13")


def test_unparsable_source_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def check_alpha(:\n")
    assert counts == [0, 0, 0]
    assert rep == []


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_checker_reachability(rep, [str(tmp_path / "nope" / "x.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []
