"""A282 -- the cells a docstring describes must be the cells the arm fills."""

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
    ce.check_docstring_cells(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


TWO_ARMS = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: the alpha claim.

    ``alpha_counts`` is [seen, matched, unmatched].
    """
    alpha_counts[:] = [0, 0, 0]

def check_beta(rep, paths, beta_counts=None):
    """A12: the beta claim.

    ``beta_counts`` is [one thing].
    """
    beta_counts[:] = [0]
'''


def test_matching_docstrings_are_clean(tmp_path):
    rep, counts = _scan(tmp_path, TWO_ARMS)
    assert counts == [2, 2, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_docstring_cells(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_short_description_warns(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: the alpha claim.

    ``alpha_counts`` is [seen, matched].
    """
    alpha_counts[:] = [0, 0, 0]
'''
    rep, counts = _scan(tmp_path, mod)
    assert [f["check"] for f in rep] == ["A282-docstring-cells"]
    assert rep[0]["level"] == "WARN"
    assert counts == [1, 0, 1]


def test_long_description_warns(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: the alpha claim.

    ``alpha_counts`` is [seen, matched, unmatched, extra].
    """
    alpha_counts[:] = [0, 0]
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert len(rep) == 1


def test_message_names_the_function_and_both_counts(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: the alpha claim.

    ``alpha_counts`` is [seen, matched].
    """
    alpha_counts[:] = [0, 0, 0]
'''
    rep, _ = _scan(tmp_path, mod)
    msg = rep[0]["msg"]
    assert "check_alpha" in msg and "2" in msg and "3" in msg


def test_warning_points_at_the_arm(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: the alpha claim.

    ``alpha_counts`` is [seen, matched].
    """
    alpha_counts[:] = [0, 0, 0]
'''
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["line"].endswith(":1")
    assert rep[0]["path"].endswith("check_evidence.py")


def test_docstring_without_a_declaration_is_skipped(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: the alpha claim, no shape given."""
    alpha_counts[:] = [0, 0, 0]
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_arm_without_reset_is_skipped(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: the alpha claim.

    ``alpha_counts`` is [seen, matched].
    """
    alpha_counts[0] += 1
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_non_check_function_is_ignored(tmp_path):
    mod = '''def helper(rep, paths, alpha_counts=None):
    """A11: not an arm.

    ``alpha_counts`` is [seen, matched].
    """
    alpha_counts[:] = [0, 0, 0]
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_reset_must_be_a_literal(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: the alpha claim.

    ``alpha_counts`` is [seen, matched].
    """
    alpha_counts[:] = [0] * 2
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_single_cell_matches(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: the alpha claim.

    ``alpha_counts`` is [seen].
    """
    alpha_counts[:] = [0]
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
    ce.check_docstring_cells(rep, [str(tmp_path / "nope.json")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_three_arms_fill_three_cells(tmp_path):
    mod = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: a.

    ``alpha_counts`` is [seen].
    """
    alpha_counts[:] = [0]

def check_beta(rep, paths, beta_counts=None):
    """A12: b.

    ``beta_counts`` is [seen, matched].
    """
    beta_counts[:] = [0, 0, 0]

def check_gamma(rep, paths, gamma_counts=None):
    """A13: c, no shape."""
    gamma_counts[:] = [0, 0]
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 1, 1]
    assert len(rep) == 1
