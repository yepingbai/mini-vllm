"""A290 -- a handler must name the exceptions it is willing to lose."""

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
    ce.check_bare_except(rep, [_repo(tmp_path, source)], counts)
    return rep, counts


def test_named_handlers_are_clean(tmp_path):
    mod = '''def check_alpha(paths):
    try:
        open(paths[0])
    except (OSError, ValueError):
        return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_bare_except(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_bare_except_errors(tmp_path):
    mod = '''def check_alpha(paths):
    try:
        open(paths[0])
    except:
        return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]
    assert {f["check"] for f in rep} == {"A290-bare-except"}
    assert all(f["level"] == "ERROR" for f in rep)


def test_message_names_the_line(tmp_path):
    mod = '''def check_alpha(paths):
    try:
        open(paths[0])
    except:
        return
'''
    rep, _ = _scan(tmp_path, mod)
    assert "4" in rep[0]["msg"]


def test_error_points_at_the_handler(tmp_path):
    mod = '''def check_alpha(paths):
    try:
        open(paths[0])
    except:
        return
'''
    rep, _ = _scan(tmp_path, mod)
    assert rep[0]["path"].endswith("check_evidence.py")
    assert rep[0]["line"] == ":4"


def test_base_exception_errors(tmp_path):
    mod = '''def check_alpha(paths):
    try:
        open(paths[0])
    except BaseException:
        return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]


def test_tuple_with_base_exception_errors(tmp_path):
    mod = '''def check_alpha(paths):
    try:
        open(paths[0])
    except (OSError, BaseException):
        return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 0, 1]


def test_single_name_handler_is_clean(tmp_path):
    mod = '''def check_alpha(paths):
    try:
        open(paths[0])
    except OSError:
        pass
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_multiple_handlers_count_separately(tmp_path):
    mod = '''def check_alpha(paths):
    try:
        open(paths[0])
    except ValueError:
        return
    except OSError:
        raise
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 2, 0]
    assert rep == []


def test_attribute_handler_is_clean(tmp_path):
    mod = '''def check_alpha(paths):
    try:
        open(paths[0])
    except json.JSONDecodeError:
        return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [1, 1, 0]


def test_nested_handler_is_scanned(tmp_path):
    mod = '''def check_alpha(paths):
    try:
        try:
            open(paths[0])
        except:
            return
    except OSError:
        return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 1, 1]


def test_two_bare_handlers_report_twice(tmp_path):
    mod = '''def check_alpha(paths):
    try:
        open(paths[0])
    except:
        return

def check_beta(paths):
    try:
        open(paths[0])
    except:
        return
'''
    rep, counts = _scan(tmp_path, mod)
    assert counts == [2, 0, 2]
    assert len(rep) == 2


def test_module_without_handlers_is_silent(tmp_path):
    mod = '''LIMIT = 1
'''
    rep, counts = _scan(tmp_path, mod)
    assert rep == []
    assert counts == [0, 0, 0]


def test_unparsable_module_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def check_alpha(:\n")
    assert rep == []
    assert counts == [0, 0, 0]
