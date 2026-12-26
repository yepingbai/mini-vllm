"""A286 -- every arm id cited in this module must name an arm that exists."""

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
    ce.check_id_citation(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


TWO_ARMS = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: alpha rule."""
    add(rep, "scripts", "ERROR", "A11-alpha", "alpha broke")
    return

def check_beta(rep, paths, beta_counts=None):
    """A12: beta rule."""
    add(rep, "scripts", "ERROR", "A12-beta", "beta broke")
    return
'''


def test_declared_ids_are_clean(tmp_path):
    rep, counts = _scan(tmp_path, TWO_ARMS)
    assert counts == [2, 4, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_id_citation(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_dangling_citation_errors(tmp_path):
    mod = TWO_ARMS + "\n# see A99 for the retired rule\n"
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 4, 1]
    assert {f["check"] for f in rep} == {"A286-id-citation"}
    assert all(f["level"] == "ERROR" for f in rep)


def test_message_names_the_dangling_id(tmp_path):
    mod = TWO_ARMS + "\n# see A99 for the retired rule\n"
    rep, _ = _scan(tmp_path, mod)
    assert "A99" in rep[0]["msg"]


def test_error_points_into_the_module(tmp_path):
    mod = TWO_ARMS + "\n# see A99 for the retired rule\n"
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["path"].endswith("check_evidence.py")
    assert rep[0]["line"].startswith(":")
    assert int(rep[0]["line"][1:]) > 0


def test_docstring_declaration_counts_as_a_citation(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: alpha rule."""
    return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_constant_names_are_not_citations(tmp_path):
    mod = '''_A11_NAMES = ("a",)

def check_alpha(rep, paths, alpha_counts=None):
    """A11: alpha rule."""
    return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_ids_quoted_inside_messages_resolve(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: alpha rule."""
    add(rep, "scripts", "ERROR", "A11-alpha", "A11 broke, not A11 again")
    return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 4, 0]
    assert rep == []


def test_repeated_declaration_collapses_to_one_id(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: alpha rule."""
    return

def check_beta(rep, paths, beta_counts=None):
    """A11: the same rule from another angle."""
    return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 2, 0]
    assert rep == []


def test_module_without_arms_is_silent(tmp_path):
    mod = '''def helper(rep):
    return
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_docstring_without_colon_is_a_declaration(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11"""
    return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_undeclared_arms_are_silent(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """no id here."""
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
    ce.check_id_citation(rep, [str(tmp_path / "nope.json")], counts)
    assert rep == []
    assert counts == [0, 0, 0]
