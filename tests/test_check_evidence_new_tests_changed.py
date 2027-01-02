"""A127: a cycle's new_tests must be files the cycle says it changed."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

NEW = ["tests/test_a.py"]
CHANGED = ["tests/test_a.py", "scripts/x.py"]


def _repo(tmp_path, entries=None, changed=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    d = gates / "001000"
    d.mkdir(parents=True)
    (d / "pytest.json").write_text(
        json.dumps({"new_tests": NEW if entries is None else entries}),
        encoding="utf-8")
    (d / "no_gate.json").write_text(
        json.dumps({"changed_files": CHANGED if changed is None else changed}),
        encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_new_tests_changed(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_listed_test_file_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_file_the_row_did_not_change_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ["tests/test_b.py"]))
    assert len(rep) == 1
    assert "A127-new-tests-changed" in rep[0]["check"]
    assert "tests/test_b.py" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_a_node_id_suffix_is_stripped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ["tests/test_a.py::test_x"]))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_prose_note_is_stripped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ["tests/test_a.py (+3 functions)"]))
    assert rep == []
    assert counts == [1, 1, 0]


def test_an_entry_naming_no_path_makes_no_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ["", "  "]))
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_entry_outside_tests_makes_no_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ["scripts/test_x.py"]))
    assert rep == []
    assert counts == [0, 0, 0]


def test_one_warning_per_directory_naming_every_file(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ["tests/test_b.py", "tests/test_c.py"]))
    assert len(rep) == 1
    assert "test_b.py" in rep[0]["msg"] and "test_c.py" in rep[0]["msg"]
    assert counts == [2, 0, 2]


def test_a_dir_with_only_pytest_json_makes_no_claim(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001000"
     / "no_gate.json").unlink()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
