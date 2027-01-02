"""A269 -- the counter an arm documents must be a parameter it accepts."""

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
    ce.check_counter_parameter(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, None)
    assert counts == [0, 0, 0]
    assert rep == []


def test_documented_parameter_is_clean(tmp_path):
    src = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: the alpha claim.

    ``alpha_counts`` is [row(s) read, row(s) disagreeing].
    """
    alpha_counts[:] = [0, 0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 1, 0]
    assert rep == []


def test_renamed_counter_warns(tmp_path):
    src = '''def check_alpha(rep, paths, beta_counts=None):
    """A11: the alpha claim.

    ``gamma_counts`` is [row(s) read, row(s) disagreeing].
    """
    gamma_counts[:] = [0, 0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A269-counter-parameter"
    assert rep[0]["level"] == "WARN"


def test_message_names_both_counters(tmp_path):
    src = '''def check_alpha(rep, paths, beta_counts=None):
    """A11: the alpha claim.

    ``gamma_counts`` is [row(s) read].
    """
    gamma_counts[:] = [0]
'''
    rep, counts = _scan(tmp_path, src)
    assert "gamma_counts" in rep[0]["msg"]
    assert "beta_counts" in rep[0]["msg"]


def test_keyword_only_parameter_counts(tmp_path):
    src = '''def check_alpha(rep, paths, *, eps_counts=None):
    """A11: the eps claim.

    ``eps_counts`` is [row(s) read].
    """
    eps_counts[:] = [0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 1, 0]
    assert rep == []


def test_undocumented_arm_is_ignored(tmp_path):
    src = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: the alpha claim."""
    alpha_counts[:] = [0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [0, 0, 0]
    assert rep == []


def test_non_checker_function_is_ignored(tmp_path):
    src = '''def helper(rep, paths, alpha_counts=None):
    """A11: the alpha claim.

    ``alpha_counts`` is [row(s) read].
    """
    alpha_counts[:] = [0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [0, 0, 0]


def test_two_arms_are_two_cells(tmp_path):
    src = '''def check_alpha(rep, paths, a_counts=None):
    """A11: the alpha claim.

    ``a_counts`` is [row(s) read].
    """
    a_counts[:] = [0]


def check_beta(rep, paths, b_counts=None):
    """A12: the beta claim.

    ``c_counts`` is [row(s) read].
    """
    c_counts[:] = [0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [2, 1, 1]


def test_no_counter_accepted_at_all(tmp_path):
    src = '''def check_alpha(rep, paths):
    """A11: the alpha claim.

    ``alpha_counts`` is [row(s) read].
    """
    alpha_counts[:] = [0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 0, 1]
    assert "no counter at all" in rep[0]["msg"]


def test_unparsable_source_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def check_alpha(:\n")
    assert counts == [0, 0, 0]
    assert rep == []


def test_message_points_at_the_definition(tmp_path):
    src = '''"""Module."""


def check_alpha(rep, paths, delta_counts=None):
    """A11: the delta claim.

    ``omega_counts`` is [row(s) read].
    """
    omega_counts[:] = [0]
'''
    rep, counts = _scan(tmp_path, src)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert rep[0]["line"].endswith(":4")


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_counter_parameter(rep, [str(tmp_path / "nope" / "x.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_name_must_be_a_full_word_boundary(tmp_path):
    src = '''def check_alpha(rep, paths, my_alpha_counts=None):
    """A11: the alpha claim.

    ``alpha_counts`` is [row(s) read].
    """
    alpha_counts[:] = [0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 0, 1]


def test_documented_name_is_case_sensitive(tmp_path):
    src = '''def check_alpha(rep, paths, Alpha_Counts=None):
    """A11: the alpha claim.

    ``alpha_counts`` is [row(s) read].
    """
    alpha_counts[:] = [0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 0, 1]
