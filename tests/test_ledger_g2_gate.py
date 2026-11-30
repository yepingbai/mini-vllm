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


# --- the refusal really refuses -------------------------------------------

def _run(tmp_path, acc, decision="accepted", reasons=()):
    cmp_path = tmp_path / "comparison.json"
    cmp_path.write_text(json.dumps(comparison(acc, failure_reasons=list(reasons))))
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "record_ledger.py"),
         "--comparison", str(cmp_path), "--out-dir", str(tmp_path / "ledger"),
         "--run-id", "990001", "--branch", "b", "--decision", decision,
         "--tl-approval", "APPROVED:x", "--tl-signoff", "SIGNED:x", "--reason", "t"],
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
