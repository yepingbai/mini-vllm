"""A301 -- a %-format string must receive exactly the values its specifiers name."""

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
    ce.check_format_percent(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_matching_arity_is_clean(tmp_path):
    mod = 'MSG = "%s and %d" % ("a", 2)\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_one_value_short_warns(tmp_path):
    mod = 'MSG = "%s and %d" % ("a",)\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A301-format-percent"
    assert rep[0]["level"] == "WARN"
    assert rep[0]["line"] == ":1"


def test_one_value_extra_warns(tmp_path):
    mod = 'MSG = "%s" % ("a", 2)\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 1]


def test_named_specifiers_against_a_dict(tmp_path):
    mod = 'MSG = "%(a)s %(b)d" % {"a": 1, "b": 2}\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_missing_dict_key_warns(tmp_path):
    mod = 'MSG = "%(a)s %(b)d" % {"a": 1}\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 1]
    assert "'b'" in rep[0]["msg"]


def test_a_mixed_format_cannot_be_satisfied(tmp_path):
    mod = 'MSG = "%s %(a)s" % {"a": 1}\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 1]
    assert "mix" in rep[0]["msg"]


def test_an_escaped_percent_is_not_a_specifier(tmp_path):
    mod = 'MSG = "100%% of %s" % ("it",)\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_plain_percent_only_literal_is_skipped(tmp_path):
    mod = 'MSG = "100%% done"\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [0, 0, 0]
    assert rep == []


def test_a_non_literal_right_side_is_out_of_scope(tmp_path):
    mod = 'MSG = "%s and %s" % pair\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [0, 0, 0]
    assert rep == []


def test_a_spread_tuple_is_out_of_scope(tmp_path):
    mod = 'MSG = "%s and %s" % (*pair,)\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [0, 0, 0]


def test_a_dict_built_elsewhere_is_out_of_scope(tmp_path):
    mod = 'payload = {"a": 1}\nMSG = "%(a)s" % payload\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [0, 0, 0]


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_format_percent(rep, [_repo(tmp_path, {})], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_archived_and_non_python_files_are_out_of_scope(tmp_path):
    files = {
        "scripts/results/old.py": 'MSG = "%s" % ()\n',
        "benchmarks/a.txt": 'MSG = "%s" % ()\n',
        "tests/b.py": 'MSG = "%s" % ()\n',
    }
    rep, counts = _scan(tmp_path, files)
    assert counts == [1, 0, 1]
    assert [f["path"].split("repo/")[-1] for f in rep] == ["tests/b.py"]


def test_every_bad_site_is_reported(tmp_path):
    mod = 'A = "%s" % ()\nB = "%(k)s" % {}\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 0, 2]
    assert [f["line"] for f in rep] == [":1", ":2"]
