"""Tests for scripts/check_evidence.py (no network, no subprocess)."""
import importlib.util
import json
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


def make_gate(root, cycle, reason, *, perf_index=1.0, decision="rejected",
              passed=False, delta=-13, per_step=-364, pytest_passed=10,
              pytest_summary="10 passed", result="10 passed",
              index_range=None, ratios=None, pytest_extra=None):
    d = {
        "cycle": cycle,
        "kind": "no_gate",
        "reason": reason,
        "decision": decision,
        "perf_index": perf_index,
        "changed_files": ["mini_vllm/foo.py"],
        "timed_path_untouched": True,
        "timed_path_proof": {"hot_path_files_changed": []},
        "test_suite": {"result": result},
        "ceiling_measurements": {"dispatch_count_per_layer": {
            "delta": delta, "per_step": per_step}},
        "passed": passed,
    }
    if index_range is not None:
        d["ceiling_measurements"]["perf_index_range"] = index_range
    if ratios is not None:
        d["ceiling_measurements"]["ratios"] = ratios
    # A16: a record that claims the bar also carries the accuracy square a
    # ``run_gate.py --accuracy`` round writes.  Defaulted here, not in the
    # validator, so these fixtures keep describing a real gate round; the A16
    # tests below build their own broken squares with make_gate_record.
    d["candidate"] = {"sha": "a" * 40, "dirty": False}
    if decision == "passed" and d.get("gate_invoked") is not False:
        d["accuracy"] = {"passed": True, "exact": 12, "total": 12,
                         "token_agreement": 1.0, "git_commit": "a" * 40,
                         "git_dirty": False}
    else:
        d["accuracy"] = None
    gate = root / cycle
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(json.dumps(d), encoding="utf-8")
    if pytest_passed is not None:
        payload = {"passed": pytest_passed, "summary": pytest_summary}
        if pytest_extra:
            payload.update(pytest_extra)
        (gate / "pytest.json").write_text(json.dumps(payload), encoding="utf-8")
    return gate


def scan(path):
    report, scanned, _, _, _, bad = ce.run([str(path)], baseline=str(BASELINE))
    return report, scanned, bad


def errors(report):
    return [f for f in report if f["level"] == "ERROR"]


def test_repo_gate_dirs_pass():
    report, scanned, bad = scan(GATES)
    assert scanned >= 40
    assert bad == []
    assert all(f["cycle"] == "192001" for f in errors(report))


def test_repo_gate_dirs_exit_zero(capsys):
    assert ce.main([str(GATES), "--baseline", str(BASELINE)]) == 0
    assert "RESULT: PASS" in capsys.readouterr().out


def test_dispatch_count_contradiction_fails(tmp_path):
    gate = make_gate(tmp_path, "990001",
                     "merged the calls (14 fewer dispatches per layer, 392/step), "
                     "bit-exact and sub-bar.",
                     perf_index=1.0, index_range=[1.019, 1.026])
    report, _, bad = scan(gate.parent)
    checks = {f["check"] for f in bad}
    assert checks == {"D1-delta", "D1-per_step"}, checks
    assert all(f["path"].endswith("no_gate.json") for f in bad)


def test_prose_perf_index_contradiction_fails(tmp_path):
    gate = make_gate(tmp_path, "990002",
                     "measured ceiling: perf_index = 1.1200 across three runs, "
                     "so the lever was held back.",
                     perf_index=1.0100)
    report, _, bad = scan(gate.parent)
    assert [f["check"] for f in bad] == ["C2-index-value"]
    assert "1.12" in bad[0]["msg"] and "1.01" in bad[0]["msg"]


def test_well_formed_dir_passes(tmp_path):
    gate = make_gate(tmp_path, "990003",
                     "measured ceiling: perf_index = 1.0500 on the final code, "
                     "so the change merged.",
                     perf_index=1.05, decision="passed", passed=True,
                     delta=-7, per_step=-196, pytest_passed=10,
                     pytest_summary="10 passed", result="10 passed")
    report, scanned, bad = scan(gate.parent)
    assert scanned == 1
    assert errors(report) == [] and bad == []


def test_pytest_count_contradiction_fails(tmp_path):
    make_gate(tmp_path, "990004", "nothing on a timed path changed.",
              pytest_passed=468, pytest_summary="468 passed",
              result="472 passed")
    _, _, bad = scan(tmp_path)
    assert [f["check"] for f in bad] == ["E3-test-count"]


def test_decision_vs_passed_contradiction_fails(tmp_path):
    make_gate(tmp_path, "990005", "sub-bar escape clause.",
              decision="passed", passed=False, perf_index=1.01)
    _, _, bad = scan(tmp_path)
    assert "B3-decision-vs-passed" in {f["check"] for f in bad}


def test_baseline_cannot_grandfather_future_cycles(tmp_path):
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps({"frozen_at": "194006",
                                "known": ["999999:E3-test-count"]}), encoding="utf-8")
    make_gate(tmp_path, "990006", "clean.")
    report, _, _, _, _, bad = ce.run([str(tmp_path)], baseline=str(path))
    assert "Z1-baseline-freeze" in {f["check"] for f in report}
    assert any(f["check"] == "Z1-baseline-freeze" for f in bad)


def test_is_modern_refuses_non_numeric_names(tmp_path):
    """GEN2 is a string: a bare `>= GEN2` is true for 'aa_calibration'."""
    assert ce.is_modern("180002") is True
    assert ce.is_modern("999999") is True
    assert ce.is_modern("180001") is False
    assert ce.is_modern("120804") is False
    assert ce.is_modern("aa_calibration") is False


def test_missing_evidence_file_fails_instead_of_skipping(tmp_path):
    gate = make_gate(tmp_path, "990007", "clean.")
    (gate / "no_gate.json").unlink()
    report, scanned, bad = scan(gate.parent)
    assert scanned == 1
    assert [f["check"] for f in bad] == ["A0-no-evidence"]
    assert ce.main([str(gate.parent), "--baseline", str(BASELINE)]) == 1


def test_explicit_modern_dir_without_evidence_cannot_pass(tmp_path, capsys):
    """The dir passed by name must reach check_dir, not be expanded away."""
    gate = make_gate(tmp_path, "990008", "clean.")
    (gate / "no_gate.json").unlink()
    assert ce.main([str(gate), "--baseline", str(BASELINE)]) == 1
    out = capsys.readouterr().out
    assert "scanned 1 evidence dir(s)" in out
    assert "A0-no-evidence" in out


def test_pre_schema_dir_without_evidence_stays_skipped(tmp_path):
    (tmp_path / "120804").mkdir()
    report, scanned, bad = scan(tmp_path / "120804")
    assert scanned == 0
    assert bad == []
    assert ce.main([str(tmp_path / "120804"), "--baseline", str(BASELINE)]) == 0


def test_calibration_scaffold_is_not_a_gate_dir(tmp_path):
    (tmp_path / "aa_calibration").mkdir()
    report, scanned, bad = scan(tmp_path / "aa_calibration")
    assert scanned == 0
    assert bad == []


# --- B4: the 1.03 bar is the contract's last fail-closed check, and it had no
# --- coverage at all. Deleting it, flipping '<' to '<=', or dropping the
# --- gate_invoked escape all left the suite green (measured on 2736790).

def test_passed_below_the_bar_is_an_error(tmp_path):
    make_gate(tmp_path, "990020", "merged it.",
              perf_index=1.01, decision="passed", passed=True)
    _, _, bad = scan(tmp_path)
    assert [f["check"] for f in bad] == ["B4-passed-below-bar"]


def test_exactly_at_the_bar_is_not_below_it(tmp_path):
    make_gate(tmp_path, "990022", "merged it.",
              perf_index=ce.BAR, decision="passed", passed=True)
    _, _, bad = scan(tmp_path)
    assert bad == []


def test_the_gate_invoked_escape_clause_is_honoured(tmp_path):
    gate = make_gate(tmp_path, "990021", "no_gate cycle, nothing was timed.",
                     perf_index=1.004, decision="passed", passed=True)
    payload = json.loads((gate / "no_gate.json").read_text())
    payload["gate_invoked"] = False
    (gate / "no_gate.json").write_text(json.dumps(payload), encoding="utf-8")
    _, _, bad = scan(gate.parent)
    assert bad == []
    assert ce.main([str(gate.parent), "--baseline", str(BASELINE)]) == 0


# --- B5: a row claiming to have passed with no usable perf_index at all.
# --- B4 only fires for a NUMBER below the bar; num() rejects null/str/list/
# --- dict/bool and every comparison against NaN is False, so all of those
# --- reached "RESULT: PASS" / exit 0 (measured on 89899e1).

def test_passed_without_a_finite_perf_index_is_an_error(tmp_path):
    cases = (None, "1.31", float("nan"), float("inf"), True, [1.31], {"v": 1.31})
    for i, value in enumerate(cases):
        gate = make_gate(tmp_path, f"99003{i}", "merged it.",
                         perf_index=value, decision="passed", passed=True)
        _, _, bad = scan(gate)
        assert [f["check"] for f in bad] == ["B5-perf-index-not-finite"], (value, bad)
        assert ce.main([str(gate), "--baseline", str(BASELINE)]) == 1


def test_a_finite_perf_index_above_the_bar_still_passes(tmp_path):
    make_gate(tmp_path, "990031", "merged it.",
              perf_index=1.05, decision="passed", passed=True)
    _, _, bad = scan(tmp_path)
    assert bad == []


def test_negative_infinity_is_below_the_bar_as_well_as_not_finite(tmp_path):
    make_gate(tmp_path, "990032", "merged it.",
              perf_index=float("-inf"), decision="passed", passed=True)
    _, _, bad = scan(tmp_path)
    assert {f["check"] for f in bad} == {"B4-passed-below-bar", "B5-perf-index-not-finite"}


def test_the_no_gate_escape_also_excuses_a_missing_perf_index(tmp_path):
    gate = make_gate(tmp_path, "990040", "no_gate cycle, nothing was timed.",
                     perf_index=None, decision="passed", passed=True)
    payload = json.loads((gate / "no_gate.json").read_text())
    payload["gate_invoked"] = False
    (gate / "no_gate.json").write_text(json.dumps(payload), encoding="utf-8")
    _, _, bad = scan(gate)
    assert bad == []


def test_pre_schema_dirs_are_exempt_from_the_perf_index_type_rule(tmp_path):
    # 120804 predates the schema: a real pre-schema record (run_id, no
    # cycle/test_suite claim) carries no perf_index and must stay skipped by
    # the record-shape era rule rather than retro-error.  A make_gate fixture
    # would carry a cycle/test_suite claim and is schema-era by definition.
    gate = tmp_path / "120804"
    gate.mkdir()
    (gate / "no_gate.json").write_text(json.dumps({
        "run_id": "120804", "kind": "no_gate", "reason": "legacy dir.",
        "decision": "passed", "passed": True, "perf_index": None,
        "schema_version": 1}), encoding="utf-8")
    _, _, bad = scan(gate)
    assert bad == []


# --- A6: changed_files is the record's own citation, and nothing resolved it.
# --- E0-E3 are entered only `if os.path.exists(ptp)`, so erasing a gate's
# --- pytest.json skipped the whole family and a fabricated test_suite.result
# --- then passed (exit 0). Measured on 65c5ed3: erased pytest.json -> exit 0,
# --- erased + '999 passed' -> exit 0, same lie with the file present -> exit 1
# --- (E3). The citation of the deleted file was never read; now it is.

def cite(gate, paths):
    payload = json.loads((gate / "no_gate.json").read_text())
    payload["changed_files"] = list(paths)
    (gate / "no_gate.json").write_text(json.dumps(payload), encoding="utf-8")


def test_artifact_root_claims_only_evidence_paths():
    assert ce.artifact_root("benchmarks/results/gates/990050/pytest.json") == \
        "benchmarks/results/gates/990050/pytest.json"
    assert ce.artifact_root("./benchmarks/ledger/990050.json") == \
        "benchmarks/ledger/990050.json"
    assert ce.artifact_root("mini_vllm/foo.py") is None
    assert ce.artifact_root("docs/RELEASE_STANDARD.md") is None
    assert ce.artifact_root("benchmarks/results/gates/../../mini_vllm/x.py") is None
    assert ce.artifact_root("") is None
    assert ce.artifact_root(None) is None


def test_cited_gate_artifact_that_is_missing_fails(tmp_path):
    gate = make_gate(tmp_path, "990050", "clean.")
    cite(gate, ["benchmarks/results/gates/990050/gone.json"])
    _, _, bad = scan(gate.parent)
    assert [f["check"] for f in bad] == ["A6-changed-file-missing"]
    assert "990050/gone.json" in bad[0]["msg"]
    assert ce.main([str(gate.parent), "--baseline", str(BASELINE)]) == 1


def test_erased_pytest_json_cited_by_the_record_fails(tmp_path):
    """The exact hole: E is skipped, but the citation must still resolve."""
    gate = make_gate(tmp_path, "990051", "clean.")
    (gate / "pytest.json").unlink()
    cite(gate, ["benchmarks/results/gates/990051/pytest.json"])
    _, _, bad = scan(gate.parent)
    checks = {f["check"] for f in bad}
    assert "A6-changed-file-missing" in checks
    assert "A7-pytest-json-missing" in checks


def test_hidden_test_count_lie_cannot_pass_on_an_erased_artifact(tmp_path):
    gate = make_gate(tmp_path, "990052", "clean.", result="999 passed")
    (gate / "pytest.json").unlink()
    cite(gate, ["benchmarks/results/gates/990052/pytest.json"])
    _, _, bad = scan(gate.parent)
    assert {f["check"] for f in bad} == {
        "A6-changed-file-missing", "A7-pytest-json-missing"}
    assert ce.main([str(gate.parent), "--baseline", str(BASELINE)]) == 1


def test_cited_ledger_file_that_is_missing_fails(tmp_path):
    gate = make_gate(tmp_path, "990053", "clean.")
    cite(gate, ["benchmarks/ledger/990053.json"])
    _, _, bad = scan(gate.parent)
    assert [f["check"] for f in bad] == ["A6-changed-file-missing"]


def test_a_cited_artifact_that_exists_is_not_an_error(tmp_path):
    gate = make_gate(tmp_path, "990054", "clean.")
    cite(gate, ["benchmarks/results/gates/003730/pytest.json",
                "benchmarks/ledger/003730.json"])
    _, _, bad = scan(gate.parent)
    assert bad == []
    assert ce.main([str(gate.parent), "--baseline", str(BASELINE)]) == 0


def test_non_artifact_citation_is_not_resolved(tmp_path):
    """Ordinary code paths may legitimately be gone; only evidence is claimed."""
    gate = make_gate(tmp_path, "990055", "clean.")
    cite(gate, ["mini_vllm/never_existed.py", "benchmarks/../mini_vllm/x.py"])
    _, _, bad = scan(gate.parent)
    assert bad == []


def test_wrapped_cycle_dir_is_not_exempt_from_a6(tmp_path):
    """is_modern('003730') is False (string compare after the midnight wrap).

    Gating A6 on `modern` would exempt exactly the newest records -- the two
    that already sort below GEN2 -- so the check stays unconditional.
    """
    assert ce.is_modern("003730") is False
    gate = make_gate(tmp_path, "003730", "clean.")
    (gate / "pytest.json").unlink()
    # A6 resolves citations against the repo root, so cite a name that is
    # genuinely absent there rather than the real 003730 artifact.
    cite(gate, ["benchmarks/results/gates/003730/erased.json"])
    _, _, bad = scan(tmp_path / "003730")
    assert {f["check"] for f in bad} == {
        "A6-changed-file-missing", "A7-pytest-json-missing"}


def test_uncited_pytest_json_erasure_fails(tmp_path):
    """A6 only covers a *cited* artifact; a record that never cites pytest.json
    still skips E0-E3.  The claimed pass count must not be unverifiable."""
    gate = make_gate(tmp_path, "990060", "clean.", result="999 passed")
    (gate / "pytest.json").unlink()
    cite(gate, ["mini_vllm/foo.py"])  # deliberately no citation
    report, _, bad = scan(gate.parent)
    assert [f["check"] for f in bad] == ["A7-pytest-json-missing"]
    assert ce.main([str(gate.parent), "--baseline", str(BASELINE)]) == 1


def test_wrapped_cycle_without_pytest_still_fails(tmp_path):
    """003730-style ids sort below GEN2, so is_modern() is False; the rule is
    gated on the record shape so the newest evidence is not exempt."""
    assert ce.is_modern("003730") is False
    gate = make_gate(tmp_path, "003730", "clean.", result="10 passed",
                     pytest_passed=None)
    report, _, bad = scan(gate)
    assert [f["check"] for f in bad] == ["A7-pytest-json-missing"]


def test_pre_schema_dir_without_pytest_stays_green(tmp_path):
    """The four pre-schema dirs carry no cycle/test_suite claim to corroborate."""
    gate = tmp_path / "110009"
    gate.mkdir()
    (gate / "no_gate.json").write_text(json.dumps({
        "run_id": "110009", "kind": "no_gate", "passed": False,
        "perf_index": 0.98, "schema_version": 1}), encoding="utf-8")
    report, _, bad = scan(gate.parent)
    assert bad == []
    assert "A7-pytest-json-missing" not in {f["check"] for f in report}


# --- A7 makes a schema-era record *ship* pytest.json; E1 must make that file
# --- mean something. Measured on 2234713: {} in gates/011824/pytest.json (a
# --- non-modern, schema-era dir) left E1 advisory, so exit 0 with
# --- test_suite.result rewritten to "9999 passed" -- the exact unverifiable
# --- pass count A7 was landed to prevent, reached without deleting any key.


def test_empty_pytest_json_cannot_corroborate_the_claim(tmp_path):
    """An empty payload parses, so E0 passes and E2/E3 have nothing to compare."""
    gate = make_gate(tmp_path, "003730", "clean.", result="9999 passed")
    (gate / "pytest.json").write_text("{}", encoding="utf-8")
    report, _, bad = scan(gate)
    assert [f["check"] for f in bad] == ["E1-pytest-int"]
    assert "passed=None" in bad[0]["msg"]
    assert ce.main([str(gate), "--baseline", str(BASELINE)]) == 1


def test_non_int_pytest_payload_on_a_wrapped_cycle_fails(tmp_path):
    """`null` and "671" are just as unverifiable as {} and must not be advisory."""
    assert ce.is_modern("005237") is False
    for payload in ({"passed": None}, {"passed": "671"}, {"passed": 671.0},
                    {"passed": True}):
        root = tmp_path / f"p{abs(hash(str(payload)))}"
        root.mkdir()
        gate = make_gate(root, "005237", "clean.", result="668 passed")
        (gate / "pytest.json").write_text(json.dumps(payload), encoding="utf-8")
        _, _, bad = scan(gate)
        assert [f["check"] for f in bad] == ["E1-pytest-int"], payload


def test_int_pytest_payload_on_a_wrapped_cycle_stays_green(tmp_path):
    """Positive control: the four real post-midnight dirs all carry an int."""
    gate = make_gate(tmp_path, "011824", "clean.", result="671 passed",
                     pytest_passed=671, pytest_summary="671 passed")
    _, _, bad = scan(gate)
    assert bad == []


def test_legacy_bool_passed_stays_advisory(tmp_path):
    """Pre-schema dirs 115006/125347/130009/131730 ship "passed": true.

    They make no cycle/test_suite claim, so the widened E1 must not turn four
    pieces of grandfathering into new hard errors -- no history is rewritten.
    """
    gate = tmp_path / "115006"
    gate.mkdir()
    (gate / "no_gate.json").write_text(json.dumps({
        "run_id": "115006", "kind": "no_gate", "passed": False,
        "perf_index": 1.0, "schema_version": 1}), encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps({"passed": True}),
                                      encoding="utf-8")
    report, _, bad = scan(gate.parent)
    assert bad == []
    assert [f["level"] for f in report if f["check"] == "E1-pytest-int"] == ["WARN"]
    assert ce.main([str(gate.parent), "--baseline", str(BASELINE)]) == 0


# --- The schema era is a record shape, not a cycle-id string order. A3/A4/A5/
# --- B1/B5 were still gated on is_modern(cyc), so the five published
# --- post-midnight records (002252/003730/005237/011824/014602) -- the same
# --- ids A7 and E1 already cover -- could drop `reason`, empty it, mistype
# --- changed_files/timed_path_untouched, carry an unparseable decision, or
# --- claim "passed" with no finite perf_index and still exit 0 PASS.

def rewrite(gate, **fields):
    payload = json.loads((gate / "no_gate.json").read_text())
    for key, value in fields.items():
        if value is _DELETE:
            payload.pop(key, None)
        else:
            payload[key] = value
    (gate / "no_gate.json").write_text(json.dumps(payload), encoding="utf-8")


_DELETE = object()


def test_post_midnight_record_missing_required_key_fails(tmp_path):
    gate = make_gate(tmp_path, "003730", "clean.")
    rewrite(gate, reason=_DELETE)
    _, _, bad = scan(gate)
    checks = {f["check"] for f in bad}
    assert "A3-required" in checks, checks
    assert "A4-reason" in checks, checks
    assert ce.main([str(gate), "--baseline", str(BASELINE)]) == 1


def test_post_midnight_record_empty_reason_fails(tmp_path):
    gate = make_gate(tmp_path, "005237", "clean.")
    rewrite(gate, reason="   ")
    _, _, bad = scan(gate)
    assert [f["check"] for f in bad] == ["A4-reason"]
    assert ce.main([str(gate), "--baseline", str(BASELINE)]) == 1


def test_post_midnight_record_non_list_changed_files_fails(tmp_path):
    gate = make_gate(tmp_path, "011824", "clean.")
    rewrite(gate, changed_files="mini_vllm/foo.py")
    _, _, bad = scan(gate)
    assert [f["check"] for f in bad] == ["A5-changed_files"]


def test_post_midnight_record_non_bool_timed_path_untouched_fails(tmp_path):
    gate = make_gate(tmp_path, "002252", "clean.")
    rewrite(gate, timed_path_untouched="yes")
    _, _, bad = scan(gate)
    assert [f["check"] for f in bad] == ["A5-timed_path_untouched"]


def test_post_midnight_record_unparseable_decision_fails(tmp_path):
    gate = make_gate(tmp_path, "014602", "clean.")
    rewrite(gate, decision="maybe")
    _, _, bad = scan(gate)
    assert [f["check"] for f in bad] == ["B1-verdict"]
    assert ce.main([str(gate), "--baseline", str(BASELINE)]) == 1


def test_post_midnight_passed_record_needs_a_finite_perf_index(tmp_path):
    gate = make_gate(tmp_path, "003730", "merged it.",
                     perf_index=None, decision="passed", passed=True)
    _, _, bad = scan(gate)
    assert [f["check"] for f in bad] == ["B5-perf-index-not-finite"]


def test_post_midnight_well_formed_record_stays_green(tmp_path):
    gate = make_gate(tmp_path, "003730", "clean.")
    report, _, bad = scan(gate)
    assert bad == [] and errors(report) == []
    assert ce.main([str(gate), "--baseline", str(BASELINE)]) == 0


# --- B1 second half: `passed: true` is a positive claim on its own.
# --- B1 used to fire only when `decision` was present, so a schema-era record
# --- carrying decision=null + passed=true asserted a pass with no parseable
# --- verdict for B3/B5 to bind to, and read-out ended PASS / exit 0 whether or
# --- not a finite perf_index was present (measured on 40755f1).

def test_passed_true_without_a_parseable_decision_is_an_error(tmp_path):
    for i, pi in enumerate((1.05, None, float("nan"))):
        gate = make_gate(tmp_path, f"99007{i}", "merged it.", perf_index=pi)
        rewrite(gate, decision=None, passed=True)
        _, _, bad = scan(gate)
        assert [f["check"] for f in bad] == ["B1-verdict"], (pi, bad)
        assert ce.main([str(gate), "--baseline", str(BASELINE)]) == 1


def test_deleted_decision_with_passed_true_is_refused(tmp_path):
    gate = make_gate(tmp_path, "990074", "merged it.", perf_index=1.05)
    rewrite(gate, decision=_DELETE, passed=True)
    _, _, bad = scan(gate)
    assert {f["check"] for f in bad} == {"A3-required", "B1-verdict"}


def test_no_claim_record_without_a_decision_stays_green(tmp_path):
    # A record that simply makes no claim (passed=false, no decision) is
    # legitimate and must not be refused: the new predicate binds only to
    # passed=true.
    gate = make_gate(tmp_path, "990075", "nothing to claim.")
    rewrite(gate, decision=None, passed=False)
    report, _, bad = scan(gate)
    assert bad == [] and errors(report) == []
    assert ce.main([str(gate), "--baseline", str(BASELINE)]) == 0


def test_pre_schema_passed_true_without_a_decision_stays_exempt(tmp_path):
    # Pre-schema dirs (run_id, no cycle/test_suite claim) keep their advisory
    # treatment; the new B1 half is era-gated like the rest of B1.
    gate = tmp_path / "120805"
    gate.mkdir()
    (gate / "no_gate.json").write_text(json.dumps({
        "run_id": "120805", "kind": "no_gate", "reason": "legacy dir.",
        "passed": True, "perf_index": 1.0, "schema_version": 1}), encoding="utf-8")
    _, _, bad = scan(gate)
    assert bad == []


# --- E4: E0-E3 only ever read `passed` (and the prose `summary`), so the
# --- `failed`/`errors` counts next to them were dead fields: a record claiming
# --- a green run could ship a pytest.json -- or carry a test_suite block --
# --- whose own counts say tests failed, and the run ended PASS. Measured on
# --- c0c5bdd: a schema-era no_gate.json with decision=passed/passed=true,
# --- perf_index 1.05, test_suite.result "640 passed" and a matching
# --- pytest.json {"passed": 640, "failed": 12, "summary": "640 passed, 12
# --- failed"} printed ERRORS: 0 / RESULT: PASS and exited 0; the same record
# --- with "errors": 3 did too.  The counts are the record's own corroboration,
# --- so binding them to its own positive claim adjudicates no measurement.

def test_a_green_claim_cannot_ship_a_pytest_json_with_failing_tests(tmp_path):
    gate = make_gate(tmp_path, "990080", "merged it.", perf_index=1.05,
                     decision="passed", passed=True, pytest_passed=640,
                     pytest_summary="640 passed, 12 failed",
                     result="640 passed", pytest_extra={"failed": 12})
    report, _, bad = scan(tmp_path)
    assert [f["check"] for f in bad] == ["E4-pytest-not-green"]
    assert "pytest.json failed=12" in bad[0]["msg"]
    assert bad[0]["path"].endswith("pytest.json")
    assert ce.main([str(tmp_path), "--baseline", str(BASELINE)]) == 1


def test_one_failing_test_is_enough(tmp_path):
    """Threshold-free: the bar is zero, so `failed: 1` must bite too."""
    gate = make_gate(tmp_path, "990085", "merged it.", perf_index=1.05,
                     decision="passed", passed=True, pytest_passed=640,
                     pytest_summary="640 passed, 1 failed", result="640 passed",
                     pytest_extra={"failed": 1})
    _, _, bad = scan(tmp_path)
    assert [f["check"] for f in bad] == ["E4-pytest-not-green"]
    assert "failed=1" in bad[0]["msg"]


def test_collection_errors_are_refused_as_well_as_failures(tmp_path):
    gate = make_gate(tmp_path, "990081", "merged it.", perf_index=1.05,
                     decision="passed", passed=True, pytest_passed=640,
                     pytest_summary="640 passed", result="640 passed",
                     pytest_extra={"errors": 2})
    _, _, bad = scan(tmp_path)
    assert [f["check"] for f in bad] == ["E4-pytest-not-green"]
    assert "errors=2" in bad[0]["msg"]


def test_a_green_claim_cannot_carry_failures_in_its_own_test_suite_block(tmp_path):
    """The five newest records inline the pytest payload under test_suite."""
    gate = make_gate(tmp_path, "990082", "merged it.", perf_index=1.05,
                     decision="passed", passed=True, pytest_passed=640,
                     pytest_summary="640 passed", result="640 passed")
    rewrite(gate, test_suite={"result": "640 passed", "failed": 7})
    _, _, bad = scan(tmp_path)
    assert [f["check"] for f in bad] == ["E4-pytest-not-green"]
    assert "test_suite failed=7" in bad[0]["msg"]
    assert bad[0]["path"].endswith("no_gate.json")


def test_a_red_record_may_ship_a_red_suite(tmp_path):
    """No green claim, so a red suite is the ordinary rejected shape."""
    gate = make_gate(tmp_path, "990083", "sub-bar, held back.", perf_index=0.99,
                     decision="rejected", passed=False, pytest_passed=640,
                     pytest_summary="640 passed, 12 failed",
                     result="640 passed", pytest_extra={"failed": 12})
    report, _, bad = scan(tmp_path)
    assert bad == [] and errors(report) == []
    assert ce.main([str(tmp_path), "--baseline", str(BASELINE)]) == 0


def test_a_green_record_with_a_clean_suite_stays_green(tmp_path):
    gate = make_gate(tmp_path, "990084", "merged it.", perf_index=1.05,
                     decision="passed", passed=True, pytest_passed=640,
                     pytest_summary="640 passed", result="640 passed",
                     pytest_extra={"failed": 0, "errors": 0})
    report, _, bad = scan(tmp_path)
    assert bad == [] and errors(report) == []
    assert ce.main([str(tmp_path), "--baseline", str(BASELINE)]) == 0


def test_a_green_claim_without_a_pytest_json_still_scan_cleanly(tmp_path):
    """E4 must not assume the artifact exists: a pre-schema record may omit it.

    A7 is era-gated, so this dir is legitimately green; the point is that the
    E4 predicate reads an initialised payload instead of raising NameError and
    turning the whole validator into a crash (which would also be loud, but
    the pre-schema exemption has to keep working).
    """
    gate = tmp_path / "120806"
    gate.mkdir()
    (gate / "no_gate.json").write_text(json.dumps({
        "run_id": "120806", "kind": "no_gate", "reason": "legacy dir.",
        "passed": True, "perf_index": 1.0, "schema_version": 1}),
        encoding="utf-8")
    _, _, bad = scan(gate)
    assert bad == []


def test_pre_schema_green_claim_with_failing_tests_is_still_refused(tmp_path):
    """E4 is not era-gated: a stated contradiction is refused wherever it is.

    Same reason B4 has no era gate -- the claim and the count are both in the
    record, so the schema generation does not decide whether they may disagree.
    """
    gate = tmp_path / "120807"
    gate.mkdir()
    (gate / "no_gate.json").write_text(json.dumps({
        "run_id": "120807", "kind": "no_gate", "reason": "legacy dir.",
        "passed": True, "perf_index": 1.0, "schema_version": 1}),
        encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps({
        "passed": 10, "failed": 3, "summary": "10 passed, 3 failed"}),
        encoding="utf-8")
    _, _, bad = scan(gate)
    assert [f["check"] for f in bad] == ["E4-pytest-not-green"]
    assert "failed=3" in bad[0]["msg"]


# --- A16: a pass claim must carry the accuracy square the bar is defined on ---
#
# ``run_gate.py`` pastes ``accuracy.json`` into the comparison only under
# ``--accuracy`` (:560-580) and its verdict is ``not failure_reasons`` (:196-198),
# so a run without the flag has accuracy=null, config.accuracy=false and still
# reports passed=true at perf_index >= 1.03. ``record_ledger``'s G2 refuses such
# a row *when the row is created*; the gate record itself -- the artifact a cycle
# dir is -- was never asked for the square. ``git_dirty`` was written by
# benchmarks/check_accuracy.py:171 and read by NOBODY. Every case below passed
# on dbd7442 and is red here.

ACC = {
    "passed": True, "exact": 12, "total": 12, "token_agreement": 1.0,
    "git_commit": "a" * 40, "git_dirty": False,
    "model_sha256": "b" * 64,
}


def make_gate_record(root, cycle, *, accuracy="absent", decision="passed",
                     passed=True, gate_invoked=None, candidate=None,
                     git_dirty=None, git_commit=None, config=None):
    """A ``gate.json`` claiming the bar, with the accuracy square as told."""
    d = {
        "cycle": cycle, "kind": "gate", "decision": decision, "passed": passed,
        "reason": "perf_index 1.0512, decode_b1 1.0203, decode_b8 1.0901.",
        "perf_index": 1.0512, "changed_files": ["mini_vllm/foo.py"],
        "timed_path_untouched": False,
        "test_suite": {"passed": 443, "failed": 0, "result": "443 passed"},
        "candidate": candidate if candidate is not None else {"sha": "a" * 40},
        "model_sha256": "b" * 64,
        "config": config if config is not None else {"accuracy": True},
    }
    if gate_invoked is not None:
        d["gate_invoked"] = gate_invoked
    if accuracy is None:
        d["accuracy"] = None            # the run_gate.py no-flag shape
    elif accuracy != "absent":
        acc = dict(ACC)
        if git_commit is not None:
            acc["git_commit"] = git_commit
        if git_dirty is not None:
            acc["git_dirty"] = git_dirty
        d["accuracy"] = acc
    gate = root / cycle
    gate.mkdir(parents=True)
    (gate / "gate.json").write_text(json.dumps(d), encoding="utf-8")
    (gate / "pytest.json").write_text(
        json.dumps({"passed": 443, "failed": 0, "summary": "443 passed"}),
        encoding="utf-8")
    return gate


def test_a_passed_gate_with_no_accuracy_square_is_refused(tmp_path):
    """The --accuracy-less run: honest, sub-standard, and green until A16."""
    make_gate_record(tmp_path, "990101", accuracy=None,
                     config={"accuracy": False})
    _, _, bad = scan(tmp_path)
    assert [f["check"] for f in bad] == ["A16-accuracy-not-green"], bad
    assert "no accuracy payload at all" in bad[0]["msg"]
    assert ce.main([str(tmp_path), "--baseline", str(BASELINE)]) == 1


def test_a_passed_gate_whose_square_names_another_commit_is_refused(tmp_path):
    """git_commit was compared only at record_ledger time, never in the archive."""
    make_gate_record(tmp_path, "990102", accuracy="present", git_commit="f" * 40)
    _, _, bad = scan(tmp_path)
    assert [f["check"] for f in bad] == ["A16-accuracy-unbound"], bad
    assert "accuracy.git_commit" in bad[0]["msg"]
    assert repr("f" * 40) in bad[0]["msg"] and repr("a" * 40) in bad[0]["msg"]


def test_a_passed_gate_measured_on_a_dirty_worktree_is_refused(tmp_path):
    """check_accuracy.py:171 writes git_dirty; nothing in the repo read it."""
    make_gate_record(tmp_path, "990103", accuracy="present", git_dirty=True)
    _, _, bad = scan(tmp_path)
    assert [f["check"] for f in bad] == ["A16-accuracy-unbound"], bad
    assert "git_dirty=true" in bad[0]["msg"]
    assert "uncommitted edits" in bad[0]["msg"]


def test_a_passed_gate_with_a_green_bound_clean_square_passes(tmp_path):
    """The complementary direction: a real --accuracy run must stay green."""
    make_gate_record(tmp_path, "990104", accuracy="present")
    _, _, bad = scan(tmp_path)
    assert bad == [], bad
    assert ce.main([str(tmp_path), "--baseline", str(BASELINE)]) == 0


def test_a_non_exact_square_is_not_a_pass(tmp_path):
    """11/12 is --allow-approx: RELEASE_STANDARD 3.2 wants all-exact."""
    gate = make_gate_record(tmp_path, "990105", accuracy="present")
    d = json.loads((gate / "gate.json").read_text(encoding="utf-8"))
    d["accuracy"]["exact"] = 11
    (gate / "gate.json").write_text(json.dumps(d), encoding="utf-8")
    _, _, bad = scan(tmp_path)
    assert [f["check"] for f in bad] == ["A16-accuracy-not-green"], bad
    assert "exact=11/total=12" in bad[0]["msg"]


def test_a_sentinel_round_owes_no_accuracy_square(tmp_path):
    """B4's own escape: a no_gate round burns no gate, so it has no square."""
    make_gate_record(tmp_path, "990106", accuracy=None, gate_invoked=False,
                     config={"accuracy": False})
    _, _, bad = scan(tmp_path)
    assert bad == [], bad


def test_a_rejected_gate_records_square_stays_silent(tmp_path):
    """A10's severity split: a rejected record's square multiplies nothing.

    All 8 gate.json records on this tree are rejected, so this is also what
    keeps A16 from rewriting any history.
    """
    make_gate_record(tmp_path, "990107", accuracy="present", git_dirty=True,
                     decision="rejected", passed=False)
    _, _, bad = scan(tmp_path)
    assert bad == [], bad
