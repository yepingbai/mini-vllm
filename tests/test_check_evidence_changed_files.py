"""A50: a record's changed_files must name paths that are really there."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, changed_files=("mini_vllm/x.py",), create=("mini_vllm/x.py",)):
    base = tmp_path / "repo" / "benchmarks"
    (base / "ledger").mkdir(parents=True)
    (base / "ledger" / "100001.json").write_text("{}")
    for rel in create:
        path = tmp_path / "repo" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")
    gate = base / "results" / "gates" / "100001"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(json.dumps({
        "cycle": "100001",
        "changed_files": list(changed_files),
    }))
    return base / "results" / "gates" / "100001"


def _scan(gate):
    rep, counts = [], []
    ce.check_artifact_changed_files(rep, [str(gate)], counts)
    return rep, counts


def test_a_listed_path_that_exists_passes(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_listed_path_that_was_never_created_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, changed_files=("mini_vllm/x.py",
                                                       "mini_vllm/gone.py")))
    assert [r["check"] for r in rep] == ["A50-changed-file-missing"]
    assert rep[0]["level"] == "WARN"
    assert "gone.py" in rep[0]["msg"]
    assert counts == [1, 2, 1, 0]


def test_a_directory_entry_is_resolved_as_a_path(tmp_path):
    rep, counts = _scan(_repo(tmp_path, changed_files=("pkg/",), create=("pkg/a.py",)))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_glob_entry_is_not_resolved(tmp_path):
    rep, counts = _scan(_repo(tmp_path, changed_files=("*.py",)))
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_an_artifact_without_changed_files_is_skipped(tmp_path):
    gate = _repo(tmp_path, changed_files=())
    report = gate / "no_gate.json"
    report.write_text(json.dumps({"cycle": "100001"}))
    rep, counts = _scan(gate)
    assert rep == []
    assert counts == [0, 0, 0, 0]
