"""A53: an artifact that names a pytest.json must declare it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, changed_files=None):
    base = tmp_path / "repo" / "benchmarks"
    (base / "ledger").mkdir(parents=True)
    (base / "ledger" / "100001.json").write_text("{}")
    gate = base / "results" / "gates" / "100001"
    gate.mkdir(parents=True)
    (gate / "pytest.json").write_text(json.dumps({"passed": 10}))
    if changed_files is None:
        changed_files = ["benchmarks/results/gates/100001/pytest.json"]
    (gate / "no_gate.json").write_text(json.dumps({
        "cycle": "100001",
        "changed_files": changed_files,
        "test_suite": {"passed": 10,
                       "artifact": "benchmarks/results/gates/100001/pytest.json"},
    }))
    return gate


def _scan(gate):
    rep, counts = [], []
    ce.check_suite_artifact_declared(rep, [str(gate)], counts)
    return rep, counts


def test_a_declared_pytest_json_passes(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_declared_gate_directory_covers_the_file(tmp_path):
    rep, counts = _scan(_repo(tmp_path,
                             changed_files=["benchmarks/results/gates/100001/"]))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_an_undeclared_pytest_json_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, changed_files=["mini_vllm/x.py"]))
    assert [r["check"] for r in rep] == ["A53-suite-artifact-undeclared"]
    assert rep[0]["level"] == "WARN"
    assert "pytest.json" in rep[0]["msg"]
    assert counts == [1, 1, 0, 0]


def test_an_artifact_naming_no_suite_artifact_is_skipped(tmp_path):
    gate = _repo(tmp_path)
    (gate / "no_gate.json").write_text(json.dumps({"cycle": "100001"}))
    rep, counts = _scan(gate)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_sibling_gate_directory_is_not_a_declaration(tmp_path):
    rep, counts = _scan(_repo(
        tmp_path, changed_files=["benchmarks/results/gates/1000010/"]))
    assert [r["check"] for r in rep] == ["A53-suite-artifact-undeclared"]
    assert counts == [1, 1, 0, 0]
