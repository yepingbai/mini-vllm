"""A58: a new_tests node id must name a test its file still defines."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, new_tests, body="def test_kept():\n    assert True\n",
          name="121001"):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    (base / "benchmarks" / "ledger" / f"{name}.json").write_text(
        json.dumps({"run_id": name, "decision": "rejected"}))
    gate = base / "benchmarks" / "results" / "gates" / name
    gate.mkdir(parents=True)
    (gate / "pytest.json").write_text(
        json.dumps({"cycle": name, "new_tests": new_tests}))
    t = base / "tests" / "test_x.py"
    t.parent.mkdir(parents=True, exist_ok=True)
    t.write_text(body)
    return gate


def _scan(gate):
    rep, counts = [], []
    ce.check_new_test_names(rep, [str(gate)], counts)
    return rep, counts


def test_absent_name_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ["tests/test_x.py::test_gone"]))
    assert len(rep) == 1
    assert rep[0]["check"] == "A58-new-test-name-absent"
    assert rep[0]["level"] == "WARN"
    assert "test_gone" in rep[0]["msg"]
    assert counts == [1, 1, 0, 1]


def test_defined_name_is_quiet(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ["tests/test_x.py::test_kept"]))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_parametrize_suffix_is_stripped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ["tests/test_x.py::test_kept[a-b]"]))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_missing_file_is_left_to_a57(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ["tests/test_absent.py::test_a"]))
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_entries_without_a_node_are_ignored(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ["tests/test_x.py", "", "::test_a"]))
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_no_gates_dir_is_quiet(tmp_path):
    rep, counts = [], []
    ce.check_new_test_names(rep, [str(tmp_path)], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0]
