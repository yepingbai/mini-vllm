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
    # A11 also speaks here: an accepted row with no metrics block multiplies the
    # chain and cannot be replayed, so it is disclosed as unverifiable rather
    # than left silently green (see test_an_unreplayable_row_is_unverifiable).
    assert checks(report, "WARN") == ["A10-artifact-undeclared", "A11-unverifiable"]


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


def add_accepted(ledger, gates, cycle, *, metrics=None, perf_index=1.0,
                 created_at="2026-11-30T00:00:00+0800"):
    gate = gates / cycle
    gate.mkdir()
    (gate / "no_gate.json").write_text(
        json.dumps(dict(RECORD, cycle=cycle)), encoding="utf-8")
    (gate / "pytest.json").write_text(
        json.dumps({"passed": 10, "summary": "10 passed"}), encoding="utf-8")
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
    assert sorted(f["cycle"] for f in warned) == ["042006", "081008", "172002"]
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
    assert counts == [1, 0, 0], counts
    assert a12(report) == []
    assert ce.main([str(GATES), "--baseline", str(BASELINE)]) == 0


def test_coverage_is_one_of_eight_accepted_rows():
    """The limitation, asserted against the archive rather than promised.

    A12 buys coherence between two documents, not provenance: seven of the eight
    accepted rows are legacy v001-v007 with no gate_artifact to bind, so their
    contribution to the chain stays unwitnessed whatever this check does.
    """
    rows = [json.loads(p.read_text(encoding="utf-8"))
            for p in sorted((ROOT / "benchmarks" / "ledger").glob("*.json"))]
    accepted = [r for r in rows if r.get("decision") == "accepted"]
    bindable = [r["run_id"] for r in accepted
                if isinstance(r.get("gate_artifact"), str)
                and r["gate_artifact"].strip()
                and (ROOT / r["gate_artifact"]).exists()]
    assert len(accepted) == 8
    assert bindable == ["172002"], bindable
    assert len(accepted) - len(bindable) == 7, "v001-v007 have nothing to bind"


def test_the_bind_line_reports_the_real_archive(capsys):
    """The count is printed, so a shrinking coverage cannot go unnoticed."""
    rc = ce.main([str(GATES), "--baseline", str(BASELINE)])
    out = capsys.readouterr().out
    assert rc == 0
    assert ("bind: 1 accepted row(s) re-read against their cited artifact, "
            "0 disagreement(s), 0 unreadable") in out, out
