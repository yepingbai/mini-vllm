"""A307 -- a literal regex pattern must be one the engine can compile."""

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
    ce.check_regex_literal(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_a_valid_pattern_is_clean(tmp_path):
    mod = 're.findall(r"^## (\\d+)\\.", body)\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_pattern_the_engine_refuses_warns(tmp_path):
    mod = 're.search("(unclosed", body)\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A307-regex-literal"
    assert rep[0]["level"] == "WARN"
    assert rep[0]["line"] == ":1"


def test_the_report_names_the_file_it_read(tmp_path):
    mod = 're.match("[a-", body)\n'
    rep, _counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert rep[0]["path"].endswith("scripts/a.py")


def test_a_compiled_module_constant_is_read(tmp_path):
    mod = 'PATTERN = re.compile("a{2,1}")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 1]


def test_every_re_entry_point_is_read(tmp_path):
    mod = ('re.compile("a")\nre.fullmatch("b", s)\nre.match("c", s)\nre.search("d", s)\n'
           're.findall("e", s)\nre.finditer("f", s)\nre.sub("g", "h", s)\n'
           're.subn("i", "j", s)\nre.split("k", s)\n')
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [9, 9, 0]
    assert rep == []


def test_a_pattern_held_in_a_name_is_out_of_scope(tmp_path):
    mod = 're.search(pattern, body)\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [0, 0, 0]
    assert rep == []


def test_a_concatenated_pattern_is_out_of_scope(tmp_path):
    mod = 're.search("a" + suffix, body)\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [0, 0, 0]
    assert rep == []


def test_a_call_without_a_pattern_is_not_counted(tmp_path):
    mod = 're.compile()\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [0, 0, 0]
    assert rep == []


def test_an_unrelated_module_is_not_read(tmp_path):
    mod = 'parser.search("(unclosed", body)\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [0, 0, 0]
    assert rep == []


def test_two_bad_patterns_are_two_findings(tmp_path):
    mod = 're.search("(a", s)\nre.search("[b", s)\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 0, 2]
    assert len(rep) == 2


def test_a_good_pattern_after_a_bad_one_is_counted(tmp_path):
    mod = 're.search("(a", s)\nre.search("b", s)\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [2, 1, 1]
    assert len(rep) == 1


def test_files_under_results_are_skipped(tmp_path):
    mod = 're.search("(a", s)\n'
    rep, counts = _scan(tmp_path, {"benchmarks/results/a.py": mod})
    assert counts == [0, 0, 0]
    assert rep == []


def test_the_counts_are_reset_between_runs(tmp_path):
    counts = [9, 9, 9]
    rep = []
    ce.check_regex_literal(rep, [_repo(tmp_path, {"scripts/a.py": 're.search("(a", s)\n'})], counts)
    first = list(counts)
    ce.check_regex_literal(rep, [_repo(tmp_path, {"scripts/b.py": 're.search("b", s)\n'})], counts)
    assert first == [1, 0, 1]
    assert counts == [2, 1, 1]


def test_no_ledger_root_reads_nothing(tmp_path):
    rep = []
    counts = []
    ce.check_regex_literal(rep, [str(tmp_path / "nowhere" / "x.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []
