"""A270 -- every cell a counter opens must be written by its arm."""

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
    ce.check_counter_cell_fill(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, None)
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_all_cells_written_is_clean(tmp_path):
    src = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: the alpha claim."""
    alpha_counts = alpha_counts if alpha_counts is not None else []
    alpha_counts[:] = [0, 0]
    alpha_counts[0] += 1
    alpha_counts[1] += 1
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 2, 1, 0]
    assert rep == []


def test_unwritten_cell_warns(tmp_path):
    src = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: the alpha claim."""
    alpha_counts[:] = [0, 0]
    alpha_counts[0] += 1
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 2, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A270-counter-cell-fill"
    assert rep[0]["level"] == "WARN"


def test_message_names_the_missing_cell(tmp_path):
    src = '''def check_alpha(rep, paths, beta_counts=None):
    """A11: the beta claim."""
    beta_counts[:] = [0, 0, 0]
    beta_counts[0] += 1
'''
    rep, counts = _scan(tmp_path, src)
    assert "beta_counts" in rep[0]["msg"]
    assert "1, 2" in rep[0]["msg"]


def test_plain_store_counts_as_a_write(tmp_path):
    src = '''def check_alpha(rep, paths, gamma_counts=None):
    """A11: the gamma claim."""
    gamma_counts[:] = [0, 0]
    gamma_counts[0] = 4
    gamma_counts[1] = 5
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 2, 1, 0]


def test_whole_list_reassignment_fills_every_cell(tmp_path):
    src = '''def check_alpha(rep, paths, eps_counts=None):
    """A11: the eps claim."""
    eps_counts[:] = [0, 0, 0]
    eps_counts[:] = [1, 2, 3]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 3, 1, 0]


def test_arm_without_reset_is_ignored(tmp_path):
    src = '''def check_alpha(rep, paths, alpha_counts=None):
    """A11: the alpha claim."""
    alpha_counts[0] += 1
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [0, 0, 0, 0]


def test_non_counter_list_is_ignored(tmp_path):
    src = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    notes = []
    notes[:] = [0, 0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [0, 0, 0, 0]


def test_non_checker_function_is_ignored(tmp_path):
    src = '''def helper(rep, paths):
    """A11: the helper claim."""
    h_counts = []
    h_counts[:] = [0, 0]
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [0, 0, 0, 0]


def test_loop_increment_is_recognised(tmp_path):
    src = '''def check_alpha(rep, paths, zeta_counts=None):
    """A11: the zeta claim."""
    zeta_counts[:] = [0, 0]
    for _ in range(1):
        zeta_counts[0] += 1
    zeta_counts[1] += 1
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 2, 1, 0]


def test_two_arms_are_two_cells(tmp_path):
    src = '''def check_alpha(rep, paths, a_counts=None):
    """A11: the alpha claim."""
    a_counts[:] = [0]
    a_counts[0] += 1


def check_beta(rep, paths, b_counts=None):
    """A12: the beta claim."""
    b_counts[:] = [0, 0]
    b_counts[1] += 1
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [2, 3, 1, 1]


def test_unparsable_source_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def check_alpha(:\n")
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_message_points_at_the_reset(tmp_path):
    src = '''def check_alpha(rep, paths, delta_counts=None):
    """A11: the delta claim."""
    delta_counts[:] = [0, 0]
'''
    rep, counts = _scan(tmp_path, src)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert rep[0]["line"].endswith(":3")


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_counter_cell_fill(rep, [str(tmp_path / "nope" / "x.json")], counts)
    assert counts == [0, 0, 0, 0]
    assert rep == []
