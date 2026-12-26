"""A275 -- a finding must report under a level the summary separates."""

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
    ce.check_finding_level(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


MODULE = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "ERROR", "A11-alpha", "msg", path, 1)
    add(rep, "scripts", "WARN", "A11-alpha-warn", "msg", path, 1)
'''


def test_warn_and_error_are_clean(tmp_path):
    rep, counts = _scan(tmp_path, MODULE)
    assert counts == [2, 2, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_finding_level(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_misspelled_level_warns(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARNING", "A11-alpha", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A275-finding-level"
    assert rep[0]["level"] == "WARN"


def test_message_names_the_level(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "FATAL", "A11-alpha", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert "FATAL" in rep[0]["msg"]


def test_dynamic_level_is_skipped(tmp_path):
    mod = '''def check_alpha(rep, paths, level="FATAL"):
    """A11: the alpha claim."""
    add(rep, "scripts", level, "A11-alpha", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [0, 0, 0]
    assert rep == []


def test_keyword_level_counts(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", check="A11-alpha", level="ERROR", msg="msg", path=path)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_keyword_misspelling_warns(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", check="A11-alpha", level="NOTICE", msg="msg", path=path)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]


def test_non_add_call_is_ignored(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    record("scripts", "ERROR", "A11-alpha", "msg")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [0, 0, 0]


def test_two_levels_are_two_cells(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "ERROR", "A11-alpha", "msg", path, 1)
    add(rep, "scripts", "INFO", "A11-info", "msg", path, 1)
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
    add(rep, "scripts", "TRACE", "A11-alpha", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert rep[0]["line"].endswith(":3")


def test_message_explains_the_folding(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "TRACE", "A11-alpha", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert "advisory" in rep[0]["msg"]


def test_call_without_a_level_is_skipped(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [0, 0, 0]
    assert rep == []


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_finding_level(rep, [str(tmp_path / "nope" / "x.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []
