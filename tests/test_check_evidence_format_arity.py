"""A280 -- a formatted finding message must get the arguments it asks for."""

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
    ce.check_format_arity(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


TWO_FORMATS = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "%s and %s" % (a, b), path, 1)

def check_beta(rep, paths):
    add(rep, "scripts", "ERROR", "A12-beta", "one: %d" % n, path, 1)
'''


def test_matching_arities_are_clean(tmp_path):
    rep, counts = _scan(tmp_path, TWO_FORMATS)
    assert counts == [2, 2, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_format_arity(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_short_tuple_errors(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "%s and %s" % (a,), path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert [f["check"] for f in rep] == ["A280-format-arity"]
    assert rep[0]["level"] == "ERROR"
    assert counts == [1, 0, 1]


def test_long_tuple_errors(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "one: %s" % (a, b), path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert len(rep) == 1


def test_message_names_the_function_and_both_counts(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "%s and %s" % (a,), path, 1)
'''
    rep, _ = _scan(tmp_path, mod)
    msg = rep[0]["msg"]
    assert "check_alpha" in msg and "2" in msg and "1" in msg


def test_error_points_at_the_arm(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "%s and %s" % (a,), path, 1)
'''
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["line"].endswith(":1")
    assert rep[0]["path"].endswith("check_evidence.py")


def test_plain_message_is_not_a_format(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "no placeholders here", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_mapping_format_is_skipped(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "%(a)s and %(b)s" % {"a": 1, "b": 2}, path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_escaped_percent_is_not_a_placeholder(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "100%% of %s" % (a,), path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [1, 1, 0]


def test_single_argument_without_tuple_is_counted(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "%s" % name, path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [1, 1, 0]


def test_short_add_call_is_ignored(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha")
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
    ce.check_format_arity(rep, [str(tmp_path / "nope.json")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_three_formats_fill_three_cells(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "%s" % a, path, 1)
    add(rep, "scripts", "WARN", "A12-alpha", "%s and %s" % (a,), path, 1)

def check_beta(rep, paths):
    add(rep, "scripts", "WARN", "A13-beta", "%d of %d" % (a, b), path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [3, 2, 1]
    assert len(rep) == 1
