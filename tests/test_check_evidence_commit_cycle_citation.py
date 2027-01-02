"""A312 -- a commit subject that files itself under a cycle must cite a row the archive holds."""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, ids=(), name="repo"):
    root = tmp_path / name
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for run in ids:
        (ledger / (run + ".json")).write_text(json.dumps({"run_id": run}), encoding="utf-8")
    return str(ledger / "x.json"), root


def _scan(tmp_path, cited, ids=(), commits=None, counts=None, name="repo"):
    path, root = _repo(tmp_path, ids, name)
    real_ids = ce._known_cycle_ids
    real_subjects = ce._cycle_subjects
    ce._known_cycle_ids = lambda repo: (set(ids), [])
    total = len(cited) if commits is None else commits
    ce._cycle_subjects = lambda repo: (total, list(cited))
    try:
        rep = []
        counts = counts if counts is not None else []
        ce.check_commit_cycle_citation(rep, [path], counts)
    finally:
        ce._known_cycle_ids = real_ids
        ce._cycle_subjects = real_subjects
    return rep, counts


def _cited(subject, sha="a" * 40):
    return (sha, ce._A312_SUBJECT.match(subject).group(1))


def test_a_subject_citing_a_ledger_row_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, [_cited("cycle 145300: record the arm")], ids=["145300"])
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_subject_citing_nothing_warns(tmp_path):
    rep, counts = _scan(tmp_path, [_cited("cycle 999999: record the arm")], ids=["145300"])
    assert counts == [1, 1, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A312-commit-cycle-citation"
    assert rep[0]["level"] == "WARN"


def test_the_message_names_the_short_sha_and_the_id(tmp_path):
    rep, counts = _scan(tmp_path, [_cited("cycle 999999: x", sha="b" * 40)], ids=[])
    assert "b" * 12 in rep[0]["msg"]
    assert "999999" in rep[0]["msg"]


def test_a_retry_suffix_resolves_when_the_row_has_it(tmp_path):
    rep, counts = _scan(tmp_path, [_cited("cycle 143001-r2: retry")], ids=["143001-r2"])
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_retry_suffix_does_not_resolve_when_no_row_has_it(tmp_path):
    rep, counts = _scan(tmp_path, [_cited("cycle 143001-r2: retry")], ids=["143001"])
    assert counts == [1, 1, 1]


def test_a_subject_outside_the_shape_is_not_counted(tmp_path):
    rep, counts = _scan(tmp_path, [], commits=1)
    assert counts == [1, 0, 0]
    assert rep == []


def test_a_subject_that_does_not_open_with_the_shape_is_out_of_scope(tmp_path):
    rep, counts = _scan(tmp_path, [], commits=1)
    assert counts == [1, 0, 0]


def test_every_commit_is_counted_once(tmp_path):
    rep, counts = _scan(tmp_path, [_cited("cycle 145300: one"), _cited("cycle 145300: two")],
                        ids=["145300"], commits=3)
    assert counts == [3, 2, 0]


def test_two_dangling_citations_are_both_reported(tmp_path):
    rep, counts = _scan(tmp_path, [_cited("cycle 999998: a"), _cited("cycle 999999: b")], ids=[])
    assert counts == [2, 2, 2]
    assert len(rep) == 2


def test_the_counts_are_reset_at_the_start(tmp_path):
    rep, counts = _scan(tmp_path, [_cited("cycle 145300: one")], ids=["145300"], counts=[9, 9, 9])
    assert counts == [1, 1, 0]


def test_a_bare_tmp_tree_names_no_archive(tmp_path):
    rep = []
    counts = []
    ce.check_commit_cycle_citation(rep, [str(tmp_path)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_a_repository_git_cannot_read_resolves_nothing(tmp_path):
    path, root = _repo(tmp_path, ["145300"])
    rep = []
    counts = []
    ce.check_commit_cycle_citation(rep, [path], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_the_subject_scanner_finds_the_cycle_and_drops_the_rest(tmp_path):
    root = tmp_path / "gitrepo"
    root.mkdir()
    run = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t"]

    def _git(*args):
        return subprocess.run(run + list(args), capture_output=True, text=True, check=True)

    _git("init", "-q")
    (root / "f.txt").write_text("x", encoding="utf-8")
    _git("add", "f.txt")
    _git("commit", "-q", "-m", "cycle 145300: record the arm")
    (root / "f.txt").write_text("y", encoding="utf-8")
    _git("add", "f.txt")
    _git("commit", "-q", "-m", "unrelated work")
    commits, cited = ce._cycle_subjects(str(root))
    assert commits == 2
    assert [cid for _sha, cid in cited] == ["145300"]


def test_the_subject_scanner_reads_no_history_outside_a_repository(tmp_path):
    assert ce._cycle_subjects(str(tmp_path)) == (None, [])
