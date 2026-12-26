"""A303 -- an except clause an earlier clause already covers can never run."""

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
    ce.check_except_order(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_narrow_to_broad_is_clean(tmp_path):
    mod = "try:\n    pass\nexcept ValueError:\n    pass\nexcept Exception:\n    pass\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 2, 0]
    assert rep == []


def test_a_repeated_type_can_never_run(tmp_path):
    mod = "try:\n    pass\nexcept ValueError:\n    pass\nexcept ValueError:\n    pass\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 1, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A303-except-order"
    assert rep[0]["level"] == "WARN"
    assert rep[0]["line"] == ":5"


def test_a_clause_below_exception_can_never_run(tmp_path):
    mod = "try:\n    pass\nexcept Exception:\n    pass\nexcept ValueError:\n    pass\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 1, 1]
    assert len(rep) == 1


def test_a_clause_below_base_exception_can_never_run(tmp_path):
    mod = "try:\n    pass\nexcept BaseException:\n    pass\nexcept KeyboardInterrupt:\n    pass\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 1, 1]


def test_a_clause_below_a_bare_except_can_never_run(tmp_path):
    mod = "try:\n    pass\nexcept:\n    pass\nexcept ValueError:\n    pass\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 1, 1]


def test_a_bare_except_last_is_clean(tmp_path):
    mod = "try:\n    pass\nexcept ValueError:\n    pass\nexcept:\n    pass\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 2, 0]


def test_a_tuple_clause_catches_each_name(tmp_path):
    mod = "try:\n    pass\nexcept (ValueError, TypeError):\n    pass\nexcept TypeError:\n    pass\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 1, 1]
    assert "TypeError" in rep[0]["msg"]


def test_two_handlers_of_different_types_are_clean(tmp_path):
    mod = "try:\n    pass\nexcept ValueError:\n    pass\nexcept TypeError:\n    pass\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 2, 0]


def test_a_broad_tuple_clause_shadows_what_follows(tmp_path):
    mod = "try:\n    pass\nexcept (ValueError, Exception):\n    pass\nexcept TypeError:\n    pass\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 1, 1]


def test_each_try_is_read_on_its_own(tmp_path):
    mod = ("try:\n    pass\nexcept ValueError:\n    pass\n"
           "try:\n    pass\nexcept ValueError:\n    pass\n")
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 2, 0]
    assert rep == []


def test_an_opaque_type_is_not_guessed_at(tmp_path):
    mod = "try:\n    pass\nexcept errors.make():\n    pass\nexcept ValueError:\n    pass\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 2, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_except_order(rep, [_repo(tmp_path, {})], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_archived_and_non_python_files_are_out_of_scope(tmp_path):
    files = {
        "scripts/results/old.py": "try:\n    pass\nexcept Exception:\n    pass\nexcept ValueError:\n    pass\n",
        "benchmarks/a.txt": "try:\n    pass\nexcept Exception:\n    pass\nexcept ValueError:\n    pass\n",
        "tests/b.py": "try:\n    pass\nexcept Exception:\n    pass\nexcept ValueError:\n    pass\n",
    }
    rep, counts = _scan(tmp_path, files)
    assert counts == [2, 1, 1]
    assert [f["path"].split("repo/")[-1] for f in rep] == ["tests/b.py"]


def test_every_shadowed_clause_is_reported(tmp_path):
    mod = ("try:\n    pass\nexcept Exception:\n    pass\nexcept ValueError:\n    pass\n"
           "except TypeError:\n    pass\n")
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [3, 1, 2]
    assert [f["line"] for f in rep] == [":5", ":7"]
