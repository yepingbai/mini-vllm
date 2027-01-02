"""A305 -- a literal codec name must be one Python can look up."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, files):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, files):
    rep = []
    counts = []
    ce.check_encoding_name(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_a_known_codec_is_clean(tmp_path):
    mod = 'open(p, encoding="utf-8")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_an_unknown_codec_warns(tmp_path):
    mod = 'open(p, encoding="utf8x")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A305-encoding-name"
    assert rep[0]["level"] == "WARN"
    assert rep[0]["line"] == ":1"
    assert "'utf8x'" in rep[0]["msg"]


def test_the_report_names_the_file_it_read(tmp_path):
    mod = 'open(p, encoding="nope-8")\n'
    rep, _counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert rep[0]["path"].endswith("scripts/a.py")


def test_a_name_is_out_of_scope(tmp_path):
    mod = 'open(p, encoding=codec)\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 0]
    assert rep == []


def test_an_fstring_is_out_of_scope(tmp_path):
    mod = 'open(p, encoding=f"{base}-8")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 0]
    assert rep == []


def test_a_positional_codec_argument_is_out_of_scope(tmp_path):
    mod = 'text.encode("utf-8")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 0]
    assert rep == []


def test_another_keyword_named_like_it_is_not_a_codec(tmp_path):
    mod = 'read(p, errors="strict")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 0]
    assert rep == []


def test_every_literal_in_one_file_is_read(tmp_path):
    mod = 'open(a, encoding="utf-8")\nopen(b, encoding="latin-1")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 2, 0]
    assert rep == []


def test_a_second_bad_literal_is_a_second_finding(tmp_path):
    mod = 'open(a, encoding="utf-8")\nopen(b, encoding="no such codec")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 2, 1]
    assert len(rep) == 1
    assert rep[0]["line"] == ":2"


def test_the_codec_need_not_be_on_open(tmp_path):
    mod = 'Path(p).read_text(encoding="nope")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 1]


def test_files_under_results_are_skipped(tmp_path):
    mod = 'open(p, encoding="nope")\n'
    rep, counts = _scan(tmp_path, {"benchmarks/results/a.py": mod})
    assert counts == [0, 0, 0]
    assert rep == []


def test_the_counts_are_reset_between_runs(tmp_path):
    mod = 'open(p, encoding="nope")\n'
    counts = [9, 9, 9]
    rep = []
    ce.check_encoding_name(rep, [_repo(tmp_path, {"scripts/a.py": mod})], counts)
    first = list(counts)
    ce.check_encoding_name(rep, [_repo(tmp_path, {"scripts/b.py": 'open(p, encoding="utf-8")\n'})], counts)
    assert first == [1, 1, 1]
    assert counts == [2, 2, 1]


def test_an_alias_spelled_in_another_case_is_clean(tmp_path):
    mod = 'open(p, encoding="UTF8")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_no_ledger_root_reads_nothing(tmp_path):
    rep = []
    counts = []
    ce.check_encoding_name(rep, [str(tmp_path / "nowhere" / "x.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []
