"""A288 -- a module-level name must be defined once."""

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
    ce.check_definition_shadow(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


def test_single_bindings_are_clean(tmp_path):
    mod = '''LIMIT = 1
NAME = "x"

def helper():
    return LIMIT
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [3, 3, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_definition_shadow(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_redefined_function_errors(tmp_path):
    mod = '''def check_alpha(rep):
    return 1

def check_alpha(rep):
    return 2
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert {f["check"] for f in rep} == {"A288-definition-shadow"}
    assert all(f["level"] == "ERROR" for f in rep)


def test_message_names_the_rebinding_and_both_lines(tmp_path):
    mod = '''def check_alpha(rep):
    return 1

def check_alpha(rep):
    return 2
'''
    rep, _ = _scan(tmp_path, mod)
    msg = rep[0]["msg"]
    assert "check_alpha" in msg and "1, 4" in msg


def test_error_points_into_the_module(tmp_path):
    mod = '''LIMIT = 1
LIMIT = 2
'''
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["path"].endswith("check_evidence.py")
    assert rep[0]["line"] == ":1"


def test_reassigned_constant_errors(tmp_path):
    mod = '''LIMIT = 1
LIMIT = 2
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert len(rep) == 1


def test_annotated_rebinding_errors(tmp_path):
    mod = '''LIMIT = 1
LIMIT: int = 2
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]


def test_import_then_function_errors(tmp_path):
    mod = '''import json

def json(paths):
    return None
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert "json" in rep[0]["msg"]


def test_from_import_alias_is_the_bound_name(tmp_path):
    mod = '''from os import path as p

def p():
    return None
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]


def test_star_import_is_ignored(tmp_path):
    mod = '''from os.path import *

def helper():
    return None
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [1, 1, 0]


def test_nested_definitions_are_ignored(tmp_path):
    mod = '''def outer():
    LIMIT = 1
    LIMIT = 2
    return LIMIT
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [1, 1, 0]


def test_tuple_targets_are_ignored(tmp_path):
    mod = '''A, B = 1, 2
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_three_bindings_report_once(tmp_path):
    mod = '''LIMIT = 1
LIMIT = 2
LIMIT = 3
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert len(rep) == 1


def test_unparsable_module_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def check_alpha(:\n")
    assert rep == []
    assert counts == [0, 0, 0]
