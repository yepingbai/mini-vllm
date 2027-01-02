"""A175: the commit a gate record says it started from must exist."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

GIT = ("git", "-c", "user.email=t@example.com", "-c", "user.name=t",
       "-c", "commit.gpgsign=false")
ZERO = "0" * 40


def _git(repo, *args):
    done = subprocess.run(list(GIT) + list(args), cwd=str(repo),
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _repo(tmp_path, record="no_gate.json", base_sha=None, second=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    repo.joinpath("a.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    sha = _git(repo, "rev-parse", "HEAD")
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    data = {"cycle": "001001", "base_sha": sha[:7] if base_sha is None else base_sha}
    (g / record).write_text(json.dumps(data), encoding="utf-8")
    if second is not None:
        (g / "gate.json").write_text(json.dumps(
            {"cycle": "001001", "base_sha": second}), encoding="utf-8")
    return repo, sha


def _scan(repo):
    rep, counts = [], []
    ce.check_base_sha_resolvable(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_base_sha_the_history_holds_is_clean(tmp_path):
    repo, _ = _repo(tmp_path)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]


def test_the_full_forty_character_sha_is_clean(tmp_path):
    repo, sha = _repo(tmp_path)
    d = repo / "benchmarks" / "results" / "gates" / "001001" / "no_gate.json"
    d.write_text(json.dumps({"cycle": "001001", "base_sha": sha}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_base_sha_no_object_answers_is_reported(tmp_path):
    repo, _ = _repo(tmp_path, base_sha=ZERO[:7])
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "A175-base-sha-unresolvable" in rep[0]["check"]
    assert "0000000" in rep[0]["msg"]
    assert rep[0]["path"].endswith("001001/no_gate.json")
    assert rep[0]["line"]
    assert counts == [1, 0, 1]


def test_a_gate_record_is_read_too(tmp_path):
    repo, _ = _repo(tmp_path, record="gate.json", base_sha=ZERO[:7])
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert rep[0]["path"].endswith("gate.json")
    assert counts == [1, 0, 1]


def test_both_records_of_one_directory_are_read(tmp_path):
    repo, sha = _repo(tmp_path)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    (g / "gate.json").write_text(json.dumps(
        {"cycle": "001001", "base_sha": ZERO[:7]}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert rep[0]["path"].endswith("gate.json")
    assert counts == [2, 1, 1]


def test_one_missing_commit_is_reported_once_per_record(tmp_path):
    repo, _ = _repo(tmp_path, base_sha=ZERO[:7])
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    (g / "gate.json").write_text(json.dumps(
        {"cycle": "001001", "base_sha": ZERO[:7]}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 2
    assert counts == [2, 0, 2]


def test_a_numeric_base_sha_is_skipped(tmp_path):
    repo, _ = _repo(tmp_path, base_sha=7)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_placeholder_base_sha_is_skipped(tmp_path):
    # "PENDING" is a spelling A56 owns for the landed commit, not a base sha
    repo, _ = _repo(tmp_path, base_sha="PENDING")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_record_without_a_base_sha_is_skipped(tmp_path):
    repo, _ = _repo(tmp_path)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    (g / "no_gate.json").write_text(json.dumps({"cycle": "001001"}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_short_spelling_is_still_a_claim(tmp_path):
    repo, _ = _repo(tmp_path, base_sha="abc1234")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert counts == [1, 0, 1]


def test_the_same_commit_in_two_directories_is_asked_once(tmp_path):
    repo, sha = _repo(tmp_path)
    g2 = repo / "benchmarks" / "results" / "gates" / "002002"
    g2.mkdir(parents=True)
    (g2 / "no_gate.json").write_text(json.dumps(
        {"cycle": "002002", "base_sha": sha[:7]}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [2, 1, 0]


def test_a_repository_without_gate_dirs_is_skipped(tmp_path):
    repo, _ = _repo(tmp_path)
    import shutil
    shutil.rmtree(repo / "benchmarks" / "results")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
