"""A278 -- a docstring must not name an arm the body does not report under."""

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
    ce.check_arm_docstring_id(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


TWO_ARMS = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)

def check_beta(rep, paths):
    """A12: the beta claim."""
    add(rep, "scripts", "WARN", "A12-beta", "msg", path, 1)
'''


def test_named_arms_are_clean(tmp_path):
    rep, counts = _scan(tmp_path, TWO_ARMS)
    assert counts == [2, 2, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_arm_docstring_id(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_foreign_docstring_id_errors(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A12: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert [f["check"] for f in rep] == ["A278-arm-docstring-id"]
    assert rep[0]["level"] == "ERROR"
    assert counts == [1, 0, 0]


def test_message_names_the_function_and_both_ids(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A12: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)
'''
    rep, _ = _scan(tmp_path, mod)
    msg = rep[0]["msg"]
    assert "check_alpha" in msg and "A12" in msg and "A11" in msg


def test_error_points_at_the_arm(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A12: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)
'''
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["line"].endswith(":1")
    assert rep[0]["path"].endswith("check_evidence.py")


def test_missing_docstring_warns(tmp_path):
    mod = '''def check_alpha(rep, paths):
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert [f["level"] for f in rep] == ["WARN"]
    assert counts == [1, 0, 1]


def test_docstring_without_id_warns(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """The alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert [f["level"] for f in rep] == ["WARN"]
    assert counts == [1, 0, 1]


def test_id_inside_the_prose_is_not_a_lead(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """The alpha claim, see A11."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert [f["level"] for f in rep] == ["WARN"]
    assert counts == [1, 0, 1]


def test_one_id_of_many_is_enough(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A12: the alpha claim."""
    add(rep, "scripts", "WARN", "A12-alpha", "msg", path, 1)
    add(rep, "scripts", "ERROR", "A13-alpha-deep", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [1, 1, 0]


def test_arm_without_a_tag_id_is_skipped(tmp_path):
    mod = '''def check_dir(dp, cyc, rep):
    add(rep, cyc, "ERROR", "A0-no-evidence", "msg", dp, "")
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_non_check_function_is_ignored(tmp_path):
    mod = '''def helper(rep, paths):
    """A12: not an arm."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)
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
    ce.check_arm_docstring_id(rep, [str(tmp_path / "nope.json")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_three_arms_fill_three_cells(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg", path, 1)

def check_beta(rep, paths):
    """A12: the beta claim."""
    add(rep, "scripts", "WARN", "A11-beta", "msg", path, 1)

def check_gamma(rep, paths):
    """the gamma claim."""
    add(rep, "scripts", "WARN", "A13-gamma", "msg", path, 1)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [3, 1, 1]
    assert sorted(f["level"] for f in rep) == ["ERROR", "WARN"]
