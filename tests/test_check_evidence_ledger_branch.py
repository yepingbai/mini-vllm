"""A55: a row that names the branch it worked on must name one that exists."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, branch, refs=(), packed=()):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    (base / ".git" / "refs" / "heads").mkdir(parents=True)
    gate = base / "benchmarks" / "results" / "gates" / "100001"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(json.dumps({"cycle": "100001"}))
    for ref in refs:
        path = base / ".git" / "refs" / "heads" / ref
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("0" * 40 + "\n")
    if packed:
        (base / ".git" / "packed-refs").write_text(
            "# pack-refs with: peeled fully-peeled\n"
            + "".join(f"{'0' * 40} refs/heads/{ref}\n" for ref in packed))
    (base / "benchmarks" / "ledger" / "100001.json").write_text(json.dumps({
        "run_id": "100001", "branch": branch, "decision": "rejected"}))
    return gate


def _scan(gate):
    rep, counts = [], []
    ce.check_ledger_branch_exists(rep, [str(gate)], counts)
    return rep, counts


def test_a_branch_that_exists_passes(tmp_path):
    rep, counts = _scan(_repo(tmp_path, "bench-dev-improved-100001-agent1",
                              refs=["bench-dev-improved-100001-agent1"]))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_packed_ref_also_counts(tmp_path):
    rep, counts = _scan(_repo(tmp_path, "bench-dev-improved-100001-agent1",
                              packed=["bench-dev-improved-100001-agent1"]))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_deleted_branch_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, "bench-dev-improved-100001-agent1"))
    assert [r["check"] for r in rep] == ["A55-branch-missing"]
    assert rep[0]["level"] == "WARN"
    assert "bench-dev-improved-100001-agent1" in rep[0]["msg"]
    assert rep[0]["line"] == ":1"
    assert counts == [1, 1, 0, 1]


def test_a_row_worked_on_prerelease_is_not_a_cycle_branch(tmp_path):
    rep, counts = _scan(_repo(tmp_path, "prerelease"))
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_a_tree_without_a_git_dir_is_skipped(tmp_path):
    gate = _repo(tmp_path, "bench-dev-improved-100001-agent1")
    import shutil
    shutil.rmtree(tmp_path / "repo" / ".git")
    rep, counts = _scan(gate)
    assert rep == []
    assert counts == [0, 0, 0, 0]
