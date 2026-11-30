"""Tests for ``scripts/check_release_state.py`` -- the post-publish verifier.

Every fixture is a throwaway git repo under ``tmp_path`` with real
``refs/remotes/origin/{main,prerelease}`` refs, because the verifier's whole job
is to compare the local evidence against what ``prerelease`` actually contains.
Using the real repo here would only prove that today's state is clean.

``HEAD`` always ends up on a ``bench-dev-improved-*`` branch: the checked-in
cycle protocol runs there, so a check that keys off the branch name would
false-alarm on every real cycle.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "check_release_state.py"

ACCEPTED = {
    "schema_version": 1,
    "run_id": "081008",
    "created_at": "2026-11-30T08:10:08+0800",
    "branch": "bench-dev-improved-081008-agent1",
    "proposal_id": "P-0810",
    "decision": "accepted",
    "perf_index": 1.052,
    "accuracy": {"passed": True, "exact": 8, "total": 8},
    "gates": {
        "G0_scope": True,
        "G1_tests": True,
        "G2_accuracy": True,
        "G3_performance": True,
        "G4_reproducibility": True,
        "G5_review": True,
        "G6_merge": False,
    },
}


def _git(repo: Path, *args: str) -> str:
    out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    assert out.returncode == 0, f"git {' '.join(args)} failed: {out.stderr}"
    return out.stdout.strip()


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=1) + "\n")


def _publish(repo: Path, run_id: str, version: str, accepted: int) -> None:
    """Add a version bundle + dashboard whose counts agree with ``accepted``."""
    _write(repo / f"benchmarks/results/versions/{version}/manifest.json",
           {"version": version, "run_id": run_id, "perf_index": 1.052})
    _write(repo / "benchmarks/results/versions/index.json",
           {"schema_version": 1, "count": accepted, "latest": version})
    _write(repo / "benchmarks/results/dashboard/dashboard.json",
           {"summary": {"cycles": 2, "accepted": accepted}, "versions": [{"version": version}]})


def make_repo(tmp_path: Path) -> Path:
    """A minimal, consistent checkout whose ``origin/prerelease`` holds the cycle."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "bench@example.com")
    _git(repo, "config", "user.name", "bench")

    rejected = dict(ACCEPTED, run_id="080007", created_at="2026-11-30T08:00:07+0800",
                    decision="rejected", perf_index=None, gates={})
    _write(repo / "benchmarks/ledger/080007.json", rejected)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "cycle 1")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")

    _git(repo, "checkout", "-q", "-b", "prerelease")
    _write(repo / "benchmarks/ledger/081008.json", ACCEPTED)
    _publish(repo, "081008", "v001", accepted=1)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "publish 081008")
    _git(repo, "update-ref", "refs/remotes/origin/prerelease", "HEAD")

    # The cycle protocol always runs on a bench branch, one commit behind the merge.
    _git(repo, "checkout", "-q", "-b", "bench-dev-improved-081008-agent1")
    return repo


def run(repo: Path, *extra: str) -> tuple[int, dict]:
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(repo), *extra],
        capture_output=True, text=True,
    )
    return proc.returncode, json.loads(proc.stdout)


def test_consistent_cycle_passes_from_a_bench_branch(tmp_path):
    code, report = run(make_repo(tmp_path))
    assert code == 0, report["problems"]
    assert report["ok"] is True
    assert report["branch"].startswith("bench-dev-improved-")
    assert report["run_id"] == "081008"
    assert report["accepted"] == report["versions"] == report["dashboard_accepted"] == 1
    assert report["ahead_of_main"] == 1


def test_cycle_committed_on_bench_branch_but_not_pushed_fails(tmp_path):
    repo = make_repo(tmp_path)
    pushed = dict(ACCEPTED, run_id="091009", created_at="2026-11-30T09:10:09+0800")
    _write(repo / "benchmarks/ledger/091009.json", pushed)
    _publish(repo, "091009", "v002", accepted=2)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "cycle 091009: not pushed yet")
    code, report = run(repo, "--run-id", "091009")
    assert code == 1
    problems = report["problems"]
    assert any("origin/prerelease lacks benchmarks/ledger/091009.json" in p for p in problems), problems
    assert any("dashboard accepted=1 is stale vs local 2" in p for p in problems), problems


def test_dashboard_count_disagreeing_with_version_dirs_fails(tmp_path):
    repo = make_repo(tmp_path)
    _write(repo / "benchmarks/results/dashboard/dashboard.json",
           {"summary": {"cycles": 2, "accepted": 2}, "versions": [{"version": "v001"}]})
    code, report = run(repo)
    assert code == 1
    assert any("versions/v*/ dirs" in p for p in report["problems"]), report["problems"]


def test_dashboard_count_disagreeing_with_accepted_ledger_fails(tmp_path):
    repo = make_repo(tmp_path)
    # Version dirs and dashboard agree (2), but only one accepted ledger cycle exists.
    _write(repo / "benchmarks/results/versions/v002/manifest.json",
           {"version": "v002", "run_id": "080007"})
    _publish(repo, "081008", "v002", accepted=2)
    code, report = run(repo)
    assert code == 1
    assert any("accepted ledger cycles" in p for p in report["problems"]), report["problems"]


def test_ledger_entry_that_disagrees_with_its_file_name_fails(tmp_path):
    repo = make_repo(tmp_path)
    _write(repo / "benchmarks/ledger/081008.json", dict(ACCEPTED, run_id="081009"))
    code, report = run(repo)
    assert code == 1
    assert any("run_id != file name" in p for p in report["problems"]), report["problems"]


def test_missing_gates_block_fails(tmp_path):
    repo = make_repo(tmp_path)
    _write(repo / "benchmarks/ledger/081008.json", dict(ACCEPTED, gates={"G0_scope": True}))
    code, report = run(repo)
    assert code == 1
    assert any("gates missing" in p for p in report["problems"]), report["problems"]


@pytest.mark.parametrize("field,value,needle", [
    ("schema_version", 2, "schema_version != 1"),
    ("decision", "maybe", "decision outside enum"),
    ("accuracy", None, "accuracy block missing"),
])
def test_ledger_field_violations_fail(tmp_path, field, value, needle):
    repo = make_repo(tmp_path)
    _write(repo / "benchmarks/ledger/081008.json", dict(ACCEPTED, **{field: value}))
    code, report = run(repo)
    assert code == 1
    assert any(needle in p for p in report["problems"]), report["problems"]


def test_unparseable_ledger_entry_fails(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "benchmarks/ledger/081008.json").write_text("{not json")
    code, report = run(repo, "--run-id", "081008")
    assert code == 1
    assert any("missing or unparseable" in p for p in report["problems"]), report["problems"]


def test_unreadable_ref_fails(tmp_path):
    repo = make_repo(tmp_path)
    code, report = run(repo, "--ref", "origin/does-not-exist")
    assert code == 1
    assert any("cannot read origin/does-not-exist" in p for p in report["problems"]), report["problems"]


def test_empty_ledger_fails(tmp_path):
    repo = make_repo(tmp_path)
    for path in (repo / "benchmarks/ledger").glob("*.json"):
        path.unlink()
    code, report = run(repo)
    assert code == 1
    assert "benchmarks/ledger is empty" in report["problems"]
