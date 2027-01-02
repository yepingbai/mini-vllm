"""A304 -- a join argument that is absolute must not discard its prefix."""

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
    ce.check_path_join(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_relative_parts_are_clean(tmp_path):
    mod = 'P = os.path.join(root, "sub", "x.json")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_an_absolute_first_part_is_allowed(tmp_path):
    mod = 'P = os.path.join("/tmp", "x.json")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_an_absolute_later_part_warns(tmp_path):
    mod = 'P = os.path.join(root, "/etc/x.json")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A304-path-join"
    assert rep[0]["level"] == "WARN"
    assert rep[0]["line"] == ":1"
    assert "/etc/x.json" in rep[0]["msg"]


def test_the_second_of_three_parts_is_enough(tmp_path):
    mod = 'P = os.path.join(root, "/abs", "leaf")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 1]


def test_a_name_later_part_is_out_of_scope(tmp_path):
    mod = 'P = os.path.join(root, name)\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]


def test_an_fstring_later_part_is_out_of_scope(tmp_path):
    mod = 'P = os.path.join(root, f"{name}.json")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]


def test_a_path_module_alias_is_read_too(tmp_path):
    mod = 'import os.path as path\nP = path.join(root, "/abs")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 1]


def test_a_bare_name_call_is_not_a_join(tmp_path):
    mod = 'P = join(root, "/abs")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [0, 0, 0]


def test_a_join_without_arguments_is_skipped(tmp_path):
    mod = "P = os.path.join()\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [0, 0, 0]


def test_an_absolute_final_part_warns(tmp_path):
    mod = 'P = os.path.join(a, b, "/leaf")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 1]
    assert "/leaf" in rep[0]["msg"]


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_path_join(rep, [_repo(tmp_path, {})], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_archived_and_non_python_files_are_out_of_scope(tmp_path):
    files = {
        "scripts/results/old.py": 'P = os.path.join(root, "/abs")\n',
        "benchmarks/a.txt": 'P = os.path.join(root, "/abs")\n',
        "tests/b.py": 'P = os.path.join(root, "/abs")\n',
    }
    rep, counts = _scan(tmp_path, files)
    assert counts == [1, 0, 1]
    assert [f["path"].split("repo/")[-1] for f in rep] == ["tests/b.py"]


def test_every_absolute_join_is_reported(tmp_path):
    mod = 'A = os.path.join(root, "/one")\nB = os.path.join(root, "/two")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 0, 2]
    assert [f["line"] for f in rep] == [":1", ":2"]


def test_a_join_nested_in_a_call_is_read(tmp_path):
    mod = 'P = build(os.path.join(root, "/abs"))\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 1]
