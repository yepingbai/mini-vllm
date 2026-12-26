"""A297 -- no script may name a path that only exists on this host."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, source, extra=None):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    scripts = root / "scripts"
    scripts.mkdir()
    if source is not None:
        (scripts / "check_evidence.py").write_text(source, encoding="utf-8")
    for name, text in (extra or {}).items():
        (scripts / name).write_text(text, encoding="utf-8")
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, source, extra=None):
    rep = []
    counts = []
    ce.check_host_path(rep, [_repo(tmp_path, source, extra)], counts)
    return rep, counts


def test_a_relative_path_is_clean(tmp_path):
    mod = '''MODEL = "models/Qwen3-0.6B"
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_host_path(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_a_home_path_warns(tmp_path):
    mod = '''MODEL = "/home/lucasbai/models/Qwen3-0.6B"
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 1]
    assert {f["check"] for f in rep} == {"A297-host-path"}
    assert all(f["level"] == "WARN" for f in rep)


def test_a_data_path_warns(tmp_path):
    mod = '''ROOT = "/data/home/lucasbai/code/mini-vllm"
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 1]


def test_a_tmp_path_warns(tmp_path):
    mod = '''TMP = "/tmp/render-output"
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 1]


def test_a_system_path_warns(tmp_path):
    mod = '''BIN = "/usr/bin/python3"
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 1]


def test_a_bare_root_is_clean(tmp_path):
    mod = '''SEP = "/"
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_url_is_clean(tmp_path):
    mod = '''URL = "//cdn.example.com/archive"
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]


def test_a_regex_is_clean(tmp_path):
    mod = '''PATTERN = "^/home/"
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]


def test_a_home_relative_tilde_is_clean(tmp_path):
    mod = '''CACHE = "~/models"
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]


def test_message_names_the_line_and_the_value(tmp_path):
    mod = '''MODEL = "/home/someone/models/x"
'''
    rep, _ = _scan(tmp_path, mod)
    assert "line 1" in rep[0]["msg"]
    assert "/home/someone" in rep[0]["msg"]


def test_finding_points_at_the_literal(tmp_path):
    mod = '''MODEL = "/opt/models/x"
'''
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert rep[0]["line"] == ":1"


def test_two_literals_in_two_files_report_per_file(tmp_path):
    mod = '''A = "/home/a/x"
'''
    other = '''B = "/var/lib/x"
'''
    rep, counts = _scan(tmp_path, mod, {"helper.py": other})
    assert counts == [2, 2, 2]
    assert len({f["path"] for f in rep}) == 2


def test_unparsable_or_missing_scripts_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, 'X = "/home/x"\n def broken(:\n')
    assert counts == [0, 0, 0]
    assert rep == []
