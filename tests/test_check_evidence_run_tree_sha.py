"""A314 -- a commit a gate record says it ran on must be reachable from a ref."""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

FULL = "5ba25f87dd1023a133443e4307bf689d9bc4c2f8"
OTHER = "ade285513fb7b0767475e6382d2332877122b2aa"
GONE = "6c852764371674873a5292045546fd1edbcc8df5"


def _repo(tmp_path, gates, name="repo"):
    root = tmp_path / name
    (root / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    for run, filename, body in gates:
        target = root / "benchmarks" / "results" / "gates" / run / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, gates, resolved=None, unreached=(), answers=True, trees=None):
    calls = []
    resolved = {FULL: FULL, OTHER: OTHER, GONE: GONE} if resolved is None else resolved
    trees = {} if trees is None else trees

    def fake_objects(repo, shas):
        calls.append(sorted(set(shas)))
        return {sha: resolved[sha] for sha in shas if sha in resolved}

    def fake_unreached(repo, shas):
        return None if not answers else {sha for sha in shas if sha in unreached}

    def fake_trees(repo, revs):
        return {rev: trees[rev] for rev in revs if rev in trees}

    saved = (ce._commit_objects, ce._unreached_commits, ce._tree_objects)
    ce._commit_objects, ce._unreached_commits, ce._tree_objects = fake_objects, fake_unreached, fake_trees
    try:
        rep = []
        counts = []
        ce.check_gate_run_tree_sha(rep, [_repo(tmp_path, gates)], counts)
    finally:
        (ce._commit_objects, ce._unreached_commits, ce._tree_objects) = saved
    return rep, counts, calls


def test_an_anchored_claim_is_clean(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [("121851", "pytest.json", {"head": FULL, "run_head": FULL})])
    assert counts == [1, 2, 2, 0, 0, 0, 0]
    assert rep == []


def test_an_unreachable_claim_in_a_published_record_is_an_error(tmp_path):
    rep, counts, _calls = _scan(
        tmp_path,
        [("105523", "pytest.json", {"head": GONE, "published": {"run_head": GONE}})],
        unreached=(GONE,),
    )
    assert counts == [1, 2, 0, 2, 0, 0, 0]
    assert len(rep) == 1
    assert rep[0]["check"] == "A314-run-tree-sha"
    assert rep[0]["level"] == "ERROR"
    assert rep[0]["path"].endswith("105523/pytest.json")
    assert GONE in rep[0]["msg"]
    assert "in head, published.run_head as" in rep[0]["msg"]


def test_a_hand_written_record_stays_advisory(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [("101251", "pytest.json", {"head": GONE})], unreached=(GONE,))
    assert counts == [1, 1, 0, 0, 1, 0, 0]
    assert len(rep) == 1
    assert rep[0]["level"] == "WARN"
    assert "published" in rep[0]["msg"]


def test_a_name_no_object_holds_is_reported_as_missing(tmp_path):
    rep, counts, _calls = _scan(
        tmp_path,
        [("001", "pytest.json", {"head": "deadbeef", "published": {"final_head": "deadbeef"}})],
        resolved={},
    )
    assert counts == [1, 2, 0, 2, 0, 0, 0]
    assert len(rep) == 1
    assert rep[0]["level"] == "ERROR"
    assert "no commit object" in rep[0]["msg"]


def test_a_record_without_a_claim_is_not_counted(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [("001", "pytest.json", {"cycle": "001", "passed": 3})])
    assert counts == [0, 0, 0, 0, 0, 0, 0]
    assert rep == []


def test_prose_in_a_claim_field_is_not_classified(tmp_path):
    body = {"head": "branch bench-dev-improved-001-agent1 @ 5ba25f8"}
    rep, counts, calls = _scan(tmp_path, [("001", "pytest.json", body)])
    assert counts == [1, 0, 0, 0, 0, 1, 0]
    assert rep == []
    assert calls == [[]]


def test_an_abbreviation_is_read_through_to_the_object(tmp_path):
    rep, counts, calls = _scan(
        tmp_path,
        [("001", "pytest.json", {"head": GONE[:7]})],
        resolved={GONE[:7]: GONE},
        unreached=(GONE,),
    )
    assert counts == [1, 1, 0, 0, 1, 0, 0]
    assert calls == [[GONE[:7]]]
    assert GONE in rep[0]["msg"]
    assert GONE[:7] + " " not in rep[0]["msg"]


def test_the_tree_and_the_sha_field_are_out_of_scope(tmp_path):
    body = {"tree": GONE, "sha": GONE, "base_sha": GONE}
    rep, counts, _calls = _scan(tmp_path, [("001", "pytest.json", body)], unreached=(GONE,))
    assert counts == [0, 0, 0, 0, 0, 0, 0]
    assert rep == []


def test_a_repository_git_cannot_read_reports_nothing(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [("001", "pytest.json", {"head": FULL})], answers=False)
    assert counts == [1, 1, 0, 0, 0, 1, 0]
    assert rep == []


def test_one_finding_per_record_and_commit(tmp_path):
    body = {"head": GONE, "run_head": GONE, "final_head": GONE}
    rep, counts, _calls = _scan(tmp_path, [("105523", "pytest.json", body)], unreached=(GONE,))
    assert counts == [1, 3, 0, 0, 3, 0, 0]
    assert len(rep) == 1
    assert "final_head, head, run_head" in rep[0]["msg"]


def test_only_pytest_json_is_read(tmp_path):
    rep, counts, _calls = _scan(
        tmp_path,
        [("001", "comparison.json", {"head": GONE}), ("001", "pytest.json", {"head": FULL})],
    )
    assert counts == [1, 1, 1, 0, 0, 0, 0]
    assert rep == []


def test_a_malformed_record_is_skipped(tmp_path):
    rep, counts, _calls = _scan(tmp_path, [("001", "pytest.json", "{not json")])
    assert counts == [0, 0, 0, 0, 0, 0, 0]
    assert rep == []


def test_the_counts_are_reset_between_runs(tmp_path):
    counts = [9, 9, 9, 9, 9, 9, 9]
    saved = (ce._commit_objects, ce._unreached_commits, ce._tree_objects)
    ce._commit_objects = lambda repo, shas: {sha: sha for sha in shas}
    ce._unreached_commits = lambda repo, shas: set()
    ce._tree_objects = lambda repo, revs: {}
    try:
        rep = []
        ce.check_gate_run_tree_sha(rep, [_repo(tmp_path, [("001", "pytest.json", {"head": FULL})])], counts)
        assert counts == [1, 1, 1, 0, 0, 0, 0]
        ce.check_gate_run_tree_sha(rep, [_repo(tmp_path, [], name="empty")], counts)
        assert counts == [0, 0, 0, 0, 0, 0, 0]
    finally:
        (ce._commit_objects, ce._unreached_commits, ce._tree_objects) = saved


def test_an_amended_away_commit_survives_but_is_unreachable(tmp_path):
    """The real git question: the object is still there, no ref walks to it."""
    repo = tmp_path / "gitrepo"
    repo.mkdir()
    ident = ["-c", "user.email=t@t", "-c", "user.name=t"]

    def g(*args):
        return subprocess.run(["git", "-C", str(repo), *ident, *args],
                              capture_output=True, text=True, check=True).stdout.strip()

    g("init", "-q")
    g("commit", "-q", "--allow-empty", "-m", "one")
    first = g("rev-parse", "HEAD")
    g("commit", "-q", "--allow-empty", "-m", "two")
    amended = g("rev-parse", "HEAD")
    g("reset", "-q", "--hard", first)
    g("commit", "-q", "--allow-empty", "-m", "two again")
    head = g("rev-parse", "HEAD")
    assert ce._commit_objects(str(repo), [amended, amended[:7]]) == {amended: amended, amended[:7]: amended}
    assert ce._unreached_commits(str(repo), [amended]) == {amended}
    assert ce._unreached_commits(str(repo), [first, head]) == set()
    assert ce._unreached_commits(str(repo), []) == set()


# ------------------------------------- the published pair must be one commit -- #

TREE_A = "1111111111111111111111111111111111111111"
TREE_B = "2222222222222222222222222222222222222222"


def test_a_published_tree_from_another_commit_is_an_error(tmp_path):
    """The pair the writer stamps is a claim too, and nobody compared its halves."""
    body = {"head": FULL, "published": {"final_head": FULL, "final_tree": TREE_B}}
    rep, counts, _calls = _scan(tmp_path, [("001", "pytest.json", body)],
                                trees={FULL: TREE_A, TREE_B: TREE_B})
    assert counts == [1, 2, 2, 0, 0, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A314-run-tree-sha"
    assert rep[0]["level"] == "ERROR"
    assert FULL in rep[0]["msg"] and TREE_B in rep[0]["msg"]
    assert rep[0]["path"].endswith("001/pytest.json")


def test_a_published_tree_that_is_the_heads_tree_is_clean(tmp_path):
    body = {"head": FULL, "published": {"final_head": FULL, "final_tree": TREE_A}}
    rep, counts, _calls = _scan(tmp_path, [("001", "pytest.json", body)],
                                trees={FULL: TREE_A, TREE_A: TREE_A})
    assert counts == [1, 2, 2, 0, 0, 0, 0]
    assert rep == []


def test_an_unresolvable_published_tree_keeps_todays_verdict(tmp_path):
    """Reachability owns the unreadable half; this arm must not invent an accusation."""
    body = {"head": FULL, "published": {"final_head": FULL, "final_tree": TREE_B}}
    rep, counts, _calls = _scan(tmp_path, [("001", "pytest.json", body)], trees={FULL: TREE_A})
    assert counts == [1, 2, 2, 0, 0, 0, 0]
    assert rep == []


def test_a_pair_naming_an_abbreviated_tree_still_matches(tmp_path):
    body = {"published": {"final_head": FULL, "final_tree": TREE_A}}
    rep, counts, _calls = _scan(tmp_path, [("001", "pytest.json", body)],
                                trees={FULL: TREE_A, TREE_A: TREE_A})
    assert counts[-1] == 0
    assert rep == []
