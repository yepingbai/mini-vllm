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
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_evidence.py"
GATES = ROOT / "benchmarks" / "results" / "gates"
VERSIONS = ROOT / "benchmarks" / "results" / "versions"
LEDGER = ROOT / "benchmarks" / "ledger"
BASELINE = ROOT / "scripts" / "evidence_baseline.json"


def _accepted_rows():
    """The archive's accepted rows, so the coverage counts are re-derived.

    Pinning them as literals means every accepted cycle needs a fixture edit
    that no reviewer can check against the archive in front of them.
    """
    rows = [json.loads(path.read_text(encoding="utf-8"))
            for path in sorted(LEDGER.glob("*.json"))]
    return [row for row in rows if row.get("decision") == "accepted"]


def _bindable(rows):
    """Accepted rows whose cited gate_artifact still resolves in the archive."""
    return [row["run_id"] for row in rows
            if isinstance(row.get("gate_artifact"), str)
            and row["gate_artifact"].strip()
            and (ROOT / row["gate_artifact"]).exists()]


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
    # A50 also speaks: the synthetic changed_files name paths this tmp tree
    # does not hold, so the arm reports them beside the citation.
    assert checks(report, "WARN") == ["A10-artifact-outside",
                                      "A50-changed-file-missing"]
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
    # A11 also speaks here: an accepted row with no metrics block multiplies the
    # chain and cannot be replayed, so it is disclosed as unverifiable rather
    # than left silently green (see test_an_unreplayable_row_is_unverifiable).
    # A170 also speaks here: the fixture's row says accepted while the no_gate.json
    # beside it says rejected, which is the drift A170 exists to report.  Real
    # accepted rows cite a comparison.json, so the archive itself is unaffected.
    assert checks(report, "WARN") == ["A10-artifact-undeclared",
                                      "A11-unverifiable",
                                      "A170-no-gate-row-pairing",
                                      "A50-changed-file-missing"]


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


# --- A11: an accepted row must reproduce its own index ---------------------
#
# ``perf_index`` is the chain multiplier and, for 7 of the 8 accepted rows, the
# ledger's stored samples are the only surviving evidence (their gate dirs are
# gone). Replaying the index from those samples reproduces all 8 recorded values
# at 0.0e+00, so a mismatch is an exact ERROR with no threshold to argue about.


def metrics_of(cycle="172002"):
    """The real stored metrics/perf_index of an accepted row, to replay."""
    row = json.loads((ROOT / "benchmarks" / "ledger" / f"{cycle}.json")
                     .read_text(encoding="utf-8"))
    return row["metrics"], row["perf_index"]


def write_envelope(repo, max_value=1.0290213670611388):
    """The A/A envelope record the dispersion cut is read from."""
    p = (repo / "benchmarks" / "results" / "gates" / "aa_calibration"
         / "summary.json")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"envelope": {"min": 0.9694504025481641,
                                          "max": max_value, "n": 4}}),
                 encoding="utf-8")
    return p


def write_cert(gate, **over):
    """The accuracy certificate every accepted row's gate dir carries.

    A16 re-reads ``accuracy.json`` beside the cited artifact, so a fixture that
    builds a *faithful* accepted row has to supply the document the real ones
    all have (082254, 091641 and 172002 each record exact == total == 12).  The
    archive() fixtures that predate A16 omitted it, which made their minimal
    trees look like rows whose certificate had been deleted.
    """
    cert = {"exact": 12, "total": 12, "passed": True,
            "mode": "exact", "token_agreement": 1.0}
    cert.update(over)
    (gate / "accuracy.json").write_text(json.dumps(cert), encoding="utf-8")
    return cert


def add_accepted(ledger, gates, cycle, *, metrics=None, perf_index=1.0,
                 created_at="2026-11-30T00:00:00+0800"):
    gate = gates / cycle
    gate.mkdir()
    (gate / "no_gate.json").write_text(
        json.dumps(dict(RECORD, cycle=cycle)), encoding="utf-8")
    (gate / "pytest.json").write_text(
        json.dumps({"passed": 10, "summary": "10 passed"}), encoding="utf-8")
    write_cert(gate)
    row = {"run_id": cycle, "decision": "accepted", "gate_artifact": "",
           "perf_index": perf_index}
    if metrics is not None:
        row["metrics"] = metrics
    if created_at is not None:
        row["created_at"] = created_at
    (ledger / f"{cycle}.json").write_text(json.dumps(row), encoding="utf-8")
    return row


def a11(report, level=None):
    return [f for f in report if f["check"].startswith("A11-")
            and (level is None or f["level"] == level)]


def test_a_sample_vector_that_does_not_reproduce_the_index_is_an_error(tmp_path):
    """Rescaling one side's samples moves the replayed index, not the recorded one.

    The recorded perf_index 1.043554161820279 is quoted in the message, so the
    operator can see both numbers; a row whose evidence no longer supports its
    own multiplier is an exact ERROR, not a threshold judgement.
    """
    repo, ledger, gates = archive(tmp_path)
    write_envelope(repo)
    metrics, recorded = metrics_of()
    metrics["decode_b1"]["candidate"]["primary_tok_s_values"] = [
        v * 1.10 for v in metrics["decode_b1"]["candidate"]["primary_tok_s_values"]]
    add_accepted(ledger, gates, "990181", metrics=metrics, perf_index=recorded)
    report, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A11-index-not-reproduced"], bad
    assert "1.0772402106488101" in bad[0]["msg"], bad[0]["msg"]
    assert "1.043554161820279" in bad[0]["msg"], bad[0]["msg"]
    assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 1


def test_a_faithful_row_replays_with_no_error(tmp_path):
    """The real 172002 samples still support their recorded index exactly."""
    repo, ledger, gates = archive(tmp_path)
    write_envelope(repo)
    metrics, recorded = metrics_of()
    add_accepted(ledger, gates, "990191", metrics=metrics, perf_index=recorded)
    report, _, bad = scan(gates)
    assert bad == [], bad
    assert a11(report, "ERROR") == []
    # 172002's own dispersion is the borderline case, so it still warns.
    assert [f["check"] for f in a11(report, "WARN")] == ["A11-accepted-within-null"]


def test_a_rejected_row_is_not_replayed(tmp_path):
    """A rejected row multiplies nothing, so its numbers are not the chain's."""
    repo, ledger, gates = archive(tmp_path)
    write_envelope(repo)
    metrics, _ = metrics_of()
    metrics["decode_b1"]["candidate"]["primary_tok_s_values"] = [
        v * 1.10 for v in metrics["decode_b1"]["candidate"]["primary_tok_s_values"]]
    add_cycle(ledger, gates, "990201", gate_artifact="")
    (ledger / "990201.json").write_text(json.dumps({
        "run_id": "990201", "decision": "rejected", "gate_artifact": "",
        "perf_index": 1.043554161820279, "metrics": metrics}), encoding="utf-8")
    report, _, bad = scan(gates)
    assert bad == [], bad
    assert a11(report) == []


def test_an_unreplayable_accepted_row_is_disclosed_not_green(tmp_path):
    """One sample per side cannot support a median, so it is a WARN, not trust."""
    repo, ledger, gates = archive(tmp_path)
    write_envelope(repo)
    metrics, recorded = metrics_of()
    metrics["decode_b8"]["baseline"]["primary_tok_s_values"] = [
        metrics["decode_b8"]["baseline"]["primary_tok_s_values"][0]]
    add_accepted(ledger, gates, "990211", metrics=metrics, perf_index=recorded)
    report, _, bad = scan(gates)
    assert bad == [], bad
    assert [f["check"] for f in a11(report)] == ["A11-unverifiable"]
    assert "fewer than 2 usable" in a11(report)[0]["msg"]


def test_the_dispersion_half_is_advisory_on_the_real_archive():
    """The intact archive stays exit 0 / 0 errors, with 3 new WARNs and no more."""
    report, _, bad = scan(GATES)
    assert bad == []
    assert not a11(report, "ERROR")
    warned = a11(report, "WARN")
    cycles = [f["cycle"] for f in warned]
    accepted = {row["run_id"] for row in _accepted_rows()}
    # The three legacy disclosures must never disappear...
    assert {"042006", "081008", "172002"} <= set(cycles), cycles
    # ...and every WARN must belong to an accepted archive row.  Which later
    # accepted rows join them moves with each accept, so it is derived.
    assert set(cycles) <= accepted, cycles
    assert len(cycles) == len(set(cycles)), cycles
    assert all(f["check"] == "A11-accepted-within-null" for f in warned)
    # The honest limit travels with every one of them.
    assert all("NON-FINDING, not a certificate" in f["msg"] for f in warned)
    assert all("1.054" in f["msg"] for f in warned)
    assert ce.main([str(GATES), "--baseline", str(BASELINE)]) == 0


def test_the_cutover_promotes_only_rows_created_after_it(tmp_path, monkeypatch):
    """One labelled constant; created_at decides, and nothing older is touched."""
    repo, ledger, gates = archive(tmp_path)
    write_envelope(repo)
    metrics, recorded = metrics_of()
    add_accepted(ledger, gates, "990221", metrics=metrics, perf_index=recorded,
                 created_at="2026-11-30T04:33:04+0800")
    add_accepted(ledger, gates, "990231", metrics=metrics, perf_index=recorded,
                 created_at="2026-12-01T09:00:00+0800")
    assert ce.A11_ENFORCE_FROM is None, "the shipped default must be advisory-only"
    monkeypatch.setattr(ce, "A11_ENFORCE_FROM", "2026-12-01T00:00:00+0800")
    report, _, bad = scan(gates)
    assert [f["cycle"] for f in bad] == ["990231"], bad
    assert [f["check"] for f in bad] == ["A11-accepted-within-null"]
    assert "Enforced from A11_ENFORCE_FROM" in bad[0]["msg"]
    # A row with no created_at cannot be ordered against the cutover, so it is
    # never promoted: fail-open on a missing timestamp would be a new ERROR path.
    add_accepted(ledger, gates, "990235", metrics=metrics, perf_index=recorded,
                 created_at=None)
    report, _, bad = scan(gates)
    assert [(f["cycle"], f["level"]) for f in a11(report)] == [
        ("990221", "WARN"), ("990231", "ERROR"), ("990235", "WARN")]
    assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 1


def test_a_missing_envelope_is_warned_but_never_a_pass(tmp_path):
    """No recorded A/A envelope: the cut is skipped, the exact replay is not."""
    _, ledger, gates = archive(tmp_path)  # no summary.json written
    metrics, recorded = metrics_of()
    add_accepted(ledger, gates, "990241", metrics=metrics, perf_index=recorded)
    report, _, bad = scan(gates)
    assert bad == [], bad
    assert [f["check"] for f in a11(report)] == ["A11-envelope-missing"]
    assert "still enforced" in a11(report)[0]["msg"]
    assert a11(report)[0]["cycle"] == "-", "reported once, not once per row"
    # ... and a tampered row is still refused while the envelope is missing.
    metrics["decode_b1"]["candidate"]["primary_tok_s_values"] = [
        v * 1.10 for v in metrics["decode_b1"]["candidate"]["primary_tok_s_values"]]
    add_accepted(ledger, gates, "990251", metrics=metrics, perf_index=recorded)
    report, _, bad = scan(gates)
    assert [f["cycle"] for f in bad] == ["990251"], bad
    assert [f["check"] for f in bad] == ["A11-index-not-reproduced"]


def test_a_damaged_envelope_is_an_error_not_an_absence(tmp_path):
    """A corrupted calibration must not read as "no envelope recorded".

    It took the missing-file branch before (``except (OSError, ValueError):
    return None``), so one advisory WARN was emitted and the cycle PASSed while
    the dispersion guard was unreadable. The file exists, so it is a hard finding
    and main() must refuse the tree.
    """
    repo, ledger, gates = archive(tmp_path)
    damaged = (repo / "benchmarks" / "results" / "gates" / "aa_calibration"
               / "summary.json")
    damaged.parent.mkdir(parents=True, exist_ok=True)
    damaged.write_text('{"envelope": {"max": 1.029, ', encoding="utf-8")
    metrics, recorded = metrics_of()
    add_accepted(ledger, gates, "990291", metrics=metrics, perf_index=recorded)
    report, _, bad = scan(gates)
    assert [f["check"] for f in a11(report)] == ["A11-envelope-malformed"]
    assert a11(report)[0]["cycle"] == "-", "reported once, not once per row"
    assert a11(report)[0]["path"] == str(damaged), a11(report)[0]
    assert [(f["cycle"], f["check"]) for f in bad] == [
        ("-", "A11-envelope-malformed")], bad
    assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 1


def test_unusable_envelope_shapes_are_malformed_not_absent(tmp_path):
    """Every way ``max`` can fail to be a finite number lands in one place.

    The huge integer is the interesting one: ``math.isfinite`` coerces to float
    and raises ``OverflowError`` there, so a bare ``and`` let the damage escape
    as an exception instead of a labelled finding.
    """
    shapes = [
        '{"envelope": {"max": 1' + "0" * 400 + '}}',   # integer too big for a double
        '{"envelope": {"max": "1.029"}}',              # a string is not a number
        '{"envelope": {"max": null}}',
        '{"envelope": null}',
        "[]",
        '"1.029"',
    ]
    for i, body in enumerate(shapes):
        repo, ledger, gates = archive(tmp_path / f"shape{i}")
        damaged = (repo / "benchmarks" / "results" / "gates" / "aa_calibration"
                   / "summary.json")
        damaged.parent.mkdir(parents=True, exist_ok=True)
        damaged.write_text(body, encoding="utf-8")
        metrics, recorded = metrics_of()
        add_accepted(ledger, gates, "990292", metrics=metrics,
                     perf_index=recorded)
        report, _, bad = scan(gates)
        assert [f["check"] for f in a11(report)] == [
            "A11-envelope-malformed"], body
        assert [(f["cycle"], f["check"]) for f in bad] == [
            ("-", "A11-envelope-malformed")], body


def test_a_sub_unity_envelope_max_is_malformed_not_a_reference(tmp_path):
    """``max`` is a noise CEILING, so a value below parity cannot be one.

    It is the largest perf_index ever seen between two runs of the same commit.
    A calibration claiming -1.0 (or 0.5, or 0.0) is damaged, not
    conservative: before the ``>= 1.0`` half of the validity test it parsed as a
    perfectly good float, so the damaged file was accepted as the dispersion
    reference and every accepted row compared its CI against a number the
    arithmetic had already decided -- a silent fail-open in exactly the place
    that is supposed to catch noise.
    """
    for i, body in enumerate(['{"envelope": {"max": -1.0}}',
                              '{"envelope": {"max": 0.5}}',
                              '{"envelope": {"max": 0.0}}']):
        repo, ledger, gates = archive(tmp_path / f"low{i}")
        damaged = (repo / "benchmarks" / "results" / "gates" / "aa_calibration"
                   / "summary.json")
        damaged.parent.mkdir(parents=True, exist_ok=True)
        damaged.write_text(body, encoding="utf-8")
        metrics, recorded = metrics_of()
        add_accepted(ledger, gates, "990293", metrics=metrics,
                     perf_index=recorded)
        report, _, bad = scan(gates)
        assert [f["check"] for f in a11(report)] == [
            "A11-envelope-malformed"], body
        assert [(f["cycle"], f["check"]) for f in bad] == [
            ("-", "A11-envelope-malformed")], body
    # Positive control: ``min`` is legitimately below 1.0 (it is the slowest
    # same-commit draw, and a null that can only ever be faster is not a null),
    # so the new half must be applied to ``max`` alone.
    repo, ledger, gates = archive(tmp_path / "min")
    write_envelope(repo)
    assert ce._a11_envelope(str(repo)) == 1.0290213670611388
    damaged = (repo / "benchmarks" / "results" / "gates" / "aa_calibration"
               / "summary.json")
    damaged.write_text(json.dumps({"envelope": {"min": -1.0, "max": 1.029}}),
                       encoding="utf-8")
    assert ce._a11_envelope(str(repo)) == 1.029


def test_a_cycle_less_baseline_entry_cannot_baseline_a_whole_archive_finding(tmp_path):
    """The findings reported at cycle "-" are the ones that must never expire.

    A baseline silences a finding by key ``<cycle>:<check>``, and the freeze
    guard refuses an entry that postdates ``frozen_at`` -- but it compares the
    cycle part against ``frozen_at``; "-" is not a clock at all, so no entry
    can ever prove it old enough and it would be immortal -- "the A/A
    calibration is damaged" is precisely the class that has no expiry. The
    filter is a no-op against the shipped empty baseline, and a normal entry
    of the same clock still baselines as before (``235959`` here, an
    ``HHMMSS`` cycle against an ``HHMMSS`` freeze).
    """
    repo, ledger, gates = archive(tmp_path)
    damaged = (repo / "benchmarks" / "results" / "gates" / "aa_calibration"
               / "summary.json")
    damaged.parent.mkdir(parents=True, exist_ok=True)
    damaged.write_text('{"envelope": {"max": ', encoding="utf-8")
    metrics, recorded = metrics_of()
    add_accepted(ledger, gates, "235959", metrics=metrics, perf_index=recorded)
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"frozen_at": "235959",
                                    "known": ["-:A11-envelope-malformed",
                                              "235959:A11-index-not-reproduced"]}),
                        encoding="utf-8")
    known, frozen = ce.load_baseline(str(baseline))
    assert known == {"235959:A11-index-not-reproduced"}, known
    assert frozen == "235959"
    assert ce.main([str(gates), "--baseline", str(baseline)]) == 1


def test_the_report_is_byte_identical_across_runs(tmp_path):
    """Seeded per row, so the same archive yields the same bytes twice."""
    repo, ledger, gates = archive(tmp_path)
    write_envelope(repo)
    for cycle in ("990261", "990271", "990281"):
        metrics, recorded = metrics_of()
        add_accepted(ledger, gates, cycle, metrics=metrics, perf_index=recorded)
    first, second = scan(gates)[0], scan(gates)[0]
    assert a11(first) == a11(second)
    assert a11(first), "the fixture must actually produce findings"


# --- A12: an accepted row is bound to the artifact it cites -----------------
#
# A11 replays a row against itself: edit a stored sample AND rewrite perf_index
# to whatever the edited medians now produce, and the forgery reproduces its own
# number exactly. The ``gate_artifact`` the row itself names is the only
# in-archive witness of what the gate measured, so A12 re-reads it and compares
# leaf for leaf -- one more existing document per accepted row, no threshold.
#
# Honest limit, and it is a COVERAGE limit, not a tolerance one: only 1 of the 8
# accepted rows in this archive names a witness that still exists in the tree
# (172002); the seven legacy v001-v007 rows declare no gate_artifact at all, so
# A12 buys COHERENCE between two in-archive documents, never provenance. A
# forger who edits the row and its artifact together -- or who simply re-runs the
# gate on a different tree -- is untouched by it, and nothing hashes the artifact.

def a12(report, level=None):
    return [f for f in report if f["check"].startswith("A12-")
            and (level is None or f["level"] == level)]


def real_artifact(cycle="172002"):
    """The one cited comparison record that survives in this archive."""
    return json.loads((ROOT / "benchmarks" / "results" / "gates" / cycle
                       / "comparison.json").read_text(encoding="utf-8"))


def bind_cycle(ledger, gates, cycle, art, **row_over):
    """Write a cited artifact plus the row record_ledger.py would copy from it."""
    art = json.loads(json.dumps(art))          # deep copy: tamper one, not both
    gate = gates / cycle
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "comparison.json").write_text(json.dumps(art), encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps({"passed": 1}), encoding="utf-8")
    write_cert(gate)
    row = {
        "run_id": cycle, "decision": "accepted",
        "gate_artifact": f"benchmarks/results/gates/{cycle}/comparison.json",
        "kind": art["kind"], "config": art["config"], "rounds": art["rounds"],
        "metrics": art["metrics"], "failure_reasons": art["failure_reasons"],
        "candidate": art["candidate"], "baseline": art["baseline"],
        "provenance": art["provenance"], "perf_index": art["perf_index"],
        "model": {"path": art["model"], "sha256": art["model_sha256"]},
        "accuracy": {k: art["accuracy"][k]
                     for k in ("passed", "exact", "total", "token_agreement")},
        "gates": {"G3_performance": art["passed"]},
    }
    row.update(row_over)
    (ledger / f"{cycle}.json").write_text(json.dumps(row), encoding="utf-8")
    return row, art


def test_a_coherent_forgery_is_caught_by_the_artifact_it_cites(tmp_path):
    """A11's blind spot: the row still reproduces its own rewritten index.

    One stored sample is scaled by 1.10 and perf_index is rewritten to exactly
    what the edited medians replay to, so A11 -- which only compares the row with
    itself -- has nothing to say; the untouched artifact still holds the truth.
    """
    _, ledger, gates = archive(tmp_path)
    row, art = bind_cycle(ledger, gates, "090301", real_artifact())
    vals = row["metrics"]["decode_b8"]["candidate"]["primary_tok_s_values"]
    vals[3] = vals[3] * 1.10
    _, replayed = ce._a11_replay(row["metrics"])
    assert replayed != art["perf_index"], "the fixture must actually move the index"
    row["perf_index"] = replayed
    (ledger / "090301.json").write_text(json.dumps(row), encoding="utf-8")
    report, _, bad = scan(gates)
    assert a11(report, "ERROR") == [], "A11 is self-consistent by construction"
    assert [f["check"] for f in bad] == ["A12-row-vs-artifact"], bad
    assert "metrics.decode_b8.candidate.primary_tok_s_values" in bad[0]["msg"]
    assert repr(replayed) in bad[0]["msg"] and repr(art["perf_index"]) in bad[0]["msg"]
    assert bad[0]["path"].endswith("090301.json")
    assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 1


def test_editing_only_the_cited_artifact_is_an_error(tmp_path):
    """The symmetric direction: the row is pristine, its witness was rewritten."""
    _, ledger, gates = archive(tmp_path)
    row, art = bind_cycle(ledger, gates, "090311", real_artifact())
    art["perf_index"] = 1.0772402106488101   # the artifact alone is rewritten
    (gates / "090311" / "comparison.json").write_text(json.dumps(art),
                                                      encoding="utf-8")
    report, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A12-row-vs-artifact"], bad
    assert bad[0]["msg"].startswith(
        "this accepted row and the artifact it cites")
    assert f"perf_index: row {row['perf_index']!r} vs artifact 1.0772402106488101" \
        in bad[0]["msg"], bad[0]["msg"]
    assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 1


def test_an_emptied_artifact_cannot_silence_the_binding(tmp_path):
    """A10 proves the path resolves; {} and [] must not turn that into a pass."""
    _, ledger, gates = archive(tmp_path)
    bind_cycle(ledger, gates, "090321", real_artifact())
    for cycle, payload in (("090322", "{}"), ("090323", "[]")):
        # The row is a copy of 172002's projection; only its witness is emptied.
        bind_cycle(ledger, gates, cycle, real_artifact())
        (gates / cycle / "comparison.json").write_text(payload, encoding="utf-8")
    report, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A12-artifact-unreadable"] * 2, bad
    assert sorted(f["cycle"] for f in bad) == ["090322", "090323"]
    assert all("not a comparison record" in f["msg"] for f in bad)
    # 090321 is intact and still binds, so the check is not simply refusing all.
    assert not [f for f in report if f["cycle"] == "090321"]
    assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 1


def test_a_truncated_witness_reports_both_counts(tmp_path):
    """Different shape inside the subtree: say what each side holds."""
    _, ledger, gates = archive(tmp_path)
    row, art = bind_cycle(ledger, gates, "090331", real_artifact())
    art["metrics"]["decode_b8"]["candidate"]["primary_tok_s_values"].pop()
    (gates / "090331" / "comparison.json").write_text(json.dumps(art),
                                                      encoding="utf-8")
    _, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A12-row-vs-artifact"], bad
    assert "metrics.decode_b8.candidate.primary_tok_s_values: row has 8 " \
           "entries, artifact has 7" in bad[0]["msg"], bad[0]["msg"]


def test_a_stale_witness_from_another_cycle_is_an_error(tmp_path):
    """A foreign comparison record copied into the cited path cannot witness."""
    _, ledger, gates = archive(tmp_path)
    bind_cycle(ledger, gates, "090341", real_artifact())
    other = json.loads((ROOT / "benchmarks" / "results" / "gates" / "120804"
                        / "comparison.json").read_text(encoding="utf-8"))
    (gates / "090341" / "comparison.json").write_text(json.dumps(other),
                                                      encoding="utf-8")
    _, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A12-row-vs-artifact"], bad
    assert "baseline.sha" in bad[0]["msg"], bad[0]["msg"]


def test_a_faithful_row_binds_with_no_finding_and_the_report_is_stable(tmp_path):
    """The false-positive guard: a verbatim copy must stay silent, twice."""
    _, ledger, gates = archive(tmp_path)
    bind_cycle(ledger, gates, "090351", real_artifact())
    first, second = scan(gates)[0], scan(gates)[0]
    assert a12(first) == [] and a12(second) == []
    assert first == second, "the report must be byte-identical across runs"
    assert not [f for f in first if f["level"] == "ERROR"], first
    assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 0


def test_perf_index_agrees_at_a11s_band(tmp_path):
    """1e-10 relative is inside A11's 1e-9; 1e-6 is not."""
    _, ledger, gates = archive(tmp_path)
    _, art = bind_cycle(ledger, gates, "090361", real_artifact())
    base = art["perf_index"]
    art["perf_index"] = base * (1.0 + 1e-10)
    (gates / "090361" / "comparison.json").write_text(json.dumps(art),
                                                      encoding="utf-8")
    report, _, bad = scan(gates)
    assert a12(report) == [], "1e-10 relative is A11's own replay slack"
    _, art = bind_cycle(ledger, gates, "090362", real_artifact())
    art["perf_index"] = base * (1.0 + 1e-6)
    (gates / "090362" / "comparison.json").write_text(json.dumps(art),
                                                      encoding="utf-8")
    report, _, bad = scan(gates)
    assert [f["cycle"] for f in bad] == ["090362"], bad
    assert [f["check"] for f in bad] == ["A12-row-vs-artifact"]


def test_stored_samples_agree_at_1e_12(tmp_path):
    """Samples are a copy, so the band is a thousand times tighter than A11's."""
    _, ledger, gates = archive(tmp_path)
    _, art = bind_cycle(ledger, gates, "090371", real_artifact())
    vals = art["metrics"]["decode_b1"]["baseline"]["primary_tok_s_values"]
    vals[0] = vals[0] * (1.0 + 1e-13)
    (gates / "090371" / "comparison.json").write_text(json.dumps(art),
                                                      encoding="utf-8")
    report, _, bad = scan(gates)
    assert a12(report) == [], "a JSON round-trip ulp must not fail a row"
    _, art = bind_cycle(ledger, gates, "090372", real_artifact())
    vals = art["metrics"]["decode_b1"]["baseline"]["primary_tok_s_values"]
    vals[0] = vals[0] * (1.0 + 1e-5)
    (gates / "090372" / "comparison.json").write_text(json.dumps(art),
                                                      encoding="utf-8")
    report, _, bad = scan(gates)
    assert [f["cycle"] for f in bad] == ["090372"], bad
    assert [f["check"] for f in bad] == ["A12-row-vs-artifact"], bad


def test_a12_does_not_steal_a10s_jurisdiction(tmp_path):
    """Every citation defect stays A10's, exactly once, with no A12 echo."""
    _, ledger, gates = archive(tmp_path)
    # (a) an accepted row that names no artifact at all (the 7 legacy rows)
    add_cycle(ledger, gates, "090381", gate_artifact="", decision="accepted")
    # (b) a citation outside the archive that is gone
    add_cycle(ledger, gates, "090382",
              gate_artifact="/tmp/gate090382/comparison.json", decision="accepted")
    # (c) an in-archive citation whose file was erased
    add_cycle(ledger, gates, "090383",
              gate_artifact="benchmarks/results/gates/090383/comparison.json",
              decision="accepted")
    shutil.rmtree(gates / "090383")
    report, _, bad = scan(gates)
    assert a12(report) == [], "A12 must stay out of A10's three cases"
    assert sorted(f["check"] for f in bad) == [
        "A10-artifact-missing", "A10-artifact-outside"], bad
    assert sorted(f["cycle"] for f in bad) == ["090382", "090383"]
    # (d) a rejected row multiplies nothing and is not bound
    _, art = bind_cycle(ledger, gates, "090384", real_artifact())
    art["perf_index"] = 1.0772402106488101
    (gates / "090384" / "comparison.json").write_text(json.dumps(art),
                                                      encoding="utf-8")
    row = json.loads((ledger / "090384.json").read_text(encoding="utf-8"))
    row["decision"] = "rejected"
    (ledger / "090384.json").write_text(json.dumps(row), encoding="utf-8")
    report, _, bad = scan(gates)
    assert a12(report) == [], "a rejected row is out of scope"


def test_the_real_archive_binds_its_one_cited_row():
    """Exactly one accepted row has an in-archive witness, and it agrees."""
    report, scanned, bad = scan(GATES)
    assert scanned >= 40
    counts = []
    ce.check_ledger_bind(report, [str(GATES)], counts)
    assert counts == [len(_bindable(_accepted_rows())), 0, 0], counts
    assert a12(report) == []
    assert ce.main([str(GATES), "--baseline", str(BASELINE)]) == 0


def test_coverage_is_one_of_eight_accepted_rows():
    """The limitation, asserted against the archive rather than promised.

    A12 buys coherence between two documents, not provenance: seven of the eight
    accepted rows are legacy v001-v007 with no gate_artifact to bind, so their
    contribution to the chain stays unwitnessed whatever this check does.
    """
    accepted = _accepted_rows()
    bindable = _bindable(accepted)
    uncited = [r["run_id"] for r in accepted
               if not (isinstance(r.get("gate_artifact"), str)
                       and r["gate_artifact"].strip())]
    # The count is derived (the archive grows), the *shape* is not: every cited
    # row must still resolve, the row this test was written for must still be
    # one of them, and the uncited legacy rows must still outnumber them -- a
    # fully bindable archive would make A12 look like provenance it does not buy.
    assert len(bindable) == len(accepted) - len(uncited), (bindable, uncited)
    assert "172002" in bindable, bindable
    assert len(uncited) >= 7, uncited
    assert len(bindable) < len(accepted), "A12 must stay partial coverage"


def test_the_bind_line_reports_the_real_archive(capsys):
    """The count is printed, so a shrinking coverage cannot go unnoticed."""
    rc = ce.main([str(GATES), "--baseline", str(BASELINE)])
    out = capsys.readouterr().out
    assert rc == 0
    expected = len(_bindable(_accepted_rows()))
    assert (f"bind: {expected} accepted row(s) re-read against their cited artifact, "
            "0 disagreement(s), 0 unreadable") in out, out


# --- A13: an accepted row is bound to the bundle it was frozen into ---------
#
# A12 binds a row to the artifact the row CITES, and only one of the eight
# accepted rows cites one that survives. All eight were also frozen into
# ``benchmarks/results/versions/vNNN/`` by the publish chain, and nothing re-read
# the result: version_snapshot.py:423 copies the row to ``ledger.jsonl`` with
# ``shutil.copyfile``, and :370-399 copies nine scalars plus the three case
# triples into ``manifest.json``. A one-byte edit to either document therefore
# leaves every other check green -- and because the ledger and the version slots
# are both append-only (record_ledger.py:66-68, version_snapshot.py:403-406),
# such an edit can never be repaired, only multiplied into every later cumulative
# reading.
#
# Honest limit, and it is a COVERAGE limit: A13 buys COHERENCE between two
# in-archive documents, never provenance. A row and its frozen copy rewritten
# together pass, nothing hashes a bundle payload, and the model sha256 is
# invisible except through the byte arm.

BUNDLE_RUN = "172002"
BUNDLE_VERSION = "v008"


def a13(report, level=None):
    return [f for f in report if f["check"].startswith("A13-")
            and (level is None or f["level"] == level)]


def bundle_archive(tmp_path):
    """A mini checkout: one accepted row, the artifact it cites, its frozen bundle.

    Assembled from the real 172002 cycle rather than hand-written, so the fixture
    is the writer's own output shape and cannot drift from it.
    """
    repo, ledger, gates = archive(tmp_path)
    src = ROOT / "benchmarks"
    versions = repo / "benchmarks" / "results" / "versions"
    versions.mkdir(parents=True)
    shutil.copytree(src / "results" / "gates" / BUNDLE_RUN, gates / BUNDLE_RUN)
    shutil.copytree(src / "results" / "versions" / BUNDLE_VERSION,
                    versions / BUNDLE_VERSION)
    shutil.copyfile(src / "ledger" / f"{BUNDLE_RUN}.json",
                    ledger / f"{BUNDLE_RUN}.json")
    return ledger, gates, versions / BUNDLE_VERSION


def edit_json(path, fn):
    doc = json.loads(path.read_text(encoding="utf-8"))
    fn(doc)
    path.write_text(json.dumps(doc), encoding="utf-8")


def frozen_perf_index():
    return json.loads((ROOT / "benchmarks" / "results" / "versions"
                       / BUNDLE_VERSION / "manifest.json")
                      .read_text(encoding="utf-8"))["perf_index"]


def test_a_bundle_that_still_matches_its_row_is_a_pass(tmp_path):
    """T1 guard: the binding must be silent on the state the writer produced."""
    _, gates, _ = bundle_archive(tmp_path)
    report, _, bad = scan(gates)
    assert bad == [], [f["check"] for f in bad]
    assert a13(report) == [], a13(report)
    counts = []
    ce.check_ledger_bundles([], [str(gates)], counts)
    assert counts == [1, 0, 0, 0], counts
    assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 0


def test_moving_the_manifests_index_by_a_thousandth_names_both_values(tmp_path):
    """T2: the copied scalar no other check reads."""
    _, gates, bundle = bundle_archive(tmp_path)
    want = frozen_perf_index()
    edit_json(bundle / "manifest.json",
              lambda m: m.__setitem__("perf_index", m["perf_index"] * 1.001))
    report, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A13-bundle-drift"], bad
    assert "perf_index" in bad[0]["msg"]
    assert repr(want * 1.001) in bad[0]["msg"], bad[0]["msg"]
    assert repr(want) in bad[0]["msg"], bad[0]["msg"]
    assert a11(report, "ERROR") == [], "the row itself is untouched"
    assert bad[0]["path"].endswith(f"{BUNDLE_RUN}.json")
    assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 1


def test_sha_prefix_drift_is_caught_in_both_directions(tmp_path):
    """T3: the bundle's copy of the row's sha, and the row's copy of its own.

    The prefix is compared as make_dashboard._short_sha wrote it
    (``(sha or '')[:8] or '—'``), so the first eight characters are the field;
    moving either side must name both prefixes.
    """
    _, gates, bundle = bundle_archive(tmp_path)
    edit_json(bundle / "manifest.json",
              lambda m: m.__setitem__("candidate_sha", "deadbeef"))
    report, _, bad = scan(gates)
    # A21 restates the same sha in the board's headline block, so it speaks too.
    assert [f["check"] for f in bad] == ["A13-bundle-drift", "A21-kpi-drift"], bad
    assert "candidate_sha" in bad[0]["msg"]
    assert "deadbeef" in bad[0]["msg"] and "28873c66" in bad[0]["msg"], bad[0]["msg"]
    assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 1

    # The other direction, made hard: the row AND the artifact it cites are
    # rewritten together (so A12 has nothing to say), and the frozen byte copy is
    # regenerated to match -- only the bundle still remembers the old prefix.
    _, ledger, gates = archive(tmp_path / "rowside")
    versions = tmp_path / "rowside" / "repo" / "benchmarks" / "results" / "versions"
    versions.mkdir(parents=True)
    src = ROOT / "benchmarks"
    gates.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src / "results" / "gates" / BUNDLE_RUN, gates / BUNDLE_RUN)
    shutil.copytree(src / "results" / "versions" / BUNDLE_VERSION,
                    versions / BUNDLE_VERSION)
    shutil.copyfile(src / "ledger" / f"{BUNDLE_RUN}.json",
                    ledger / f"{BUNDLE_RUN}.json")
    new_sha = "abcdef1234567890abcdef1234567890abcdef12"
    row = json.loads((ledger / f"{BUNDLE_RUN}.json").read_text(encoding="utf-8"))
    row["candidate"]["sha"] = new_sha
    blob = json.dumps(row).encode("utf-8")
    (ledger / f"{BUNDLE_RUN}.json").write_bytes(blob)
    (versions / BUNDLE_VERSION / "ledger.jsonl").write_bytes(blob)
    art = json.loads((gates / BUNDLE_RUN / "comparison.json")
                     .read_text(encoding="utf-8"))
    art["candidate"]["sha"] = new_sha
    (gates / BUNDLE_RUN / "comparison.json").write_text(json.dumps(art),
                                                       encoding="utf-8")
    report, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A13-bundle-drift"], bad
    assert a12(report) == [], "the artifact was rewritten with the row, by design"
    assert "abcdef12" in bad[0]["msg"] and "28873c66" in bad[0]["msg"], bad[0]["msg"]


def test_one_extra_byte_in_the_frozen_copy_is_a_drift(tmp_path):
    """T4: ledger.jsonl is a byte copy, so re-serialization is not an excuse."""
    _, gates, bundle = bundle_archive(tmp_path)
    before, _, _ = scan(gates)
    assert a11(before, "ERROR") == []
    lpath = bundle / "ledger.jsonl"
    lpath.write_bytes(lpath.read_bytes() + b" ")
    report, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A13-ledger-bytes"], bad
    assert a11(report, "ERROR") == [], "A11 reads the row, which was not touched"
    assert a12(report) == [], "the cited artifact was not touched"
    assert BUNDLE_RUN in bad[0]["msg"]
    assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 1


def test_a_last_digit_in_metrics_csv_and_a_nudge_in_the_manifest(tmp_path):
    """T5: the payload is cross-checked against the manifest beside it."""
    _, gates, bundle = bundle_archive(tmp_path)
    cpath = bundle / "metrics.csv"
    text = cpath.read_text(encoding="utf-8")
    assert "decode_b1,B1 decode,tok/s,16.1424,16.2315,1.0055" in text, text
    cpath.write_text(text.replace("16.1424,16.2315", "16.1424,16.2314"),
                     encoding="utf-8")
    report, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A13-csv-drift"], bad
    assert "decode_b1.candidate" in bad[0]["msg"], bad[0]["msg"]
    assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 1

    # The mirror image: the manifest is nudged past the 4dp resolution the CSV is
    # written at, while the CSV is left exactly as the writer wrote it.
    _, gates, bundle = bundle_archive(tmp_path / "manifestside")
    edit_json(bundle / "manifest.json",
              lambda m: m["cases"]["decode_b1"].__setitem__(
                  "ratio", m["cases"]["decode_b1"]["ratio"] + 1e-9))
    report, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A13-bundle-drift"], bad
    assert "cases.decode_b1.ratio" in bad[0]["msg"], bad[0]["msg"]
    assert [f["check"] for f in bad if "csv" in f["check"]] == [], \
        "1e-9 is inside the writer's own 4dp rounding, so the CSV still agrees"


def test_disjoint_from_the_checks_that_own_missing_and_orphan_slots(tmp_path):
    """T6: both directions of the boundary, asserted rather than promised.

    A bundle whose run_id no accepted row claims, and an accepted row with no
    bundle at all, are ``check_release_state.py``'s (:201 `len(bundles) ==
    accepted`, :209-222 ``a bundle whose run_id is not an accepted cycle`` and
    ``no manifest for accepted cycle``). A13 must count them and stay silent, or
    one defect would be reported under two ids.
    """
    _, gates, bundle = bundle_archive(tmp_path)
    versions = bundle.parent
    shutil.copytree(bundle, versions / "v099")
    edit_json(versions / "v099" / "manifest.json",
              lambda m: (m.__setitem__("version", "v099"),
                         m.__setitem__("run_id", "090999")))
    report, _, bad = scan(gates)
    assert a13(report) == [], "an orphan bundle belongs to check_release_state"
    # v099's board still prints the version it was built at ('8 / 76'), so A21
    # names the rename; A13 is what must stay silent here.
    assert [f["check"] for f in bad] == ["A21-kpi-drift"], bad

    # The other direction: the slot is gone, the row is still accepted.
    shutil.rmtree(bundle)
    report, _, bad = scan(gates)
    assert a13(report) == [], "a missing slot is check_release_state.py:201's"
    assert [f["check"] for f in bad if f["check"] != "A21-kpi-drift"] == [], bad
    counts = []
    ce.check_ledger_bundles([], [str(gates)], counts)
    assert counts == [0, 0, 0, 1], counts


def test_an_emptied_bundle_witness_fails_closed(tmp_path):
    """T7: deleting a witness is how a forger silences a comparison."""
    cases = [
        ("empty-object", lambda b: (b / "manifest.json").write_text("{}", encoding="utf-8"),
         "A13-bundle-unreadable"),
        ("empty-list", lambda b: (b / "manifest.json").write_text("[]", encoding="utf-8"),
         "A13-bundle-unreadable"),
        ("not-json", lambda b: (b / "manifest.json").write_text("{oops", encoding="utf-8"),
         "A13-bundle-unreadable"),
        ("empty-bytes", lambda b: (b / "ledger.jsonl").write_bytes(b""),
         "A13-bundle-unreadable"),
        ("not-an-object", lambda b: (b / "ledger.jsonl").write_text("[]", encoding="utf-8"),
         "A13-bundle-unreadable"),
        ("deleted", lambda b: (b / "ledger.jsonl").unlink(), "A13-bundle-unreadable"),
        ("version-mismatch", lambda b: edit_json(
            b / "manifest.json", lambda m: m.__setitem__("version", "v007")),
         "A13-bundle-layout"),
    ]
    for name, mutate, expected in cases:
        _, gates, bundle = bundle_archive(tmp_path / name)
        mutate(bundle)
        report, _, bad = scan(gates)
        # A21 may restate the version the board was built at alongside the A13
        # finding; the point is that the named arm speaks, not that it is alone.
        # When the witness itself is emptied A21 has nothing to bind against, so
        # its block is *unreadable* rather than *drifting* -- a more accurate
        # second voice, not a second cause.
        checks = [f["check"] for f in bad]
        assert set(checks) <= {expected, "A21-kpi-drift", "A21-kpi-unreadable"}, \
            (name, checks)
        assert expected in checks, (name, checks)
        assert bad[checks.index(expected)]["level"] == "ERROR"
        assert a13(report) != []
        assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 1


def test_the_bundle_line_reports_the_real_archive(capsys):
    """The count is printed, so a shrinking coverage cannot go unnoticed."""
    rc = ce.main([str(GATES), "--baseline", str(BASELINE)])
    out = capsys.readouterr().out
    assert rc == 0
    bundles = len(list(VERSIONS.glob("v*/manifest.json")))
    assert (f"bundle: {bundles} accepted row(s) re-read against their frozen bundle, "
            "0 disagreement(s), 0 unreadable, 0 missing") in out, out


# --- A14: the cited artifact must belong to the cycle the row names ---------
#
# record_ledger.py stamps ``run_id`` from argv (:322) and copies the comparison
# verbatim, writing ``gate_artifact: str(args.comparison)`` (:341).  Nothing
# relates the two, and no reader could: A10 only resolves the path, A12 compares
# a row with the artifact it cites (so a row *copied from* a foreign artifact
# agrees by construction), A11 replays the row against itself, and A13 joins the
# bundle by a manifest run_id that was itself written from the row.  A row
# mis-filed from another cycle's measurement therefore passes every arm, and
# because the ledger is append-only and the row is frozen into versions/vNNN, the
# substitution can never be repaired afterwards -- only multiplied.
#
# The witness is the citation's own directory plus the cited record's ``cycle``,
# both written anyway (comparison.json currently carries no ``cycle``, so the
# path is the arm that fires on the real archive).

def identity(report):
    return [f for f in report if f["check"].startswith("A14-")]


def test_a_row_citing_another_cycles_artifact_is_an_error(tmp_path):
    """The substitution record_ledger.py allowed: 090372's row, 090371's number.

    The artifact is real (the archive's own 172002 comparison, copied under a
    throw-away dir), the row is exactly the row record_ledger.py projects from
    it, and only the stamped run_id differs -- so every other arm stays green
    and the row is the shape a mis-invoked ``--comparison`` produces.
    """
    _, ledger, gates = archive(tmp_path)
    bind_cycle(ledger, gates, "090371", real_artifact(), run_id="090372")
    report, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A14-row-cites-another-cycle"], bad
    assert bad[0]["cycle"] == "090372"
    assert "090371" in bad[0]["msg"]
    assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 1


def test_a_cited_record_whose_cycle_contradicts_its_directory_is_an_error(tmp_path):
    """The second arm: the directory is right and the record disagrees."""
    _, ledger, gates = archive(tmp_path)
    art = real_artifact()
    art["cycle"] = "090373"
    bind_cycle(ledger, gates, "090371", art)
    report, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A14-row-cites-another-cycle"], bad
    assert "090373" in bad[0]["msg"]


def test_a_rejected_row_is_advisory_not_fatal(tmp_path):
    """A rejected row's number multiplies nothing, so it warns (A10's split)."""
    _, ledger, gates = archive(tmp_path)
    bind_cycle(ledger, gates, "090371", real_artifact(),
               run_id="090372", decision="rejected")
    report, _, bad = scan(gates)
    assert bad == [], bad
    assert [f["check"] for f in identity(report)] == ["A14-row-cites-another-cycle"]
    assert identity(report)[0]["level"] == "WARN"
    assert ce.main([str(gates), "--baseline", str(BASELINE)]) == 0


def test_a_faithful_row_carries_no_identity_finding(tmp_path):
    """Green guard: the shape record_ledger.py writes on a correct invocation."""
    _, ledger, gates = archive(tmp_path)
    bind_cycle(ledger, gates, "090371", real_artifact())
    report, _, bad = scan(gates)
    assert bad == [], bad
    assert identity(report) == []


def test_the_identity_line_reports_the_real_archive(capsys):
    """The coverage is printed, and it is not the one accepted row A12 binds.

    The count itself is *derived* from the live archive, so pinning it turned
    this test red on every append: it read 103 rows until cycle 161911 added
    ``benchmarks/results/gates/161911``, which is a drift in the test, not in
    the arm.  Assert the shape (a coverage count, strictly more than the single
    row A12 binds, and zero mismatches) instead of the number.
    """
    rc = ce.main([str(GATES), "--baseline", str(BASELINE)])
    out = capsys.readouterr().out
    assert rc == 0
    match = re.search(
        r"identity: (\d+) cited row\(s\) checked against their own cycle, "
        r"(\d+) mismatch\(es\)",
        out,
    )
    assert match is not None, out
    assert int(match.group(1)) > 1, out
    assert int(match.group(2)) == 0, out


def test_the_artifacts_own_verdict_is_bound_not_just_its_accuracy_block(tmp_path):
    """Only the comparison record's top-level ``passed`` moves; the row does not.

    ``record_ledger.py:331`` derives ``G3_performance`` from
    ``comparison["passed"]`` and copies it into the row's ``gates``, so a row
    that cites an artifact whose verdict is False is claiming a rejected gate as
    accepted. A12 compared only the nested ``accuracy`` block, so flipping the
    top-level verdict alone left the row green.
    """
    _, ledger, gates = archive(tmp_path)
    row, art = bind_cycle(ledger, gates, "090371", real_artifact())
    assert art["passed"] is True and row["gates"]["G3_performance"] is True
    report, _, bad = scan(gates)
    assert a12(report) == [], "the faithful pair must stay silent"
    art["passed"] = False          # the artifact's verdict, and nothing else
    (gates / "090371" / "comparison.json").write_text(json.dumps(art),
                                                      encoding="utf-8")
    report, _, bad = scan(gates)
    assert [f["check"] for f in bad] == ["A12-row-vs-artifact"], bad
    assert "gate_passed: row True vs artifact False" in bad[0]["msg"], bad[0]["msg"]
    assert bad[0]["level"] == "ERROR"


def test_a_dangling_symlink_envelope_is_damage_not_an_absence(tmp_path):
    """A probed path that has a dirent but cannot be opened is damaged, not gone.

    ``os.path.exists`` is False through a dangling symlink and ``open`` raises
    FileNotFoundError, so ``_a11_envelope`` took the ABSENT branch: one advisory
    A11-envelope-missing WARN and the run still printed RESULT: PASS, exit 0,
    while the A/A dispersion guard was unreadable. Measured in a /tmp copy with
    the archive's own summary.json replaced by a dangling symlink: before
    ``ERRORS: 0 ... RESULT: PASS``, after ``ERRORS: 1 (1 new) ... RESULT: FAIL``.
    """
    repo, ledger, gates = archive(tmp_path)
    damaged = (repo / "benchmarks" / "results" / "gates" / "aa_calibration"
               / "summary.json")
    damaged.parent.mkdir(parents=True, exist_ok=True)
    damaged.symlink_to(damaged.parent / "summary.json.not-here")
    assert not damaged.exists() and damaged.is_symlink()
    assert ce._a11_envelope(str(repo)) is ce.A11_MALFORMED
    metrics, recorded = metrics_of()
    add_accepted(ledger, gates, "990295", metrics=metrics, perf_index=recorded)
    report, _, bad = scan(gates)
    assert [f["check"] for f in a11(report)] == ["A11-envelope-malformed"]
    assert [(f["cycle"], f["check"]) for f in bad] == [
        ("-", "A11-envelope-malformed")], bad
