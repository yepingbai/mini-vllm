"""A313 -- the branch a ledger row names must still exist in the repository."""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, rows, raw=None, name="repo"):
    root = tmp_path / name
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for run, branch in rows.items():
        body = {"run_id": run, "branch": branch} if branch is not None else {"run_id": run}
        (ledger / (run + ".json")).write_text(json.dumps(body), encoding="utf-8")
    for filename, text in (raw or {}).items():
        (ledger / filename).write_text(text, encoding="utf-8")
    return str(ledger / "x.json")


def _scan(tmp_path, rows, branches=(), raw=None, counts=None, name="repo", git=None):
    path = _repo(tmp_path, rows, raw, name)
    rep = []
    counts = counts if counts is not None else []
    original = ce._local_branches
    try:
        if git is None:
            ce._local_branches = lambda repo: set(branches)
        else:
            ce._local_branches = git
        ce.check_ledger_branch_present(rep, [path], counts)
    finally:
        ce._local_branches = original
    return rep, counts


def test_a_row_whose_branch_still_exists_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"102101": "bench-dev-improved-102101-agent1"},
                        ["bench-dev-improved-102101-agent1"])
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_row_naming_a_deleted_branch_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"011820": "bench-dev-improved-011820-lead"},
                        ["bench-dev-improved-162454-agent1"])
    assert counts == [1, 1, 1]
    assert [r["check"] for r in rep] == ["A313-ledger-branch-present"]


def test_the_warning_is_a_warning_not_an_error(tmp_path):
    rep, _ = _scan(tmp_path, {"011820": "bench-dev-improved-011820-lead"})
    assert [r["level"] for r in rep] == ["WARN"]


def test_the_message_names_the_row_and_the_missing_branch(tmp_path):
    rep, _ = _scan(tmp_path, {"011820": "bench-dev-improved-011820-lead"})
    msg = rep[0]["msg"]
    assert "011820" in msg
    assert "bench-dev-improved-011820-lead" in msg


def test_the_warning_points_at_the_row_file(tmp_path):
    rep, _ = _scan(tmp_path, {"011820": "bench-dev-improved-011820-lead"})
    assert rep[0]["path"].endswith(os.path.join("ledger", "011820.json"))
    assert rep[0]["line"] == ""


def test_a_row_without_a_branch_is_read_but_not_named(tmp_path):
    rep, counts = _scan(tmp_path, {"102101": None})
    assert counts == [1, 0, 0]
    assert rep == []


def test_a_branch_outside_the_cycle_scheme_is_not_named(tmp_path):
    rep, counts = _scan(tmp_path, {"102101": "prerelease"})
    assert counts == [1, 0, 0]
    assert rep == []


def test_only_the_missing_branch_of_two_warns(tmp_path):
    rows = {"102101": "bench-dev-improved-102101-agent1",
            "103004": "bench-dev-improved-103004-agent1"}
    rep, counts = _scan(tmp_path, rows, ["bench-dev-improved-102101-agent1"])
    assert counts == [2, 2, 1]
    assert len(rep) == 1
    assert "103004" in rep[0]["msg"]


def test_an_unreadable_repository_reports_nothing(tmp_path):
    rep, counts = _scan(tmp_path, {"011820": "bench-dev-improved-011820-lead"}, git=lambda repo: None)
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_erased_ledger_cannot_crash_the_arm(tmp_path):
    path = _repo(tmp_path, {"102101": "bench-dev-improved-102101-agent1"})
    import shutil
    shutil.rmtree(os.path.dirname(path))
    rep = []
    counts = []
    original = ce._local_branches
    try:
        ce._local_branches = lambda repo: set()
        ce.check_ledger_branch_present(rep, [path], counts)
    finally:
        ce._local_branches = original
    assert rep == []
    assert counts == [0, 0, 0]


def test_the_counts_are_written_into_the_given_list(tmp_path):
    counts = []
    _scan(tmp_path, {"102101": "bench-dev-improved-102101-agent1"},
          ["bench-dev-improved-102101-agent1"], counts=counts)
    assert counts == [1, 1, 0]


def test_the_arm_runs_without_a_counts_sink(tmp_path):
    path = _repo(tmp_path, {"011820": "bench-dev-improved-011820-lead"})
    rep = []
    original = ce._local_branches
    try:
        ce._local_branches = lambda repo: set()
        ce.check_ledger_branch_present(rep, [path])
    finally:
        ce._local_branches = original
    assert len(rep) == 1


def test_a_corrupt_row_is_skipped_not_counted(tmp_path):
    rep, counts = _scan(tmp_path, {"102101": "bench-dev-improved-102101-agent1"},
                        ["bench-dev-improved-102101-agent1"],
                        raw={"103004.json": "{not json"})
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_real_repository_holding_the_branch_is_clean(tmp_path):
    path = _repo(tmp_path, {"102101": "bench-dev-improved-102101-agent1"})
    root = os.path.dirname(os.path.dirname(os.path.dirname(path)))
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                    "--allow-empty", "-m", "x"], cwd=root, check=True)
    subprocess.run(["git", "branch", "bench-dev-improved-102101-agent1"], cwd=root, check=True)
    rep = []
    counts = []
    ce.check_ledger_branch_present(rep, [path], counts)
    assert counts == [1, 1, 0]
    assert rep == []
