"""G2 must be derived from a bound, exact, run-local accuracy payload.

``record_ledger`` used to answer G2 with ``bool(payload.get("passed"))``, which
certifies a payload that compared nothing, a stringified pass, an approximate
mode that RELEASE_STANDARD 3.2 forbids, and a stale payload left behind in a
reused ``--out`` directory beside ``accuracy_failed``.

Every case here is a shape a real (or careless) producer can emit; the two
"legal" fixtures use 10/10 and 8/8 on purpose so the rule cannot be hardcoded to
the release golden's twelve cases.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import record_ledger as rl  # noqa: E402


def comparison(acc=None, **extra):
    base = {"passed": True, "perf_index": 1.05, "failure_reasons": [], "accuracy": acc}
    base.update(extra)
    return base


def full(n=12, agreement=1.0, **kw):
    payload = {"passed": True, "exact": n, "total": n, "token_agreement": agreement}
    payload.update(kw)
    return payload


# --- the four certifiable-but-false shapes -------------------------------

def test_a_payload_that_compared_nothing_cannot_pass():
    assert rl.accuracy_gate(comparison(full(12, total=0, exact=0))) is False


def test_a_stringified_pass_cannot_pass():
    assert rl.accuracy_gate(comparison(full(12, passed="false"))) is False
    assert rl.accuracy_gate(comparison(full(12, passed="true"))) is False
    assert rl.accuracy_gate(comparison(full(12, passed=1))) is False


def test_an_approximate_mode_cannot_pass_an_exact_gate():
    acc = {"passed": True, "exact": 10, "total": 12, "token_agreement": 0.9833,
           "mode": "approx"}
    assert rl.accuracy_gate(comparison(acc)) is False


def test_a_failed_check_outranks_the_payload_it_left_behind():
    # the stale --out payload from the previous run says passed: true
    stale = full(12)
    assert rl.accuracy_gate(comparison(stale, failure_reasons=["accuracy_failed"]) ) is False
    assert rl.accuracy_gate(comparison(stale, failure_reasons=["accuracy_missing"])) is False
    assert rl.accuracy_gate(comparison(stale, failure_reasons=["accuracy_unbound:git_commit"])) is False


def test_a_short_or_disagreeing_payload_cannot_pass():
    assert rl.accuracy_gate(comparison(full(12, exact=11))) is False
    assert rl.accuracy_gate(comparison(full(12, agreement=0.999))) is False
    assert rl.accuracy_gate(comparison(full(12, total="12"))) is False
    assert rl.accuracy_gate(comparison(full(12, total=True))) is False


# --- what must stay legal -------------------------------------------------

@pytest.mark.parametrize("n", [8, 10, 12])
def test_an_exact_payload_of_any_size_still_passes(n):
    assert rl.accuracy_gate(comparison(full(n))) is True


def test_a_legacy_payload_without_mode_or_agreement_still_passes():
    assert rl.accuracy_gate(comparison({"passed": True, "exact": 12, "total": 12})) is True


def test_a_skipped_accuracy_block_is_not_green():
    assert rl.accuracy_gate(comparison({})) is False
    assert rl.accuracy_gate({"passed": True}) is False


# --- G2 must name the candidate G3 timed ----------------------------------

def timed(acc, sha="a" * 40, model="b" * 64):
    """A comparison shaped like the one ``run_gate.py`` actually writes."""
    return comparison(acc, candidate={"repo": "/r", "sha": sha, "branch": "b", "dirty": False},
                      model_sha256=model)


def test_a_payload_from_another_commit_cannot_certify_this_candidate():
    row = timed(full(12, git_commit="c" * 40, model_sha256="b" * 64))
    assert rl.accuracy_identity_mismatches(row) == ["accuracy_unbound:git_commit"]
    assert rl.accuracy_gate(row) is False


def test_a_payload_from_another_checkpoint_cannot_certify_this_model():
    row = timed(full(12, git_commit="a" * 40, model_sha256="d" * 64))
    assert rl.accuracy_identity_mismatches(row) == ["accuracy_unbound:model_sha256"]
    assert rl.accuracy_gate(row) is False


def test_both_identities_are_reported_when_both_are_wrong():
    row = timed(full(12, git_commit="c" * 40, model_sha256="d" * 64))
    assert rl.accuracy_identity_mismatches(row) == [
        "accuracy_unbound:git_commit", "accuracy_unbound:model_sha256"]
    assert rl.accuracy_gate(row) is False


def test_a_matching_identity_still_passes():
    row = timed(full(12, git_commit="a" * 40, model_sha256="b" * 64))
    assert rl.accuracy_identity_mismatches(row) == []
    assert rl.accuracy_gate(row) is True


def test_absence_on_either_side_stays_legal():
    # a legacy payload that predates the identity fields
    assert rl.accuracy_gate(timed(full(12))) is True
    # a comparison with no candidate block at all (the cafe fixture's shape)
    assert rl.accuracy_gate(comparison(full(12, git_commit="cafe", model_sha256="m"))) is True
    # an older comparison with no model digest: the git pair still binds
    legacy = comparison(full(12, git_commit="a" * 40, model_sha256="m"),
                        candidate={"sha": "a" * 40})
    assert rl.accuracy_identity_mismatches(legacy) == []
    # empty strings are absence, not contradiction
    assert rl.accuracy_gate(timed(full(12, git_commit="", model_sha256=""))) is True


def test_a_non_string_identity_is_ignored_rather_than_crashing():
    assert rl.accuracy_identity_mismatches(timed(full(12, git_commit=None, model_sha256=7))) == []


def test_the_real_gate_artifact_is_bound_and_a_stale_commit_breaks_it():
    real = json.loads((ROOT / "benchmarks/results/gates/172002/comparison.json").read_text())
    assert rl.accuracy_identity_mismatches(real) == []
    assert rl.accuracy_gate(real) is True
    stale = json.loads(json.dumps(real))
    stale["accuracy"]["git_commit"] = "0" * 40
    assert rl.accuracy_identity_mismatches(stale) == ["accuracy_unbound:git_commit"]
    assert rl.accuracy_gate(stale) is False


# --- the refusal really refuses -------------------------------------------

def _run(tmp_path, acc, decision="accepted", reasons=()):
    cmp_path = tmp_path / "comparison.json"
    cmp_path.write_text(json.dumps(comparison(acc, failure_reasons=list(reasons))))
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "record_ledger.py"),
         "--comparison", str(cmp_path), "--out-dir", str(tmp_path / "ledger"),
         "--run-id", "990001", "--branch", "b", "--decision", decision,
         # G5 wants a receipt that names the row's own proposal (133005); the
         # id is incidental here -- these tests pin the G2 accuracy gate.
         "--proposal-id", "p-990001", "--tl-approval", "APPROVED:p-990001",
         "--tl-signoff", "SIGNED:p-990001", "--reason", "t"],
        capture_output=True, text=True)


def test_an_accepted_row_with_a_fabricated_accuracy_square_is_refused(tmp_path):
    proc = _run(tmp_path, {"passed": True, "exact": 0, "total": 0})
    assert proc.returncode != 0
    assert "accuracy" in (proc.stderr + proc.stdout)
    assert not (tmp_path / "ledger" / "990001.json").exists()


def test_a_rejected_row_still_documents_the_failure(tmp_path):
    proc = _run(tmp_path, {"passed": True, "exact": 0, "total": 0}, decision="rejected")
    assert proc.returncode == 0, proc.stderr
    entry = json.loads((tmp_path / "ledger" / "990001.json").read_text())
    assert entry["gates"]["G2_accuracy"] is False


def test_the_entry_keeps_the_fields_g2_was_derived_from(tmp_path):
    proc = _run(tmp_path, full(12, mode="exact", git_commit="cafe",
                               model_sha256="m", golden_sha256="g"))
    assert proc.returncode == 0, proc.stderr
    acc = json.loads((tmp_path / "ledger" / "990001.json").read_text())["accuracy"]
    assert acc["mode"] == "exact"
    assert acc["golden_sha256"] == "g"
    assert acc["model_sha256"] == "m"
    assert acc["git_commit"] == "cafe"


# --- the producer side: no stale payload may be bound --------------------

def test_run_gate_drops_the_payload_before_the_check_and_binds_it_after():
    src = (ROOT / "scripts" / "run_gate.py").read_text()
    unlink = src.index("acc_path.unlink()")
    run = src.index("proc = subprocess.run(cmd)")
    bind = src.index('if proc.returncode == 0 and acc_path.exists():')
    assert unlink < run < bind, "a reused --out must be cleared before the check runs"


def _run_payload(tmp_path, payload, decision="accepted"):
    cmp_path = tmp_path / "comparison.json"
    cmp_path.write_text(json.dumps(payload))
    # Pass the branch this payload itself names (143245): a real comparison
    # carries candidate.branch, and the writer now refuses a row whose --branch
    # contradicts it. The payloads here are real gate artifacts, so the flag has
    # to agree with them; the shapes pinned below are about G2, not identity.
    cand = payload.get("candidate") if isinstance(payload, dict) else None
    branch = (cand.get("branch") if isinstance(cand, dict) else None) or "b"
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "record_ledger.py"),
         "--comparison", str(cmp_path), "--out-dir", str(tmp_path / "ledger"),
         "--run-id", "990001", "--branch", branch, "--decision", decision,
         # G5 wants a receipt that names the row's own proposal (133005); the
         # id is incidental here -- these tests pin the G2 accuracy gate.
         "--proposal-id", "p-990001", "--tl-approval", "APPROVED:p-990001",
         "--tl-signoff", "SIGNED:p-990001", "--reason", "t"],
        capture_output=True, text=True)


def test_a_stale_payload_cannot_be_recorded_as_accepted(tmp_path):
    real = json.loads((ROOT / "benchmarks/results/gates/172002/comparison.json").read_text())
    real["accuracy"]["git_commit"] = "0" * 40  # measured on some other commit
    real["failure_reasons"] = []
    proc = _run_payload(tmp_path, real)
    assert proc.returncode != 0
    assert "accuracy" in (proc.stderr + proc.stdout)
    assert not (tmp_path / "ledger" / "990001.json").exists()


def test_a_rejected_row_records_which_identity_was_unbound(tmp_path):
    real = json.loads((ROOT / "benchmarks/results/gates/172002/comparison.json").read_text())
    real["accuracy"]["model_sha256"] = "0" * 64
    real["failure_reasons"] = []
    proc = _run_payload(tmp_path, real, decision="rejected")
    assert proc.returncode == 0, proc.stderr
    entry = json.loads((tmp_path / "ledger" / "990001.json").read_text())
    assert entry["gates"]["G2_accuracy"] is False
    assert "accuracy_unbound:model_sha256" in entry["failure_reasons"]


def test_a_matching_real_payload_still_records_accepted(tmp_path):
    real = json.loads((ROOT / "benchmarks/results/gates/172002/comparison.json").read_text())
    real["failure_reasons"] = []
    proc = _run_payload(tmp_path, real)
    assert proc.returncode == 0, proc.stderr
    entry = json.loads((tmp_path / "ledger" / "990001.json").read_text())
    assert entry["gates"]["G2_accuracy"] is True
    assert "accuracy_unbound" not in " ".join(entry["failure_reasons"])
