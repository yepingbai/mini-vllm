"""A302 -- an unpacking target must expect as many values as the literal carries."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, files):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    for name, text in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, files):
    rep = []
    counts = []
    ce.check_unpack_arity(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_a_matching_assignment_is_clean(tmp_path):
    mod = "a, b = (1, 2)\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_an_assignment_short_of_values_warns(tmp_path):
    mod = "a, b, c = (1, 2)\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A302-unpack-arity"
    assert rep[0]["level"] == "WARN"
    assert rep[0]["line"] == ":1"
    assert "3 field(s)" in rep[0]["msg"]


def test_an_assignment_with_an_extra_value_warns(tmp_path):
    mod = "a, b = (1, 2, 3)\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 1]


def test_a_list_literal_is_read_the_same_way(tmp_path):
    mod = "a, b = [1, 2, 3]\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 1]


def test_a_matching_for_table_is_clean(tmp_path):
    mod = 'for name, value in (("a", 1), ("b", 2)):\n    pass\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 2, 0]
    assert rep == []


def test_one_short_row_in_a_for_table_warns(tmp_path):
    mod = 'for name, value in (("a", 1), ("b", 2, 3)):\n    pass\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 1, 1]
    assert len(rep) == 1
    assert "(in)" in rep[0]["msg"]


def test_a_starred_target_is_out_of_scope(tmp_path):
    mod = "a, *rest = (1, 2, 3)\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [0, 0, 0]
    assert rep == []


def test_a_nested_table_is_out_of_scope(tmp_path):
    mod = 'table = (("a", 1), ("b", 2))\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [0, 0, 0]


def test_a_call_right_side_is_out_of_scope(tmp_path):
    mod = "a, b, c = f()\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [0, 0, 0]


def test_a_non_tuple_row_is_out_of_scope(tmp_path):
    mod = "for a, b in ((1, 2), 3):\n    pass\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_unpack_arity(rep, [_repo(tmp_path, {})], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_archived_and_non_python_files_are_out_of_scope(tmp_path):
    files = {
        "scripts/results/old.py": "a, b = (1,)\n",
        "benchmarks/a.txt": "a, b = (1,)\n",
        "tests/b.py": "a, b = (1,)\n",
    }
    rep, counts = _scan(tmp_path, files)
    assert counts == [1, 0, 1]
    assert [f["path"].split("repo/")[-1] for f in rep] == ["tests/b.py"]


def test_every_bad_site_is_reported(tmp_path):
    mod = "a, b = (1,)\nc, d, e = (1, 2)\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 0, 2]
    assert [f["line"] for f in rep] == [":1", ":2"]


def test_a_list_row_in_a_for_table_reads_the_same_way(tmp_path):
    mod = 'for name, value in (["a", 1], ["b", 2, 3]):\n    pass\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 1, 1]
    assert len(rep) == 1
