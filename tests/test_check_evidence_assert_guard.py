"""A295 -- a script may not guard itself with assert."""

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
    ce.check_assert_guard(rep, [_repo(tmp_path, source, extra)], counts)
    return rep, counts


def test_a_raise_guard_is_clean(tmp_path):
    mod = '''def read(pipe):
    if pipe is None:
        raise RuntimeError("no pipe")
    return pipe.read()
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_assert_guard(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_an_assert_warns(tmp_path):
    mod = '''def read(pipe):
    assert pipe
    return pipe.read()
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 1]
    assert {f["check"] for f in rep} == {"A295-assert-guard"}
    assert all(f["level"] == "WARN" for f in rep)


def test_an_assert_with_a_message_still_warns(tmp_path):
    mod = '''def read(pipe):
    assert pipe, "no pipe"
    return pipe.read()
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 1]
    assert len(rep) == 1


def test_two_asserts_report_twice(tmp_path):
    mod = '''def read(pipe, sink):
    assert pipe
    assert sink
    return 1
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 2, 2]
    assert len(rep) == 2


def test_message_names_the_line(tmp_path):
    mod = '''def read(pipe):
    assert pipe
'''
    rep, _ = _scan(tmp_path, mod)
    assert "line 2" in rep[0]["msg"]
    assert "-O" in rep[0]["msg"]


def test_finding_points_at_the_assert(tmp_path):
    mod = '''def read(pipe):
    assert pipe
'''
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert rep[0]["line"] == ":2"


def test_asserts_in_two_files_report_per_file(tmp_path):
    mod = '''def read(pipe):
    assert pipe
'''
    other = '''def write(sink):
    assert sink
'''
    rep, counts = _scan(tmp_path, mod, {"helper.py": other})
    assert counts == [2, 2, 2]
    assert len({f["path"] for f in rep}) == 2


def test_an_assert_inside_a_method_is_scanned(tmp_path):
    mod = '''class Reader:
    def read(self, pipe):
        assert pipe
        return 1
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 1]


def test_an_assert_inside_a_comprehension_is_scanned(tmp_path):
    mod = '''def read(rows):
    return [row for row in rows if (assert_ok(row) if False else True)]
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 0]


def test_a_raise_inside_a_try_is_clean(tmp_path):
    mod = '''def read(pipe):
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        return None
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 0]


def test_a_module_without_guards_is_silent(tmp_path):
    mod = '''VALUE = 1


def read():
    return VALUE
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 0]
    assert rep == []


def test_explicit_test_assertion_helpers_are_clean(tmp_path):
    mod = '''def check(value):
    if not value:
        raise SystemExit("bad value")
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 0]


def test_unparsable_or_missing_scripts_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "assert 1\n def broken(:\n")
    assert counts == [0, 0, 0]
    assert rep == []
