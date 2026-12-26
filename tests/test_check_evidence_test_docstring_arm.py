"""A197 -- a test file's docstring must name an arm the checker still emits."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

SOURCE = 'add(rep, cyc, "WARN", "A194-trace-fraction", "msg")\nadd(rep, cyc, "WARN", "A12-colon", "msg")\n'


def _scan(tmp_path, source=SOURCE, files=None):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    scripts = tmp_path / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    if source is not None:
        (scripts / "check_evidence.py").write_text(source, encoding="utf-8")
    tests = tmp_path / "tests"
    if files is not None:
        tests.mkdir(parents=True, exist_ok=True)
        for name, first in files.items():
            (tests / name).write_text(first + "\n\nimport check_evidence as ce\n", encoding="utf-8")
    rep = []
    counts = []
    ce.check_test_docstring_arm(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_declared_arm_present_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, files={"test_check_evidence_trace_fraction.py":
                                         '"""A194: a trace must be a fraction."""'})
    assert rep == []
    assert counts == [1, 1, 0]


def test_unresolved_arm_fires(tmp_path):
    rep, counts = _scan(tmp_path, files={"test_check_evidence_ghost.py":
                                         '"""A999: an arm that does not exist."""'})
    assert counts == [1, 0, 1]
    assert rep[0]["check"] == "A197-test-docstring-arm"
    assert rep[0]["level"] == "WARN"
    assert "A999" in rep[0]["msg"]
    assert rep[0]["path"].endswith("test_check_evidence_ghost.py")
    assert rep[0]["line"] == 1


def test_space_separator_is_a_declaration(tmp_path):
    rep, counts = _scan(tmp_path, files={"test_check_evidence_a12.py":
                                         '"""A12 a colon form."""'})
    assert rep == []
    assert counts == [1, 1, 0]


def test_undocumented_file_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, files={"test_check_evidence_scan_scope.py":
                                         '"""A scan that examined nothing must not report PASS."""'})
    assert rep == []
    assert counts == [0, 0, 0]


def test_each_file_is_counted_once(tmp_path):
    rep, counts = _scan(tmp_path, files={
        "test_check_evidence_a.py": '"""A194: one."""',
        "test_check_evidence_b.py": '"""A12: two."""',
        "test_check_evidence_c.py": '"""A77: three."""'})
    assert counts == [3, 2, 1]


def test_single_quoted_labels_are_known(tmp_path):
    source = "add(rep, cyc, 'WARN', 'A61-perf-claim-unbacked', 'msg')\n"
    rep, counts = _scan(tmp_path, source=source,
                        files={"test_check_evidence_perf.py": '"""A61: backed."""'})
    assert rep == []
    assert counts == [1, 1, 0]


def test_bare_mention_is_not_a_label(tmp_path):
    source = 'add(rep, cyc, "WARN", "A60-accuracy-claim-unbacked", "msg")\n# A194 mentioned\n'
    rep, counts = _scan(tmp_path, source=source,
                        files={"test_check_evidence_a194.py": '"""A194: no label."""'})
    assert counts == [1, 0, 1]


def test_three_digit_id_is_parsed(tmp_path):
    rep, counts = _scan(tmp_path, source='add(rep, c, "WARN", "A123-some-arm", "m")\n',
                        files={"test_check_evidence_some.py": '"""A123: three digits."""'})
    assert rep == []
    assert counts == [1, 1, 0]


def test_missing_checker_is_quiet(tmp_path):
    rep, counts = _scan(tmp_path, source=None,
                        files={"test_check_evidence_a.py": '"""A194: one."""'})
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_tests_directory_is_quiet(tmp_path):
    rep, counts = _scan(tmp_path, files=None)
    assert rep == []
    assert counts == [0, 0, 0]


def test_non_checker_test_files_are_ignored(tmp_path):
    rep, counts = _scan(tmp_path, files={"test_api_health.py": '"""A194: not this suite."""'})
    assert rep == []
    assert counts == [0, 0, 0]


def test_checker_without_labels_is_quiet(tmp_path):
    rep, counts = _scan(tmp_path, source="print('no labels here')\n",
                        files={"test_check_evidence_a.py": '"""A194: one."""'})
    assert rep == []
    assert counts == [0, 0, 0]
