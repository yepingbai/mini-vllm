"""A174: the work a proposal says it landed is the work its commit carries."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

GIT = ("git", "-c", "user.email=t@example.com", "-c", "user.name=t",
       "-c", "commit.gpgsign=false")


def _git(repo, *args):
    done = subprocess.run(list(GIT) + list(args), cwd=str(repo),
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _repo(tmp_path, files=("a.py",), landed=None, raw=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    _git(repo, "init", "-q")
    for name in files:
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x = 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "construction")
    sha = _git(repo, "rev-parse", "HEAD")
    d = repo / ".orchestrator" / "proposals" / "001001"
    d.mkdir(parents=True)
    if raw is None:
        block = {"commit": sha[:7] if landed is None else landed}
        if block["commit"] is not None:
            block["files"] = [str(f) for f in files] if landed is None else ["b.py"]
        data = {"run_id": "001001", "landed": block}
    else:
        data = raw
    (d / "agent1.json").write_text(json.dumps(data), encoding="utf-8")
    return repo, sha


def _scan(repo):
    rep, counts = [], []
    ce.check_proposal_landed_work(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_truthful_landed_block_is_clean(tmp_path):
    repo, _ = _repo(tmp_path)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_commit_the_history_does_not_hold_is_reported(tmp_path):
    repo, sha = _repo(tmp_path)
    d = repo / ".orchestrator" / "proposals" / "001001" / "agent1.json"
    data = json.loads(d.read_text(encoding="utf-8"))
    data["landed"]["commit"] = "0" * 7
    d.write_text(json.dumps(data), encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "A174-proposal-landed-work" in rep[0]["check"]
    assert "does not hold" in rep[0]["msg"]
    assert rep[0]["path"].endswith("agent1.json")
    assert rep[0]["line"]
    assert counts == [1, 0, 1]


def test_a_file_the_commit_never_changed_is_reported(tmp_path):
    repo, _ = _repo(tmp_path)
    d = repo / ".orchestrator" / "proposals" / "001001" / "agent1.json"
    data = json.loads(d.read_text(encoding="utf-8"))
    data["landed"]["files"] = ["a.py", "b.py"]
    d.write_text(json.dumps(data), encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "only in the proposal: ['b.py']" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_file_only_the_commit_changed_is_reported(tmp_path):
    repo, _ = _repo(tmp_path, files=("a.py", "c.py"))
    d = repo / ".orchestrator" / "proposals" / "001001" / "agent1.json"
    data = json.loads(d.read_text(encoding="utf-8"))
    data["landed"]["files"] = ["a.py"]
    d.write_text(json.dumps(data), encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "only in the commit: ['c.py']" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_the_full_forty_character_sha_is_accepted(tmp_path):
    repo, sha = _repo(tmp_path)
    d = repo / ".orchestrator" / "proposals" / "001001" / "agent1.json"
    data = json.loads(d.read_text(encoding="utf-8"))
    data["landed"]["commit"] = sha
    d.write_text(json.dumps(data), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_proposal_without_a_landed_block_is_skipped(tmp_path):
    repo, _ = _repo(tmp_path, raw={"run_id": "001001", "title": "an idea"})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_missing_commit_field_is_skipped(tmp_path):
    repo, _ = _repo(tmp_path, raw={"run_id": "001001",
                                   "landed": {"files": ["a.py"]}})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_commit_that_is_not_commit_shaped_is_skipped(tmp_path):
    repo, _ = _repo(tmp_path, landed="the construction commit")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_landed_block_without_files_is_skipped(tmp_path):
    repo, _ = _repo(tmp_path, raw={"run_id": "001001",
                                   "landed": {"commit": "abc1234", "files": []}})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_every_proposal_of_a_cycle_is_read(tmp_path):
    repo, sha = _repo(tmp_path)
    d = repo / ".orchestrator" / "proposals" / "001001"
    (d / "w2.json").write_text(json.dumps(
        {"run_id": "001001", "landed": {"commit": "f" * 7, "files": ["a.py"]}}),
        encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert rep[0]["path"].endswith("w2.json")
    assert counts == [2, 1, 1]


def test_the_tl_directory_is_not_a_cycle_directory(tmp_path):
    repo, _ = _repo(tmp_path)
    tl = repo / ".orchestrator" / "proposals" / "tl"
    tl.mkdir(parents=True)
    (tl / "001001.json").write_text(json.dumps(
        {"run_id": "001001", "landed": {"commit": "f" * 7, "files": ["a.py"]}}),
        encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_repository_without_the_proposals_tree_is_skipped(tmp_path):
    repo, _ = _repo(tmp_path)
    import shutil
    shutil.rmtree(repo / ".orchestrator")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
