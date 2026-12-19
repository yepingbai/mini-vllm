"""A294 -- an import must name something the module actually uses."""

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
    ce.check_dead_import(rep, [_repo(tmp_path, source, extra)], counts)
    return rep, counts


def test_used_import_is_clean(tmp_path):
    mod = '''import os


def where():
    return os.getcwd()
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_dead_import(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_unused_import_warns(tmp_path):
    mod = '''import os


def where():
    return "here"
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 1]
    assert {f["check"] for f in rep} == {"A294-dead-import"}
    assert all(f["level"] == "WARN" for f in rep)


def test_from_import_binds_the_imported_name(tmp_path):
    mod = '''from os.path import join


def where(a):
    return join(a, "b")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_from_import_of_dotted_module_binds_the_first_segment(tmp_path):
    mod = '''import os.path


def where():
    return os.path.sep
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_alias_binding_is_what_counts(tmp_path):
    mod = '''import os as operating_system


def where():
    return "here"
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 1]
    assert "operating_system" in rep[0]["msg"]


def test_alias_that_is_used_is_clean(tmp_path):
    mod = '''import os as operating_system


def where():
    return operating_system.getcwd()
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_future_import_is_a_directive_not_a_binding(tmp_path):
    mod = '''from __future__ import annotations


def where() -> int:
    return 1
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_star_import_is_not_judged(tmp_path):
    mod = '''from os import *


def where():
    return "here"
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_message_names_the_line(tmp_path):
    mod = '''import sys


def where():
    return 1
'''
    rep, _ = _scan(tmp_path, mod)
    assert "line 1" in rep[0]["msg"]
    assert "'sys'" in rep[0]["msg"]


def test_finding_points_at_the_import(tmp_path):
    mod = '''import sys


def where():
    return 1
'''
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert rep[0]["line"] == ":1"


def test_two_dead_imports_in_two_files_report_per_file(tmp_path):
    mod = '''import sys


def where():
    return 1
'''
    other = '''import json


def load():
    return 1
'''
    rep, counts = _scan(tmp_path, mod, {"helper.py": other})
    assert counts == [2, 2, 2]
    assert len({f["path"] for f in rep}) == 2


def test_a_name_used_only_in_an_attribute_is_still_used(tmp_path):
    mod = '''import json


def dump(obj):
    return json.dumps(obj)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_unparsable_or_missing_scripts_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def broken(:\n")
    assert counts == [0, 0, 0]
    assert rep == []
