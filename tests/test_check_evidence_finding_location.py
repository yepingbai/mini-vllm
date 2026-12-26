"""A274 -- every reported finding must name the artifact it was found in."""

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
    ce.check_finding_location(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


MODULE = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)
'''


def test_all_calls_located_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, MODULE)
    assert counts == [1, 1, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_finding_location(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_missing_location_warns(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A274-finding-location"
    assert rep[0]["level"] == "WARN"


def test_empty_constant_path_warns(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg", "", 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]


def test_none_constant_path_warns(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg", None, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]


def test_dynamic_expression_counts_as_a_location(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg", loc(path, "needle"), 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]


def test_keyword_path_counts_as_a_location(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path=path, line=1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]


def test_empty_keyword_path_warns(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path="", line=1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]


def test_non_add_call_is_ignored(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    record("A11-alpha", "msg")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [0, 0, 0]
    assert rep == []


def test_two_calls_are_two_cells(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "one", path, 1)
    add(rep, "scripts", "WARN", "A11-beta", "two")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 1, 1]
    assert len(rep) == 1


def test_unparsable_module_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def check_alpha(:\n")
    assert counts == [0, 0, 0]
    assert rep == []


def test_message_points_at_the_module(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg")
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert rep[0]["line"].endswith(":3")


def test_message_names_the_call(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg")
'''
    rep, counts = _scan(tmp_path, mod)
    assert "add() call" in rep[0]["msg"]


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_finding_location(rep, [str(tmp_path / "nope" / "x.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []
