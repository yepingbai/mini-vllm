"""A268 -- an arm's documented counter tuple must match what it resets."""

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
    ce.check_counter_arity(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, None)
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_matching_arity_is_clean(tmp_path):
    src = '''def check_alpha(rep, paths, alpha_counts=None):
    """A1: the alpha claim.

    ``alpha_counts`` is [row(s) read, row(s) agreeing, row(s) disagreeing].
    """
    alpha_counts = alpha_counts if alpha_counts is not None else []
    alpha_counts[:] = [0, 0, 0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 3, 1, 0]
    assert rep == []


def test_mismatched_arity_warns(tmp_path):
    src = '''def check_alpha(rep, paths, alpha_counts=None):
    """A1: the alpha claim.

    ``alpha_counts`` is [row(s) read, row(s) disagreeing].
    """
    alpha_counts = alpha_counts if alpha_counts is not None else []
    alpha_counts[:] = [0, 0, 0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 2, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A268-counter-arity"
    assert rep[0]["level"] == "WARN"


def test_message_names_the_counter(tmp_path):
    src = '''def check_alpha(rep, paths, beta_counts=None):
    """A1: the beta claim.

    ``beta_counts`` is [row(s) read].
    """
    beta_counts = beta_counts if beta_counts is not None else []
    beta_counts[:] = [0, 0]
'''
    rep, counts = _scan(tmp_path, src)
    assert "beta_counts" in rep[0]["msg"]
    assert "check_alpha" in rep[0]["msg"]


def test_undocumented_counter_is_ignored(tmp_path):
    src = '''def check_alpha(rep, paths, alpha_counts=None):
    """A1: the alpha claim."""
    alpha_counts = alpha_counts if alpha_counts is not None else []
    alpha_counts[:] = [0, 0, 0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_documented_without_reset_warns(tmp_path):
    src = '''def check_alpha(rep, paths, gamma_counts=None):
    """A1: the gamma claim.

    ``gamma_counts`` is [row(s) read, row(s) disagreeing].
    """
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 2, 0, 1]
    assert "no such list at all" in rep[0]["msg"]


def test_non_slice_assignment_is_not_a_reset(tmp_path):
    src = '''def check_alpha(rep, paths, eps_counts=None):
    """A1: the eps claim.

    ``eps_counts`` is [row(s) read, row(s) disagreeing].
    """
    eps_counts = [0, 0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 2, 0, 1]


def test_two_arms_are_two_cells(tmp_path):
    src = '''def check_alpha(rep, paths, a_counts=None):
    """A1: the alpha claim.

    ``a_counts`` is [row(s) read].
    """
    a_counts[:] = [0]


def check_beta(rep, paths, b_counts=None):
    """A2: the beta claim.

    ``b_counts`` is [row(s) read, row(s) disagreeing].
    """
    b_counts[:] = [0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [2, 3, 1, 1]


def test_trailing_comma_still_counts(tmp_path):
    src = '''def check_alpha(rep, paths, zeta_counts=None):
    """A1: the zeta claim.

    ``zeta_counts`` is [row(s) read, row(s) disagreeing,]
    """
    zeta_counts[:] = [0, 0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 2, 1, 0]
    assert rep == []


def test_non_checker_function_is_ignored(tmp_path):
    src = '''def helper(rep, paths, h_counts=None):
    """A1: the helper claim.

    ``h_counts`` is [row(s) read, row(s) disagreeing].
    """
    h_counts[:] = [0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [0, 0, 0, 0]


def test_unparsable_source_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def check_alpha(:\n")
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_message_points_at_the_definition(tmp_path):
    src = '''"""Module."""


def check_alpha(rep, paths, delta_counts=None):
    """A1: the delta claim.

    ``delta_counts`` is [row(s) read].
    """
    delta_counts[:] = [0, 0]
'''
    rep, counts = _scan(tmp_path, src)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert rep[0]["line"].endswith(":4")


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_counter_arity(rep, [str(tmp_path / "nope" / "x.json")], counts)
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_last_reset_defines_the_arity(tmp_path):
    src = '''def check_alpha(rep, paths, n_counts=None):
    """A1: the n claim.

    ``n_counts`` is [row(s) read, row(s) disagreeing].
    """
    n_counts[:] = [0, 0, 0]
    n_counts[:] = [0, 0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 2, 1, 0]
    assert rep == []
