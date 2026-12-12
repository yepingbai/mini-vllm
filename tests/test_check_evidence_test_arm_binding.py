"""A271 -- a test module's arm id must be one the checker emits."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, source, tests):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    scripts = root / "scripts"
    scripts.mkdir()
    if source is not None:
        (scripts / "check_evidence.py").write_text(source, encoding="utf-8")
    folder = root / "tests"
    folder.mkdir()
    for name, body in (tests or {}).items():
        (folder / name).write_text(body, encoding="utf-8")
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, source, tests):
    rep = []
    counts = []
    ce.check_test_arm_binding(rep, [_repo(tmp_path, source, tests)], counts)
    return rep, counts


MODULE = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha", "msg")
'''


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, None, {})
    assert counts == [0, 0, 0]
    assert rep == []


def test_named_arm_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, MODULE, {"test_x.py": '"""A11 -- the alpha claim."""\n'})
    assert counts == [1, 1, 0]
    assert rep == []


def test_unknown_arm_warns(tmp_path):
    rep, counts = _scan(tmp_path, MODULE, {"test_x.py": '"""A99 -- gone."""\n'})
    assert counts == [1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A271-test-arm-binding"
    assert rep[0]["level"] == "WARN"


def test_message_names_the_file_and_arm(tmp_path):
    rep, counts = _scan(tmp_path, MODULE, {"test_gone.py": '"""A99 -- gone."""\n'})
    assert "test_gone.py" in rep[0]["msg"]
    assert "A99" in rep[0]["msg"]


def test_file_without_arm_is_ignored(tmp_path):
    rep, counts = _scan(tmp_path, MODULE, {"test_x.py": '"""Just tests."""\n'})
    assert counts == [0, 0, 0]
    assert rep == []


def test_non_test_file_is_ignored(tmp_path):
    rep, counts = _scan(tmp_path, MODULE, {"helper.py": '"""A99 -- gone."""\n'})
    assert counts == [0, 0, 0]


def test_companion_suffix_resolves(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A11-alpha-extra", "msg")
'''
    rep, counts = _scan(tmp_path, mod, {"test_x.py": '"""A11 -- the alpha claim."""\n'})
    assert counts == [1, 1, 0]


def test_two_files_are_two_cells(tmp_path):
    rep, counts = _scan(tmp_path, MODULE, {
        "test_a.py": '"""A11 -- one."""\n',
        "test_b.py": '"""A12 -- two."""\n',
    })
    assert counts == [2, 1, 1]


def test_dynamic_tag_is_not_an_emission(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
    add(rep, "scripts", "WARN", "A12-alpha", "msg")
    tag = "A11-alpha"
    add(rep, "scripts", "WARN", tag, "msg")
'''
    rep, counts = _scan(tmp_path, mod, {"test_x.py": '"""A11 -- one."""\n'})
    assert counts == [1, 0, 1]


def test_module_with_no_add_calls_is_skipped(tmp_path):
    mod = '''def check_alpha(rep, paths):
    """A11: the alpha claim."""
'''
    rep, counts = _scan(tmp_path, mod, {"test_x.py": '"""A11 -- one."""\n'})
    assert counts == [0, 0, 0]


def test_unparsable_test_file_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, MODULE, {"test_x.py": '"""A11 -- one."""\n"""unterminated\n'})
    assert counts == [0, 0, 0]


def test_unparsable_module_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, "def check_alpha(:\n", {"test_x.py": '"""A11 -- one."""\n'})
    assert counts == [0, 0, 0]
    assert rep == []


def test_message_points_at_the_test_file(tmp_path):
    rep, counts = _scan(tmp_path, MODULE, {"test_gone.py": '"""A99 -- gone."""\n'})
    assert rep[0]["path"].endswith(os.path.join("tests", "test_gone.py"))
    assert rep[0]["line"].endswith(":1")


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_test_arm_binding(rep, [str(tmp_path / "nope" / "x.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []
