"""Tests for ``scripts/check_release_state.py`` -- the post-publish verifier.

Every fixture is a throwaway git repo under ``tmp_path`` with real
``refs/remotes/origin/{main,prerelease}`` refs, because the verifier's whole job
is to compare the local evidence against what ``prerelease`` actually contains.
Using the real repo here would only prove that today's state is clean.

``HEAD`` always ends up on a ``bench-dev-improved-*`` branch: the checked-in
cycle protocol runs there, so a check that keys off the branch name would
false-alarm on every real cycle.

The fixture carries a ``metrics`` block because acceptance is re-derived with the
canonical ``accepted_cycle`` predicate from ``benchmarks/make_dashboard.py``,
which reads ``metrics.<case>.{baseline,candidate}`` through ``load_cycles``.  It
also carries a ``cumulative`` chain in both the version manifest and the
dashboard summary because the verifier compares the re-derived chain with both.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "check_release_state.py"

#: perf_index of the accepted fixture row; with one accepted cycle the chain is
#: just this number.
PERF = 1.052

ACCEPTED = {
    "schema_version": 1,
    "run_id": "081008",
    "created_at": "2026-11-30T08:10:08+0800",
    "branch": "bench-dev-improved-081008-agent1",
    "proposal_id": "P-0810",
    #: The same discipline applies to the scope receipt: ``G0_scope`` is stored
    #: as ``bool(tl_approval)``, so the release path now replays the writer's
    #: own ``APPROVED:`` + *this* row's ``proposal_id`` rule over the field.
    "tl_approval": "APPROVED:P-0810",
    #: A canonically accepted row carries the reviewer's own receipt, and the
    #: release path re-derives it: ``SIGNED:`` + *this* row's ``proposal_id``.
    #: The fixture must be shaped like a row the writer would have written,
    #: otherwise the verifier is being tested against a row that cannot exist.
    "tl_signoff": "SIGNED:P-0810",
    "decision": "accepted",
    "perf_index": PERF,
    "accuracy": {"passed": True, "exact": 12, "total": 12},
    "gates": {
        "G0_scope": True,
        "G1_tests": True,
        "G2_accuracy": True,
        "G3_performance": True,
        "G4_reproducibility": True,
        "G5_review": True,
        "G6_merge": False,
    },
    "metrics": {
        "decode_b1": {
            "baseline": {"primary_tok_s": 100.0, "primary_tok_s_cv": 0.01},
            "candidate": {"primary_tok_s": 105.2, "primary_tok_s_cv": 0.01},
            "ratio_tok_s": PERF,
        },
        "decode_b8": {
            "baseline": {"primary_tok_s": 400.0, "primary_tok_s_cv": 0.01},
            "candidate": {"primary_tok_s": 420.8, "primary_tok_s_cv": 0.01},
            "ratio_tok_s": PERF,
        },
        "prefill_512": {
            "baseline": {"ttft_p50_ms": 100.0, "ttft_cv": 0.01},
            "candidate": {"ttft_p50_ms": 95.06, "ttft_cv": 0.01},
            "ratio_ttft_base_over_candidate": PERF,
        },
    },
}


def _git(repo: Path, *args: str) -> str:
    out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    assert out.returncode == 0, f"git {' '.join(args)} failed: {out.stderr}"
    return out.stdout.strip()


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=1) + "\n")


def _publish(repo: Path, run_id: str, version: str, accepted: int, cumulative: float) -> None:
    """Add a version bundle + dashboard whose counts and chain agree."""
    _write(repo / f"benchmarks/results/versions/{version}/manifest.json",
           {"version": version, "run_id": run_id, "perf_index": PERF,
            "cumulative": cumulative})
    _write(repo / "benchmarks/results/versions/index.json",
           {"schema_version": 1, "count": accepted, "latest": version})
    _write(repo / "benchmarks/results/dashboard/dashboard.json",
           {"summary": {"cycles": 2, "accepted": accepted, "cumulative": cumulative},
            "versions": [{"version": version}]})


def make_repo(tmp_path: Path) -> Path:
    """A minimal, consistent checkout whose ``origin/prerelease`` holds the cycle."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "bench@example.com")
    _git(repo, "config", "user.name", "bench")

    rejected = dict(ACCEPTED, run_id="080007", created_at="2026-11-30T08:00:07+0800",
                    branch="bench-dev-improved-080007-agent1",
                    decision="rejected", perf_index=None, gates={})
    _write(repo / "benchmarks/ledger/080007.json", rejected)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "cycle 1")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")

    _git(repo, "checkout", "-q", "-b", "prerelease")
    _write(repo / "benchmarks/ledger/081008.json", ACCEPTED)
    # The accepted row asserts ``G1_tests: True``; the verifier now replays the
    # recorder's own parser over the stamp beside the cited artifact, so the
    # fixture has to carry the evidence the square claims.
    _write(repo / "benchmarks/results/gates/081008/pytest.json",
           {"passed": 5, "failed": 0})
    _publish(repo, "081008", "v001", accepted=1, cumulative=PERF)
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
    _publish(repo, "091009", "v002", accepted=2, cumulative=PERF * PERF)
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
           {"summary": {"cycles": 2, "accepted": 2, "cumulative": PERF},
            "versions": [{"version": "v001"}]})
    code, report = run(repo)
    assert code == 1
    assert any("versions/v*/ dirs" in p for p in report["problems"]), report["problems"]


def test_dashboard_count_disagreeing_with_accepted_ledger_fails(tmp_path):
    repo = make_repo(tmp_path)
    # Version dirs and dashboard agree (2), but only one accepted ledger cycle exists.
    _write(repo / "benchmarks/results/versions/v002/manifest.json",
           {"version": "v002", "run_id": "080007"})
    _publish(repo, "081008", "v002", accepted=2, cumulative=PERF * PERF)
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


def test_accepted_row_with_false_accuracy_gate_is_not_accepted(tmp_path):
    """Key-presence is not enough: an accepted claim with G2=False is rejected."""
    repo = make_repo(tmp_path)
    _write(repo / "benchmarks/ledger/081008.json",
           dict(ACCEPTED, gates=dict(ACCEPTED["gates"], G2_accuracy=False)))
    code, report = run(repo)
    assert code == 1
    problems = report["problems"]
    assert any("fail canonical accepted_cycle()" in p for p in problems), problems
    assert any("G2_accuracy" in p for p in problems), problems
    assert report["accepted"] == 0


def test_perf_index_tamper_keeps_the_count_but_moves_the_chain(tmp_path):
    """A count check still sees 1 accepted; only the chain reveals the tamper."""
    repo = make_repo(tmp_path)
    _write(repo / "benchmarks/ledger/081008.json", dict(ACCEPTED, perf_index=1.30))
    code, report = run(repo)
    assert code == 1
    problems = report["problems"]
    assert report["accepted"] == 1
    assert report["cumulative"] == pytest.approx(1.30)
    assert any("cumulative chain" in p and "dashboard summary" in p for p in problems), problems


def test_version_manifest_cumulative_disagreeing_with_chain_fails(tmp_path):
    """The immutable bundle must pin the same chain the ledger re-derives."""
    repo = make_repo(tmp_path)
    _write(repo / "benchmarks/results/versions/v001/manifest.json",
           {"version": "v001", "run_id": "081008", "perf_index": PERF,
            "cumulative": 9.99})
    code, report = run(repo)
    assert code == 1
    assert any("versions/v001: cumulative" in p for p in report["problems"]), report["problems"]


def test_perf_index_not_backed_by_its_own_metrics_fails(tmp_path):
    """The chain's only input is the row's perf_index; re-derive it from the ratios.

    Regenerating the dashboard and the bundle from the tampered scalar makes every
    artifact agree with every other, so the cross-artifact chain comparison cannot
    see it: the row's own ``metrics`` block is the only witness left.
    """
    repo = make_repo(tmp_path)
    _write(repo / "benchmarks/ledger/081008.json", dict(ACCEPTED, perf_index=1.30))
    _publish(repo, "081008", "v001", accepted=1, cumulative=1.30)
    code, report = run(repo)
    assert code == 1
    problems = report["problems"]
    assert report["accepted"] == 1
    assert any("re-derived from its own metrics" in p and "081008" in p for p in problems), problems


def test_accepted_row_without_derivable_ratios_fails_closed(tmp_path):
    """An accepted row whose ratio block cannot be re-derived is refused, not excused."""
    repo = make_repo(tmp_path)
    row = json.loads(json.dumps(ACCEPTED))
    # A zero candidate TTFT makes the prefill ratio uncomputable while leaving the
    # baseline/candidate pair present, so the row is still canonically "accepted".
    row["metrics"]["prefill_512"].pop("ratio_ttft_base_over_candidate")
    row["metrics"]["prefill_512"]["candidate"]["ttft_p50_ms"] = 0.0
    _write(repo / "benchmarks/ledger/081008.json", row)
    code, report = run(repo)
    assert code == 1
    problems = report["problems"]
    assert report["accepted"] == 1
    assert any("no derivable b1/b8/prefill ratio" in p and "081008" in p for p in problems), problems


def test_accepted_row_claiming_a_partial_accuracy_sweep_fails(tmp_path):
    """G2_accuracy is the row's own boolean; the accuracy block is the evidence.

    A row that records 11/12 exact with ``passed`` still true is canonically
    "accepted" and its perf_index still multiplies the chain, so every count and
    chain check stays green.  Only reading exact/total sees it.
    """
    repo = make_repo(tmp_path)
    _write(repo / "benchmarks/ledger/081008.json",
           dict(ACCEPTED, accuracy={"passed": True, "exact": 11, "total": 12,
                                    "token_agreement": 0.917}))
    code, report = run(repo)
    assert code == 1
    problems = report["problems"]
    assert report["accepted"] == 1
    assert report["cumulative"] == pytest.approx(PERF)
    assert any("accuracy 11/12 exact is not a clean sweep" in p for p in problems), problems


def test_accepted_row_with_non_count_accuracy_pair_fails_closed(tmp_path):
    """Two ints are not enough: ``exact > total`` and JSON booleans are refused."""
    repo = make_repo(tmp_path)
    cases = [{"passed": True, "exact": 13, "total": 12},
             {"passed": True, "exact": True, "total": True},
             {"passed": True, "exact": "12", "total": "12"},
             {"passed": True}]
    for accuracy in cases:
        _write(repo / "benchmarks/ledger/081008.json", dict(ACCEPTED, accuracy=accuracy))
        code, report = run(repo)
        assert code == 1, accuracy
        assert any("accuracy block is not a clean sweep" in p for p in report["problems"]), \
            (accuracy, report["problems"])


def test_manifest_lying_about_its_slot_fails(tmp_path):
    """A ``vNNN`` manifest that declares another slot must not publish green.

    ``scripts/version_snapshot.py`` refuses this on the producer side
    ("refusing a bundle that lies about its slot") and ``update_index``
    catalogues by the declared field, so the verifier is the last gate that
    can catch a hand-edited or mis-generated bundle before it ships.
    """
    repo = make_repo(tmp_path)
    path = repo / "benchmarks/results/versions/v001/manifest.json"
    manifest = json.loads(path.read_text())
    manifest["version"] = "v009"
    _write(path, manifest)
    code, report = run(repo)
    assert code == 1
    assert any("lie about its slot" in p for p in report["problems"]), report["problems"]


def test_manifest_without_a_declared_version_fails_closed(tmp_path):
    repo = make_repo(tmp_path)
    path = repo / "benchmarks/results/versions/v001/manifest.json"
    manifest = json.loads(path.read_text())
    manifest.pop("version")
    _write(path, manifest)
    code, report = run(repo)
    assert code == 1
    assert any("lie about its slot" in p for p in report["problems"]), report["problems"]


def _stamp(repo: Path, payload) -> None:
    """Rewrite the stamp the accepted row's ``G1_tests: True`` claims."""
    _write(repo / "benchmarks/results/gates/081008/pytest.json", payload)


def test_accepted_row_whose_g1_square_has_no_stamp_fails(tmp_path):
    """A true square with nothing beside it is a claim, not evidence.

    The recorder writes ``G1_tests`` once from ``<comparison>/pytest.json`` and
    no reader used to open that file again, so a deleted (or never written)
    stamp left an accepted row asserting a green suite with no witness.
    """
    repo = make_repo(tmp_path)
    (repo / "benchmarks/results/gates/081008/pytest.json").unlink()
    code, report = run(repo)
    assert code == 1
    assert any("cannot be re-derived" in p and "G1_tests=true" in p
               for p in report["problems"]), report["problems"]


def test_accepted_row_whose_stamp_reports_a_red_suite_fails(tmp_path):
    """The stamp that says failed=1 must not certify a true square."""
    repo = make_repo(tmp_path)
    _stamp(repo, {"passed": 12, "failed": 1})
    code, report = run(repo)
    assert code == 1
    assert any("cannot be re-derived" in p and "verdict=False" in p
               for p in report["problems"]), report["problems"]


def test_accepted_row_whose_stamp_is_a_skipped_suite_fails_closed(tmp_path):
    """A skipped suite records ``None`` at write time, so true is unbound."""
    repo = make_repo(tmp_path)
    _stamp(repo, {"passed": None, "skipped": True})
    code, report = run(repo)
    assert code == 1
    assert any("cannot be re-derived" in p and "verdict=None" in p
               for p in report["problems"]), report["problems"]


def test_stamp_beside_the_cited_artifact_wins_over_the_convention(tmp_path):
    """The row's own citation decides which stamp is replayed, not the path.

    A green stamp in the ``gates/<run_id>/`` convention directory must not
    rescue a row whose cited artifact sits in a red one.
    """
    repo = make_repo(tmp_path)
    row = dict(ACCEPTED, gate_artifact="benchmarks/results/gates/bundle/row.json")
    _write(repo / "benchmarks/ledger/081008.json", row)
    _write(repo / "benchmarks/results/gates/bundle/row.json", {"run_id": "081008"})
    _write(repo / "benchmarks/results/gates/bundle/pytest.json",
           {"passed": 5, "failed": 0})
    code, report = run(repo)
    assert code == 0, report["problems"]
    _write(repo / "benchmarks/results/gates/bundle/pytest.json",
           {"passed": 5, "failed": 2})
    code, report = run(repo)
    assert code == 1
    assert any("cannot be re-derived" in p and "gates/bundle/pytest.json" in p
               for p in report["problems"]), report["problems"]
