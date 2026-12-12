"""A73: the script a row says measured it must be one the repository kept."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

OLD = "print('gate v1')\n"
NEW = "print('gate v2')\n"


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t",
                    "-c", "user.email=t@example.com", *args],
                   check=True, capture_output=True)


def _repo(tmp_path, versions=(OLD,), rows=None, git=True, live=None):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    scripts = repo / "scripts"
    scripts.mkdir()
    (scripts / "run_gate.py").write_text(versions[0], encoding="utf-8")
    if git:
        _git(repo, "init", "-q")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "v1")
        for index, text in enumerate(versions[1:], start=2):
            (scripts / "run_gate.py").write_text(text, encoding="utf-8")
            _git(repo, "add", "-A")
            _git(repo, "commit", "-q", "-m", f"v{index}")
    if live is not None:
        (scripts / "run_gate.py").write_text(live, encoding="utf-8")
    for name, row in (rows or {}).items():
        (ledger / f"{name}.json").write_text(json.dumps(row), encoding="utf-8")
    return ledger


def _row(run_id, digest):
    return {"run_id": run_id, "decision": "rejected",
            "provenance": {"gate_script_sha256": digest}}


def _scan(root):
    rep, counts = [], []
    ce.check_gate_script_identity(rep, [str(root)], counts)
    return rep, counts


def test_digest_of_the_committed_script_resolves(tmp_path):
    rep, counts = _scan(_repo(tmp_path, rows={"120000": _row("120000", _sha(OLD))}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_digest_of_an_older_revision_still_resolves(tmp_path):
    root = _repo(tmp_path, versions=(OLD, NEW),
                 rows={"120000": _row("120000", _sha(OLD))})
    rep, counts = _scan(root)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_digest_no_revision_ever_had_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, rows={"120000": _row("120000", "0" * 64)}))
    assert len(rep) == 1
    assert rep[0]["check"] == "A73-gate-script-unresolved"
    assert rep[0]["level"] == "WARN"
    assert "0" * 64 in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_a_row_without_a_digest_is_skipped(tmp_path):
    root = _repo(tmp_path, rows={"120000": {"run_id": "120000", "provenance": {}}})
    rep, counts = _scan(root)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_repository_without_git_is_not_judged(tmp_path):
    root = _repo(tmp_path, git=False, rows={"120000": _row("120000", "f" * 64)})
    rep, counts = _scan(root)
    assert rep == []
    assert counts == [0, 0, 0]


def test_the_working_tree_file_counts_as_a_revision(tmp_path):
    root = _repo(tmp_path, rows={"120000": _row("120000", _sha(NEW))}, live=NEW)
    rep, counts = _scan(root)
    assert rep == []
    assert counts == [1, 1, 0]


def test_two_rows_sharing_one_digest_are_each_counted(tmp_path):
    root = _repo(tmp_path, rows={"120000": _row("120000", _sha(OLD)),
                                 "130000": _row("130000", _sha(OLD))})
    rep, counts = _scan(root)
    assert rep == []
    assert counts == [2, 2, 0]
