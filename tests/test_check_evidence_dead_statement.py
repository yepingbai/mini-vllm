"""A289 -- no statement may sit after an unconditional jump in its block."""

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
    ce.check_dead_statement(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


def test_blocks_ending_at_a_jump_are_clean(tmp_path):
    mod = '''def check_alpha(rep, paths):
    if not rep:
        return
    return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [3, 3, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_dead_statement(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_statement_after_return_errors(tmp_path):
    mod = '''def check_alpha(rep, paths):
    return
    rep.append("never")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 1, 1]
    assert {f["check"] for f in rep} == {"A289-dead-statement"}
    assert all(f["level"] == "ERROR" for f in rep)


def test_message_names_both_lines(tmp_path):
    mod = '''def check_alpha(rep, paths):
    return
    rep.append("never")
'''
    rep, _ = _scan(tmp_path, mod)
    msg = rep[0]["msg"]
    assert "2" in msg and "3" in msg and "return" in msg


def test_error_points_at_the_dead_line(tmp_path):
    mod = '''def check_alpha(rep, paths):
    return
    rep.append("never")
'''
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["path"].endswith("check_evidence.py")
    assert rep[0]["line"] == ":3"


def test_statement_after_continue_errors(tmp_path):
    mod = '''def check_alpha(rows):
    for row in rows:
        continue
        row = None
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [3, 2, 1]
    assert "continue" in rep[0]["msg"]


def test_statement_after_break_errors(tmp_path):
    mod = '''def check_alpha(rows):
    for row in rows:
        break
        row = None
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [3, 2, 1]


def test_statement_after_raise_errors(tmp_path):
    mod = '''def check_alpha(rep):
    raise ValueError("x")
    rep.append("never")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 1, 1]
    assert "raise" in rep[0]["msg"]


def test_branch_else_blocks_are_scanned(tmp_path):
    mod = '''def check_alpha(flag):
    if flag:
        return 1
    else:
        return 2
        pass
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [4, 3, 1]
    assert len(rep) == 1


def test_loop_body_is_scanned(tmp_path):
    mod = '''for item in (1, 2):
    continue
    item = None
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 1, 1]


def test_try_handlers_are_scanned(tmp_path):
    mod = '''def check_alpha():
    try:
        return 1
    except ValueError:
        raise
        pass
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [4, 3, 1]


def test_clean_module_counts_every_block(tmp_path):
    mod = '''LIMIT = 1

def helper():
    return LIMIT
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [2, 2, 0]


def test_unparsable_module_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def check_alpha(:\n")
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_dead_statement(rep, [str(tmp_path / "nope.json")], counts)
    assert rep == []
    assert counts == [0, 0, 0]
