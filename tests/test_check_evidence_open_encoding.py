"""A291 -- a text-mode open must name the encoding it reads or writes."""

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
    ce.check_open_encoding(rep, [_repo(tmp_path, source, extra)], counts)
    return rep, counts


def test_text_open_with_encoding_is_clean(tmp_path):
    mod = '''def read(path):
    return open(path, encoding="utf-8").read()
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_open_encoding(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_text_open_without_encoding_warns(tmp_path):
    mod = '''def read(path):
    return open(path).read()
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert {f["check"] for f in rep} == {"A291-open-encoding"}
    assert all(f["level"] == "WARN" for f in rep)


def test_binary_open_without_encoding_is_clean(tmp_path):
    mod = '''def read(path):
    return open(path, "rb").read()
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_binary_mode_keyword_is_clean(tmp_path):
    mod = '''def read(path):
    return open(path, mode="rb").read()
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_text_mode_keyword_without_encoding_warns(tmp_path):
    mod = '''def write(path, payload):
    with open(path, mode="w") as handle:
        handle.write(payload)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert {f["check"] for f in rep} == {"A291-open-encoding"}


def test_write_mode_without_encoding_warns(tmp_path):
    mod = '''def write(path, payload):
    with open(path, "w") as handle:
        handle.write(payload)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert len(rep) == 1


def test_non_constant_mode_counts_as_text(tmp_path):
    mod = '''def read(path, mode):
    return open(path, mode).read()
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert len(rep) == 1


def test_message_names_the_line(tmp_path):
    mod = '''def read(path):
    return open(path).read()
'''
    rep, _ = _scan(tmp_path, mod)
    assert "line 2" in rep[0]["msg"]


def test_finding_points_at_the_file_and_line(tmp_path):
    mod = '''def read(path):
    return open(path).read()
'''
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert rep[0]["line"] == ":2"


def test_two_offenders_report_twice(tmp_path):
    mod = '''def read(path):
    return open(path).read()


def write(path, payload):
    with open(path, "w") as handle:
        handle.write(payload)
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 0, 2]
    assert len(rep) == 2


def test_offenders_in_two_files_report_per_file(tmp_path):
    mod = '''def read(path):
    return open(path).read()
'''
    other = '''def load(path):
    with open(path) as handle:
        return handle.read()
'''
    rep, counts = _scan(tmp_path, mod, {"helper.py": other})
    assert counts == [2, 0, 2]
    assert len(rep) == 2
    assert len({f["path"] for f in rep}) == 2


def test_non_python_files_are_ignored(tmp_path):
    mod = '''def read(path):
    return open(path, encoding="utf-8").read()
'''
    rep, counts = _scan(tmp_path, mod, {"notes.txt": 'open(path).read()'})
    assert counts == [1, 1, 0]
    assert rep == []


def test_unparsable_or_missing_scripts_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def broken(:\n")
    assert counts == [0, 0, 0]
    assert rep == []
