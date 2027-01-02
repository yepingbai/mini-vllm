"""A323 -- the commit a ledger row says it landed must exist and be reachable."""

import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

FULL = "5ba25f87dd1023a133443e4307bf689d9bc4c2f8"
GONE = "6c852764371674873a5292045546fd1edbcc8df5"
SHORT = "5ba25f8"


def _repo(tmp_path, rows):
    root = tmp_path / "repo"
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for run, body in rows:
        (ledger / ("%s.json" % run)).write_text(json.dumps(body), encoding="utf-8")
    return str(ledger)


def _row(candidate=None, commit=None, run="001000"):
    row = {"run_id": run}
    if candidate is not None:
        row["candidate"] = {"sha": candidate}
    if commit is not None:
        row["accuracy"] = {"git_commit": commit}
    return run, row


def _scan(tmp_path, rows, resolved=None, reached=(), answers=True):
    calls = []
    resolved = {FULL: FULL} if resolved is None else resolved

    def fake_objects(repo, shas):
        calls.append(sorted(set(shas)))
        return {sha: resolved[sha] for sha in shas if sha in resolved}

    def fake_reached(repo):
        return None if not answers else {sha for sha in resolved.values() if sha in reached}

    saved = (ce._commit_objects, ce._reached_commits)
    ce._commit_objects, ce._reached_commits = fake_objects, fake_reached
    try:
        rep = []
        counts = []
        ce.check_ledger_landed_sha(rep, [_repo(tmp_path, rows)], counts)
    finally:
        ce._commit_objects, ce._reached_commits = saved
    return rep, counts, calls


def test_a_reachable_commit_is_clean(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [_row(candidate=FULL)], reached={FULL})
    assert counts == [1, 1, 1, 0, 0, 0]
    assert rep == []


def test_both_spellings_of_the_same_commit_are_one_finding(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [_row(candidate=FULL, commit=FULL)], reached={FULL})
    assert counts == [1, 2, 2, 0, 0, 0]
    assert rep == []


def test_an_amended_away_commit_is_named(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [_row(candidate=FULL)], reached=set())
    assert counts == [1, 1, 0, 0, 1, 0]
    assert len(rep) == 1
    assert "no ref reaches it" in rep[0]["msg"]
    assert FULL in rep[0]["msg"]


def test_a_commit_no_object_holds_is_missing_not_unanchored(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [_row(candidate=GONE)], resolved={}, reached=set())
    assert counts == [1, 1, 0, 1, 0, 0]
    assert len(rep) == 1
    assert "no commit object in this repository" in rep[0]["msg"]


def test_an_abbreviation_is_resolved_before_it_is_judged(tmp_path):
    rep, counts, calls = _scan(tmp_path, [_row(candidate=SHORT)], resolved={SHORT: FULL}, reached={FULL})
    assert counts == [1, 1, 1, 0, 0, 0]
    assert rep == []
    assert calls == [[SHORT]]


def test_an_unreadable_repository_accuses_nobody(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [_row(candidate=FULL)], answers=False)
    assert counts == [1, 1, 0, 0, 0, 1]
    assert rep == []


def test_a_value_that_is_not_a_commit_id_is_not_a_claim(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [_row(candidate="working tree")], reached={FULL})
    assert counts == [1, 0, 0, 0, 0, 1]
    assert rep == []


def test_a_row_with_no_commit_makes_no_claim(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [("001000", {"run_id": "001000"})], reached={FULL})
    assert counts == [0, 0, 0, 0, 0, 0]
    assert rep == []


def test_real_git_separates_an_amended_commit_from_a_reachable_one(tmp_path):
    """End to end against a throwaway repository: the arm must read real history."""
    if shutil.which("git") is None:
        return
    root = tmp_path / "gitrepo"
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
    run = lambda *a: subprocess.run(["git", "-C", str(root)] + list(a), check=True,
                                    capture_output=True, text=True, env=env)
    run("init", "-q", "-b", "main")
    (root / "a.txt").write_text("one\n", encoding="utf-8")
    run("add", "a.txt")
    run("commit", "-q", "-m", "first")
    amended = run("rev-parse", "HEAD").stdout.strip()
    (root / "a.txt").write_text("two\n", encoding="utf-8")
    run("commit", "-q", "-a", "--amend", "-m", "first (amended)")
    head = run("rev-parse", "HEAD").stdout.strip()
    assert amended != head
    # The amended commit is in no ref, but the object still exists.
    assert run("cat-file", "-e", amended + "^{commit}").returncode == 0
    assert run("rev-list", "--all").stdout.count(amended) == 0
    for run_id, sha in (("001000", head), ("002000", amended)):
        (ledger / ("%s.json" % run_id)).write_text(
            json.dumps({"run_id": run_id, "candidate": {"sha": sha}}), encoding="utf-8")
    rep, counts = [], []
    ce.check_ledger_landed_sha(rep, [str(ledger)], counts)
    assert counts == [2, 2, 1, 0, 1, 0]
    assert len(rep) == 1
    assert rep[0]["cycle"] == "002000"
    assert amended in rep[0]["msg"]
