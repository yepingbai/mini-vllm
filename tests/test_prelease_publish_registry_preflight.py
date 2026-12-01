"""A G4-violating run must be refused *before* the registry is rewritten.

``prelease_publish.py`` refused a run whose own ledger row is a G4 invariant
violation (``registry_blocks_publish``) only at the very end of ``main``: the
refusal printed its message after ``gate_registry.write_registry()`` had already
rewritten both registry artifacts, after the trend/dashboard writers, and -- on
``--commit`` -- after the cycle's publish commit had been made.  The file that
names the violation therefore recorded the violating run, and the history
contained a commit that the tool itself said must not exist.

The registry is a pure function of the ledger, so it can be built before any
writer runs.  These tests pin the ordering through the real CLI entry point in a
throwaway git repository:

* a registry-blocking row leaves both registry artifacts byte-identical, leaves
  ``HEAD`` where it was, leaves the index clean and never invokes a writer;
* a clean row still rewrites the registry and still commits;
* ``--check`` refuses the same run with the same message and exit code.

Only path *plumbing* is redirected (the ledger/results/versions roots and the
registry's output paths); ``build_registry``/``write_registry`` are the real
functions, and git is a real repository, because the defect is an ordering bug
between those writers and the refusal, not a formatting one.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import gate_registry as gr  # noqa: E402
from scripts import prelease_publish as pp  # noqa: E402

REFUSAL = "invariant: run {run_id} would be published as a G4 violation; refusing to publish"
SELF_VIOLATION = "! invariant violated by THIS run: {run_id}"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()


def _row(run_id: str, *, recorded_g4: bool | None) -> dict:
    """One ledger row; ``recorded_g4=True`` with no metrics is the violation."""
    return {
        "schema_version": 1,
        "run_id": run_id,
        "created_at": "2026-12-01T21:31:00+0800",
        "branch": f"bench-dev-improved-{run_id}-agent1",
        "proposal_id": f"preflight-{run_id}",
        "decision": "rejected",
        "kind": "no_gate",
        "metrics": None,
        "failure_reasons": [],
        "gates": {"G4_reproducibility": recorded_g4},
    }


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    """A throwaway git repo whose committed registry is a sentinel to protect."""
    root = tmp_path / "repo"
    ledger = root / "benchmarks" / "ledger"
    results = root / "benchmarks" / "results"
    versions = results / "versions"
    for path in (ledger, results, versions):
        path.mkdir(parents=True)
    (results / "gate_registry.json").write_text('{"sentinel": "committed registry"}\n')
    (results / "GATE_REGISTRY.md").write_text("# committed registry\n")

    _git(root, "init", "-q")
    _git(root, "config", "user.email", "preflight@example.com")
    _git(root, "config", "user.name", "preflight")

    monkeypatch.setattr(pp, "ROOT", root)
    monkeypatch.setattr(pp, "LEDGER", ledger)
    monkeypatch.setattr(pp, "RESULTS", results)
    monkeypatch.setattr(pp, "VERSIONS", versions)
    monkeypatch.setattr(pp, "read_ledger", lambda: [])
    # Redirect only the directories the registry reads/writes; both functions
    # stay the real implementations, so this is an ordering test, not a mock.
    real_build, real_write = gr.build_registry, gr.write_registry
    gates = results / "gates"
    monkeypatch.setattr(
        gr, "build_registry", lambda *a, **k: real_build(ledger_dir=ledger, gates_dir=gates)
    )
    monkeypatch.setattr(
        gr,
        "write_registry",
        lambda *a, **k: real_write(
            ledger_dir=ledger,
            gates_dir=gates,
            out_json=results / "gate_registry.json",
            out_md=results / "GATE_REGISTRY.md",
        ),
    )
    return root


def _commit_row(repo: Path, row: dict) -> None:
    path = repo / "benchmarks" / "ledger" / f"{row['run_id']}.json"
    path.write_text(json.dumps(row, indent=2, ensure_ascii=False) + "\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", f"ledger: record {row['run_id']}")


def _main(monkeypatch, *extra: str) -> int:
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", *extra])
    return pp.main()


def test_a_registry_violating_run_writes_nothing_and_commits_nothing(repo, monkeypatch, capsys):
    _commit_row(repo, _row("212955", recorded_g4=True))
    head_before = _git(repo, "rev-parse", "HEAD")
    registry_before = (repo / "benchmarks" / "results" / "gate_registry.json").read_bytes()
    markdown_before = (repo / "benchmarks" / "results" / "GATE_REGISTRY.md").read_bytes()

    invoked: list[tuple[str, ...]] = []
    monkeypatch.setattr(pp, "py", lambda *args: invoked.append(args))

    assert _main(monkeypatch, "--run-id", "212955", "--commit", "--no-trend", "--no-dashboard") == 1

    out = capsys.readouterr().out
    assert SELF_VIOLATION.format(run_id="212955") in out
    assert REFUSAL.format(run_id="212955") in out
    assert (repo / "benchmarks" / "results" / "gate_registry.json").read_bytes() == registry_before
    assert (repo / "benchmarks" / "results" / "GATE_REGISTRY.md").read_bytes() == markdown_before
    assert _git(repo, "rev-parse", "HEAD") == head_before
    assert _git(repo, "status", "--porcelain") == ""
    assert _git(repo, "diff", "--cached", "--name-only") == ""
    assert invoked == [], "no writer may run once the registry says this run is a violation"


def test_a_clean_run_still_writes_the_registry_and_still_commits(repo, monkeypatch, capsys):
    _commit_row(repo, _row("212956", recorded_g4=None))
    head_before = _git(repo, "rev-parse", "HEAD")
    invoked: list[tuple[str, ...]] = []
    monkeypatch.setattr(pp, "py", lambda *args: invoked.append(args))

    assert _main(monkeypatch, "--run-id", "212956", "--commit", "--no-trend", "--no-dashboard") == 0

    out = capsys.readouterr().out
    assert REFUSAL.format(run_id="212956") not in out
    registry = json.loads((repo / "benchmarks" / "results" / "gate_registry.json").read_text())
    assert [entry["run_id"] for entry in registry["entries"]] == ["212956"]
    assert registry["invariant"]["violations"] == []
    assert invoked == [("scripts/version_snapshot.py", "--latest")]
    assert _git(repo, "rev-parse", "HEAD") != head_before
    assert _git(repo, "log", "-1", "--pretty=%s") == "bench: publish artifacts for 212956 (no-version)"
    assert _git(repo, "status", "--porcelain") == ""


def test_check_refuses_the_same_run_before_any_derived_artifact_check(repo, monkeypatch, capsys):
    _commit_row(repo, _row("212955", recorded_g4=True))
    registry_before = (repo / "benchmarks" / "results" / "gate_registry.json").read_bytes()

    def never_checked(provenances):
        pytest.fail("the G4 refusal must come before the derived-artifact checks")

    monkeypatch.setattr(pp, "stale_derived_paths", never_checked)

    assert _main(monkeypatch, "--run-id", "212955", "--check") == 1

    out = capsys.readouterr().out
    assert SELF_VIOLATION.format(run_id="212955") in out
    assert REFUSAL.format(run_id="212955") in out
    assert (repo / "benchmarks" / "results" / "gate_registry.json").read_bytes() == registry_before
    assert _git(repo, "status", "--porcelain") == ""
