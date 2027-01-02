"""A57: a suite artifact's new-test list must name files in the tree."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, new_tests, make=(), name="120002"):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    (base / "benchmarks" / "ledger" / f"{name}.json").write_text(
        json.dumps({"run_id": name, "decision": "rejected"}))
    gate = base / "benchmarks" / "results" / "gates" / name
    gate.mkdir(parents=True)
    (gate / "pytest.json").write_text(
        json.dumps({"cycle": name, "new_tests": new_tests}))
    for rel in make:
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("def test_x():\n    assert True\n")
    return gate


def _scan(gate):
    rep, counts = [], []
    ce.check_pytest_new_tests(rep, [str(gate)], counts)
    return rep, counts


def test_missing_file_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ["tests/test_gone.py::test_a"]))
    assert len(rep) == 1
    assert rep[0]["check"] == "A57-new-test-file-missing"
    assert rep[0]["level"] == "WARN"
    assert "tests/test_gone.py" in rep[0]["msg"]
    assert counts == [1, 1, 0, 1]


def test_present_file_is_quiet(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ["tests/test_here.py::test_a"],
                              make=["tests/test_here.py"]))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_bare_path_without_node_id(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ["tests/test_gone.py"]))
    assert len(rep) == 1
    assert counts == [1, 1, 0, 1]


def test_entry_without_path_is_ignored(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ["::test_a", "", "   "]))
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_non_list_new_tests_is_ignored(tmp_path):
    rep, counts = _scan(_repo(tmp_path, 7))
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_no_gates_dir_is_quiet(tmp_path):
    rep, counts = [], []
    ce.check_pytest_new_tests(rep, [str(tmp_path)], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0]
