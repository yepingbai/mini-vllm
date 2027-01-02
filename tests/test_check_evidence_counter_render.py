"""A267 -- every counter main() collects must be rendered by a summary."""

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
    ce.check_counter_render(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


GOOD = '''def run(rep, alpha_counts=None):
    pass


def main():
    alpha_counts = []
    run([], alpha_counts=alpha_counts)
    print(f"alpha: {alpha_counts[0]}")
'''


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, None)
    assert counts == [0, 0, 0]
    assert rep == []


def test_rendered_counter_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, GOOD)
    assert counts == [1, 1, 0]
    assert rep == []


def test_unrendered_counter_warns(tmp_path):
    src = '''def run(rep):
    pass


def main():
    beta_counts = []
    run([])
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A267-counter-render"
    assert rep[0]["level"] == "WARN"


def test_message_names_the_counter(tmp_path):
    src = '''def run(rep):
    pass


def main():
    gamma_counts = []
    run([])
'''
    rep, counts = _scan(tmp_path, src)
    assert "gamma_counts" in rep[0]["msg"]


def test_render_from_another_function_counts(tmp_path):
    src = '''def run(rep):
    pass


def main():
    eps_counts = []
    run([])


def summary():
    print(f"eps: {eps_counts[0]}")
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 1, 0]
    assert rep == []


def test_render_outside_a_print_does_not_count(tmp_path):
    src = '''def run(rep):
    pass


def main():
    zeta_counts = []
    run([])
    total = zeta_counts[0] + 1
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [1, 0, 1]


def test_non_counter_list_is_ignored(tmp_path):
    src = '''def run(rep):
    pass


def main():
    notes = []
    run([])
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [0, 0, 0]
    assert rep == []


def test_non_empty_list_is_not_a_counter(tmp_path):
    src = '''def run(rep):
    pass


def main():
    seed_counts = [1]
    run([])
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [0, 0, 0]


def test_two_counters_are_two_cells(tmp_path):
    src = '''def run(rep):
    pass


def main():
    a_counts = []
    b_counts = []
    run([])
    print(a_counts[0])
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [2, 1, 1]


def test_counters_outside_main_are_ignored(tmp_path):
    src = '''def helper():
    other_counts = []


def main():
    run([])
    print(other_counts)
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [0, 0, 0]


def test_no_main_is_silent(tmp_path):
    src = '''def check_alpha(rep):
    pass
'''
    rep, counts = _scan(tmp_path, src)
    assert counts == [0, 0, 0]


def test_unparsable_source_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def main(:\n")
    assert counts == [0, 0, 0]
    assert rep == []


def test_message_points_at_the_module(tmp_path):
    src = '''def run(rep):
    pass


def main():
    delta_counts = []
    run([])
'''
    rep, counts = _scan(tmp_path, src)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert rep[0]["line"].endswith(":6")


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_counter_render(rep, [str(tmp_path / "nope" / "x.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []
