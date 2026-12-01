"""A10: the ledger is the archive's index, and nothing resolved its citations.

``benchmarks/ledger/*.json`` names its evidence in ``gate_artifact`` and no
reader opened that path, so the archive could be erased while the validator
stayed green. Measured on 352165d: deleting ``results/gates/172002`` (the only
*accepted* row that cites one) left ``scanned 110 ... RESULT: PASS`` exit 0
byte-identical, and deleting all 97 cited dirs only moved the scanned count
110 -> 15 and still ended PASS, because a deleted dir is never enumerated and
A9 refuses only a root that yields no dir at all.
"""
import importlib.util
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_evidence.py"
GATES = ROOT / "benchmarks" / "results" / "gates"
BASELINE = ROOT / "scripts" / "evidence_baseline.json"

spec = importlib.util.spec_from_file_location("check_evidence", SCRIPT)
ce = importlib.util.module_from_spec(spec)
sys.modules["check_evidence"] = ce
spec.loader.exec_module(ce)

RECORD = {
    "kind": "no_gate",
    "reason": "clean.",
    "decision": "rejected",
    "perf_index": 1.0,
    "changed_files": ["mini_vllm/foo.py"],
    "timed_path_untouched": True,
    "test_suite": {"result": "10 passed"},
    "ceiling_measurements": {"dispatch_count_per_layer": {"delta": 0, "per_step": 0}},
    "passed": False,
}


def archive(tmp_path):
    """A throw-away checkout: <tmp>/repo/benchmarks/{ledger,results/gates}."""
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    gates = repo / "benchmarks" / "results" / "gates"
    ledger.mkdir(parents=True)
    gates.mkdir(parents=True)
    return repo, ledger, gates


def add_cycle(ledger, gates, cycle, *, gate_artifact=None, decision="rejected"):
    d = dict(RECORD, cycle=cycle)
    gate = gates / cycle
    gate.mkdir()
    (gate / "no_gate.json").write_text(json.dumps(d), encoding="utf-8")
    (gate / "pytest.json").write_text(
        json.dumps({"passed": 10, "summary": "10 passed"}), encoding="utf-8")
    row = {
        "run_id": cycle,
        "decision": decision,
        "gate_artifact": gate_artifact if gate_artifact is not None
        else f"benchmarks/results/gates/{cycle}/no_gate.json",
    }
    (ledger / f"{cycle}.json").write_text(json.dumps(row), encoding="utf-8")
    return gate


def scan(path):
    report, scanned, _, _, _, bad = ce.run([str(path)], baseline=str(BASELINE))
    return report, scanned, bad


def erase(path):
    shutil.rmtree(path)


def checks(report, level="ERROR"):
    return sorted(f["check"] for f in report if f["level"] == level)


# --- the hole: an erased artifact its own row points at ---------------------

def test_a_cited_gate_dir_that_was_erased_fails(tmp_path):
    _, ledger, gates = archive(tmp_path)
    gone = add_cycle(ledger, gates, "990101")
    add_cycle(ledger, gates, "990102")
    erase(gone)
    report, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A10-artifact-missing"], bad
    assert bad[0]["cycle"] == "990101"
    assert "990101" in bad[0]["msg"]
    assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 1


def test_erasing_most_of_the_archive_reports_every_lost_row(tmp_path):
    _, ledger, gates = archive(tmp_path)
    made = [add_cycle(ledger, gates, f"99011{i}") for i in range(5)]
    for gate in made[:4]:
        erase(gate)
    _, _, bad = scan(gates)
    assert sorted(f["cycle"] for f in bad) == ["990110", "990111", "990112", "990113"]


def test_the_ledger_is_read_even_when_one_path_is_pinned(tmp_path):
    """The release check names one cycle; the rest of the index still counts."""
    _, ledger, gates = archive(tmp_path)
    erased = add_cycle(ledger, gates, "990121")
    kept = add_cycle(ledger, gates, "990122")
    erase(erased)
    report, _, _, _, _, bad = ce.run([str(kept)], baseline=str(BASELINE))
    assert [f["check"] for f in bad] == ["A10-artifact-missing"], bad
    assert bad[0]["cycle"] == "990121"


def test_a_citation_is_resolved_against_its_own_archive_not_this_checkout(tmp_path):
    """A copy under /tmp must be judged against itself, not against ROOT."""
    _, ledger, gates = archive(tmp_path)
    add_cycle(ledger, gates, "990131",
              gate_artifact="benchmarks/results/gates/003730/pytest.json")
    _, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A10-artifact-missing"], bad


# --- fail-closed when the index itself is gone ------------------------------

def test_an_erased_ledger_cannot_report_pass(tmp_path):
    repo, ledger, gates = archive(tmp_path)
    add_cycle(ledger, gates, "990141")
    erase(ledger)
    report, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A10-unscanned"], bad
    assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 1


def test_an_empty_ledger_cannot_report_pass(tmp_path):
    _, _, gates = archive(tmp_path)
    report, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A10-unscanned"], bad
    assert "cannot report PASS" in bad[0]["msg"]


def test_a_tree_that_is_not_a_checkout_is_not_refused(tmp_path):
    """A bare tmp gates root names no archive, so A10 has nothing to say."""
    gates = tmp_path / "gates"
    gates.mkdir()
    assert ce.ledger_root([str(gates)]) is None
    assert ce.ledger_root([str(GATES)]) == str(ROOT / "benchmarks" / "ledger")


# --- severity: only the repairable half is fail-closed ----------------------

def test_a_citation_outside_the_archive_is_advisory(tmp_path):
    _, ledger, gates = archive(tmp_path)
    add_cycle(ledger, gates, "990151",
              gate_artifact="/tmp/gate990151/comparison.json")
    report, _, bad = scan(gates)
    assert bad == []
    assert checks(report, "WARN") == ["A10-artifact-outside"]
    assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 0


def test_accepted_evidence_that_vanished_outside_the_archive_is_an_error(tmp_path):
    _, ledger, gates = archive(tmp_path)
    add_cycle(ledger, gates, "990161",
              gate_artifact="/tmp/gate990161/comparison.json", decision="accepted")
    report, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A10-artifact-outside"], bad


def test_an_accepted_row_that_names_no_artifact_is_only_advisory(tmp_path):
    """v001-v007 are immutable, so the 7 legacy accepted rows cannot be errors."""
    _, ledger, gates = archive(tmp_path)
    add_cycle(ledger, gates, "990171", gate_artifact="", decision="accepted")
    report, _, bad = scan(gates)
    assert bad == []
    assert checks(report, "WARN") == ["A10-artifact-undeclared"]


# --- the real archive -------------------------------------------------------

def test_the_real_ledger_resolves_every_in_archive_citation():
    report, scanned, bad = scan(GATES)
    assert scanned >= 40
    assert bad == [], bad
    assert not [f for f in report if f["level"] == "ERROR"]
    outside = [f for f in report
               if f["check"] == "A10-artifact-outside" and f["cycle"] in
               ("124848", "130141")]
    assert len(outside) == 2, "both /tmp-citing rows stay advisory, not errors"
    assert ce.main([str(GATES), "--baseline", str(BASELINE)]) == 0
