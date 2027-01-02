"""A279 -- a line number must be read out of the file the finding names."""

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
    ce.check_line_source(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


TWO_LOCS = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "msg", source, loc(source, "add(rep,"))

def check_beta(rep, paths):
    add(rep, "scripts", "ERROR", "A12-beta", "msg", gate, loc(gate, "ok"))
'''


def test_matching_locs_are_clean(tmp_path):
    rep, counts = _scan(tmp_path, TWO_LOCS)
    assert counts == [2, 2, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_line_source(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_foreign_loc_errors(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "msg", gate, loc(source, "add(rep,"))
'''
    rep, counts = _scan(tmp_path, mod)
    assert [f["check"] for f in rep] == ["A279-line-source"]
    assert rep[0]["level"] == "ERROR"
    assert counts == [1, 0, 1]


def test_message_names_the_function_and_both_files(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "msg", gate, loc(source, "add(rep,"))
'''
    rep, _ = _scan(tmp_path, mod)
    msg = rep[0]["msg"]
    assert "check_alpha" in msg and "A11-alpha" in msg
    assert "gate" in msg and "source" in msg


def test_error_points_at_the_arm(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "msg", gate, loc(source, "add(rep,"))
'''
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["line"].endswith(":1")
    assert rep[0]["path"].endswith("check_evidence.py")


def test_literal_line_is_not_a_loc(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "msg", gate, ":7")
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_short_add_call_is_ignored(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "msg", gate)
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_bare_loc_call_is_ignored(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "msg", gate, loc())
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_non_add_call_is_ignored(tmp_path):
    mod = '''def check_alpha(rep, paths):
    note(rep, "scripts", "WARN", "A11-alpha", "msg", gate, loc(source, "x"))
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_attribute_add_call_is_ignored(tmp_path):
    mod = '''def check_alpha(rep, paths):
    rep.add(rep, "scripts", "WARN", "A11-alpha", "msg", gate, loc(source, "x"))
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
    ce.check_line_source(rep, [str(tmp_path / "nope.json")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_three_locs_fill_three_cells(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "msg", source, loc(source, "a"))
    add(rep, "scripts", "WARN", "A12-alpha", "msg", gate, loc(source, "a"))

def check_beta(rep, paths):
    add(rep, "scripts", "WARN", "A13-beta", "msg", gate, loc(gate, "b"))
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [3, 2, 1]
    assert len(rep) == 1


def test_helper_body_is_scanned(tmp_path):
    mod = '''def _helper(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "msg", gate, loc(source, "a"))
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert "_helper" in rep[0]["msg"]
