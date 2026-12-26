"""A292 -- evidence is data, so no script may turn it into code."""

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
    ce.check_dynamic_exec(rep, [_repo(tmp_path, source, extra)], counts)
    return rep, counts


def test_fixed_argv_launch_is_clean(tmp_path):
    mod = '''import subprocess


def probe():
    return subprocess.run(["git", "status"], capture_output=True)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_dynamic_exec(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_shell_true_warns(tmp_path):
    mod = '''import subprocess


def probe(name):
    return subprocess.run("git status " + name, shell=True)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert {f["check"] for f in rep} == {"A292-dynamic-exec"}
    assert all(f["level"] == "WARN" for f in rep)


def test_explicit_shell_false_is_clean(tmp_path):
    mod = '''import subprocess


def probe():
    return subprocess.run(["git", "status"], shell=False)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_shell_variable_is_reported(tmp_path):
    mod = '''import subprocess


def probe(shell):
    return subprocess.run(["git", "status"], shell=shell)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert len(rep) == 1


def test_eval_warns(tmp_path):
    mod = '''def probe(text):
    return eval(text)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert {f["check"] for f in rep} == {"A292-dynamic-exec"}


def test_exec_and_compile_and_import_warn(tmp_path):
    mod = '''def probe(text):
    exec(text)
    compile(text, "f", "exec")
    __import__(text)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [3, 0, 3]
    assert len(rep) == 3


def test_re_compile_is_not_an_evaluator(tmp_path):
    mod = '''import re

PATTERN = re.compile(r"^x$")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [0, 0, 0]
    assert rep == []


def test_unpickling_an_artifact_warns(tmp_path):
    mod = '''import pickle


def probe(path):
    with open(path, "rb") as handle:
        return pickle.load(handle)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert {f["check"] for f in rep} == {"A292-dynamic-exec"}


def test_json_load_is_clean(tmp_path):
    mod = '''import json


def probe(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [0, 0, 0]
    assert rep == []


def test_message_names_the_sink(tmp_path):
    mod = '''def probe(text):
    return eval(text)
'''
    rep, _ = _scan(tmp_path, mod)
    assert "eval()" in rep[0]["msg"]
    assert "line 2" in rep[0]["msg"]


def test_finding_points_at_the_file_and_line(tmp_path):
    mod = '''def probe(text):
    return eval(text)
'''
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert rep[0]["line"] == ":2"


def test_two_sinks_in_two_files_report_per_file(tmp_path):
    mod = '''def probe(text):
    return eval(text)
'''
    other = '''import subprocess


def probe(name):
    return subprocess.run(name, shell=True)
'''
    rep, counts = _scan(tmp_path, mod, {"helper.py": other})
    assert counts == [2, 0, 2]
    assert len(rep) == 2
    assert len({f["path"] for f in rep}) == 2


def test_unparsable_or_missing_scripts_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def broken(:\n")
    assert counts == [0, 0, 0]
    assert rep == []
