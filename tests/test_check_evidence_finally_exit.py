"""A296 -- a finally block may not return, break, continue or raise."""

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
    ce.check_finally_exit(rep, [_repo(tmp_path, source, extra)], counts)
    return rep, counts


def test_a_releasing_finally_is_clean(tmp_path):
    mod = '''def run(handle):
    try:
        return handle.read()
    finally:
        handle.close()
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_finally_exit(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_return_in_finally_warns(tmp_path):
    mod = '''def run(handle):
    try:
        return handle.read()
    finally:
        return None
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 1]
    assert {f["check"] for f in rep} == {"A296-finally-exit"}
    assert all(f["level"] == "WARN" for f in rep)


def test_break_in_finally_warns(tmp_path):
    mod = '''def run(rows):
    for row in rows:
        try:
            handle(row)
        finally:
            break
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 1]
    assert "break" in rep[0]["msg"]


def test_continue_in_finally_warns(tmp_path):
    mod = '''def run(rows):
    for row in rows:
        try:
            handle(row)
        finally:
            continue
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 1]
    assert "continue" in rep[0]["msg"]


def test_raise_in_finally_warns(tmp_path):
    mod = '''def run(handle):
    try:
        return handle.read()
    finally:
        raise RuntimeError("cleanup failed")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 1]
    assert "raise" in rep[0]["msg"]


def test_message_names_the_line(tmp_path):
    mod = '''def run(handle):
    try:
        handle.read()
    finally:
        return None
'''
    rep, _ = _scan(tmp_path, mod)
    assert "line 5" in rep[0]["msg"]


def test_finding_points_at_the_jump(tmp_path):
    mod = '''def run(handle):
    try:
        handle.read()
    finally:
        return None
'''
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert rep[0]["line"] == ":5"


def test_two_jumps_in_one_block_report_twice(tmp_path):
    mod = '''def run(handle):
    try:
        handle.read()
    finally:
        handle.close()
        return None
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 2, 1]
    assert len(rep) == 1


def test_a_jump_in_an_except_arm_is_not_a_finally_jump(tmp_path):
    mod = '''def run(handle):
    try:
        return handle.read()
    except OSError:
        return None
    finally:
        handle.close()
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_finally_without_a_try_body_still_counts(tmp_path):
    mod = '''def run(handle):
    try:
        pass
    finally:
        pass
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_jumps_in_two_files_report_per_file(tmp_path):
    mod = '''def run(handle):
    try:
        handle.read()
    finally:
        return None
'''
    other = '''def run(handle):
    try:
        handle.read()
    finally:
        raise RuntimeError("x")
'''
    rep, counts = _scan(tmp_path, mod, {"helper.py": other})
    assert counts == [2, 2, 2]
    assert len({f["path"] for f in rep}) == 2


def test_nested_try_inside_finally_is_counted(tmp_path):
    mod = '''def run(handle):
    try:
        handle.read()
    finally:
        try:
            handle.close()
        except OSError:
            return None
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 1]
    assert len(rep) == 1


def test_unparsable_or_missing_scripts_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "try:\n")
    assert counts == [0, 0, 0]
    assert rep == []
