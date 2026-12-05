"""A99: evidence inside gates/<cycle>/ must name that cycle, not another."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, dirs):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    for name, files in dirs.items():
        directory = gates / name
        directory.mkdir()
        for fname, body in files.items():
            text = body if isinstance(body, str) else json.dumps(body)
            (directory / fname).write_text(text, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_gate_dir_identity(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_artifacts_that_name_their_own_dir_are_clean(tmp_path):
    repo = _repo(tmp_path, {"185002": {"no_gate.json": {"cycle": "185002", "decision": "rejected"},
                                     "pytest.json": {"passed": 2012}}})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_copied_gate_dir_is_flagged(tmp_path):
    repo = _repo(tmp_path, {"185002": {"no_gate.json": {"cycle": "185002"}},
                            "186001": {"no_gate.json": {"cycle": "185002"}}})
    rep, counts = _scan(repo)
    assert len(rep) == 1 and counts[2] == 1
    assert "states cycle '185002'" in rep[0]["msg"]
    assert rep[0]["cycle"] == "186001"


def test_a_runner_run_id_is_not_a_claim_about_the_dir(tmp_path):
    repo = _repo(tmp_path, {"004224": {"comparison.json": {"run_id": "20261203-005207",
                                                          "cycle": "004224"}}})
    rep, counts = _scan(repo)
    assert rep == [] and counts[1] == 1


def test_an_artifact_with_no_cycle_is_not_a_claim(tmp_path):
    repo = _repo(tmp_path, {"185002": {"pytest.json": {"passed": 1}}})
    rep, counts = _scan(repo)
    assert rep == [] and counts[1] == 0


def test_an_unreadable_or_non_object_artifact_is_skipped(tmp_path):
    repo = _repo(tmp_path, {"185002": {"broken.json": "{not json", "list.json": ["x"]}})
    assert _scan(repo) == ([], [1, 0, 0])


def test_a_numeric_cycle_is_compared_as_text(tmp_path):
    """``2`` is not the name ``000002``: the archive's ids are text."""
    repo = _repo(tmp_path, {"000002": {"no_gate.json": {"cycle": 2}}})
    rep, _ = _scan(repo)
    assert len(rep) == 1 and "states cycle 2" in rep[0]["msg"]


def test_a_tree_without_a_gates_root_is_silent(tmp_path):
    repo = _repo(tmp_path, {"185002": {"no_gate.json": {"cycle": "185002"}}})
    (repo / "benchmarks" / "results" / "gates").rename(repo / "benchmarks" / "results" / "gone")
    assert _scan(repo) == ([], [0, 0, 0])
