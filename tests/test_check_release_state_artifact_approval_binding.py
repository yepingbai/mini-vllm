"""A gate artifact's approval receipt must name its own decision's proposal.

``gates/<run>/no_gate.json`` records two halves of one fact: the receipt
(``tl_approval`` + ``tl_proposal_id``) and the prose summary
(``approved_proposal``), with ``proposals_decision.json`` beside them holding
the record of what was actually approved.  436 gate artifacts carry
``tl_proposal_id`` and until now no reader opened any of the three together.

The anchor matters more than the rule.  Anchored on ``approved_proposal`` the
rule binds 427 artifacts and reds 10, seven of which store a *lane label*
(``lane8``) in that field rather than a proposal name; anchored on
``proposals.approved`` it binds 216 and finds none of the six real breaks.
Anchored on the decision file it binds 426 and reds exactly six, each a receipt
copied from a neighbouring cycle.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _artifact(root, run, receipt, approved, *, decision=True, field="tl_proposal_id",
              approved_id=None, approval=None, signoff=None):
    gate = Path(root) / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    record = {"approved_proposal": approved, "decision": "rejected"}
    if field is not None:
        record[field] = receipt
    if approval is not None:
        record["tl_approval"] = approval
    if signoff is not None:
        record["tl_signoff"] = signoff
    (gate / "no_gate.json").write_text(json.dumps(record))
    if decision is not None:
        named = approved if approved_id is None else approved_id
        if decision is True:            # the ordinary object form
            body = {"approved": {"id": named}}
        elif isinstance(decision, str):  # the plain-string form
            body = {"approved": decision}
        else:                            # a whole decision file, written as given
            body = decision
        (gate / "proposals_decision.json").write_text(json.dumps(body))
    return gate


def test_a_receipt_that_names_its_own_decision_is_green(tmp_path):
    _artifact(tmp_path, "101010", "cpu-kv-budget", "cpu-kv-budget")
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_a_receipt_copied_from_another_cycle_is_reported(tmp_path):
    _artifact(tmp_path, "235959", "scheduler-stats-counters", "cpu-kv-budget-cgroup-headroom")
    problems = crs._artifact_tl_proposal_unbound(tmp_path)
    assert len(problems) == 1
    assert "235959" in problems[0]
    assert "scheduler-stats-counters" in problems[0]
    assert "cpu-kv-budget-cgroup-headroom" in problems[0]


def test_the_decision_may_name_its_proposal_as_a_plain_string(tmp_path):
    _artifact(tmp_path, "101011", "other", "cpu-kv-budget", decision="cpu-kv-budget")
    assert len(crs._artifact_tl_proposal_unbound(tmp_path)) == 1


def test_padding_is_tolerated_the_way_the_writer_strips_it(tmp_path):
    _artifact(tmp_path, "101012", "  cpu-kv-budget  ", "cpu-kv-budget")
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_a_lane_label_in_the_prose_field_is_not_the_anchor(tmp_path):
    """The seven false positives that killed the first anchor."""
    _artifact(tmp_path, "143901", "cpu-kv-budget", "lane8", approved_id="cpu-kv-budget")
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_a_null_receipt_is_how_an_unproposed_cycle_says_so(tmp_path):
    _artifact(tmp_path, "130438", None, "cpu-kv-budget")
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_a_blank_receipt_is_reported(tmp_path):
    _artifact(tmp_path, "101013", "   ", "cpu-kv-budget")
    problems = crs._artifact_tl_proposal_unbound(tmp_path)
    assert len(problems) == 1 and "blank" in problems[0]


def test_a_receipt_that_is_not_a_string_is_reported(tmp_path):
    _artifact(tmp_path, "101014", 12, "cpu-kv-budget")
    problems = crs._artifact_tl_proposal_unbound(tmp_path)
    assert len(problems) == 1 and "int" in problems[0]


def test_an_artifact_without_a_decision_file_is_skipped(tmp_path):
    """Ten archived gates have no decision file; none states what is violated."""
    _artifact(tmp_path, "101015", "cpu-kv-budget", "cpu-kv-budget", decision=None)
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_a_decision_that_names_no_proposal_is_skipped(tmp_path):
    _artifact(tmp_path, "101016", "cpu-kv-budget", "cpu-kv-budget", decision={"filed": []})
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_the_real_232002_r4_is_grandfathered():
    """The census six are the runs the rule would red without the set."""
    assert crs._artifact_tl_proposal_unbound(
        ROOT / "benchmarks" / "results" / "gates") == []
    gate = ROOT / "benchmarks" / "results" / "gates" / "232002-r4" / "no_gate.json"
    if not gate.exists():
        return
    assert "232002-r4" in crs.ARTIFACT_APPROVAL_GRANDFATHERED


def test_the_grandfathered_six_are_the_six_the_census_found():
    assert set(crs.ARTIFACT_APPROVAL_GRANDFATHERED) == {
        "171700", "175249", "181154", "232002-r4", "233311", "234002-r2"}
    assert crs.ARTIFACT_APPROVAL_GRANDFATHERED["232002-r4"] == "scheduler-stats-counters"


def test_grandfather_pins_the_value_not_the_run(tmp_path):
    """A blanket per-run skip would hide anything re-filed inside the six."""
    _artifact(tmp_path, "232002-r4", "some-third-foreign", "cpu-kv-budget",
              approval="APPROVED:some-third-foreign")
    problems = crs._artifact_tl_proposal_unbound(tmp_path)
    assert len(problems) == 2
    assert all("some-third-foreign" in p for p in problems)


def test_the_grandfathered_value_itself_is_tolerated(tmp_path):
    _artifact(tmp_path, "232002-r4", "scheduler-stats-counters", "cpu-kv-budget",
              approval="APPROVED:scheduler-stats-counters")
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_the_receipt_spelling_is_read_the_way_the_writer_strips_it(tmp_path):
    for i, form in enumerate(("approved:cpu-kv-budget", "Approved:cpu-kv-budget",
                              " APPROVED:cpu-kv-budget ", "APPROVED\uff1acpu-kv-budget",
                              "APPROVED:  cpu-kv-budget  ")):
        _artifact(tmp_path, f"10103{i}", "cpu-kv-budget", "cpu-kv-budget", approval=form)
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_a_foreign_receipt_in_a_lowercase_spelling_is_still_reported(tmp_path):
    _artifact(tmp_path, "101040", "cpu-kv-budget", "cpu-kv-budget",
              approval="approved:scheduler-stats-counters")
    problems = crs._artifact_tl_proposal_unbound(tmp_path)
    assert len(problems) == 1 and "scheduler-stats-counters" in problems[0]


def test_an_approval_receipt_without_an_id_receipt_is_still_bound(tmp_path):
    """64 archived artifacts carry only the approval half."""
    _artifact(tmp_path, "101041", None, "cpu-kv-budget", field=None,
              approval="APPROVED:scheduler-stats-counters")
    problems = crs._artifact_tl_proposal_unbound(tmp_path)
    assert len(problems) == 1 and "tl_approval" in problems[0]


def test_a_null_id_receipt_does_not_disable_the_approval_half(tmp_path):
    _artifact(tmp_path, "101042", None, "cpu-kv-budget",
              approval="APPROVED:scheduler-stats-counters")
    problems = crs._artifact_tl_proposal_unbound(tmp_path)
    assert len(problems) == 1 and "tl_approval" in problems[0]


def test_a_non_string_receipt_is_reported_rather_than_skipped(tmp_path):
    _artifact(tmp_path, "101043", "cpu-kv-budget", "cpu-kv-budget",
              approval=["APPROVED:scheduler-stats-counters"])
    problems = crs._artifact_tl_proposal_unbound(tmp_path)
    assert len(problems) == 1 and "list" in problems[0]


def test_a_malformed_decision_is_reported_rather_than_switching_the_rule_off(tmp_path):
    _artifact(tmp_path, "101044", "cpu-kv-budget", "cpu-kv-budget",
              decision={"approved": {"name": "cpu-kv-budget"}},
              approval="APPROVED:cpu-kv-budget")
    problems = crs._artifact_tl_proposal_unbound(tmp_path)
    assert len(problems) == 1 and "names no proposal" in problems[0]


def test_the_reader_is_wired_and_the_archive_is_green():
    source = Path(crs.__file__).read_text()
    assert "_artifact_tl_proposal_unbound(root)" in source
    assert "bad_artifact_tlid" in source
    assert crs._artifact_tl_proposal_unbound(ROOT) == []


def test_the_approval_half_naming_its_own_decision_is_green(tmp_path):
    _artifact(tmp_path, "101020", "cpu-kv-budget", "cpu-kv-budget",
              approval="APPROVED:cpu-kv-budget")
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_the_approval_half_naming_a_foreign_proposal_is_reported(tmp_path):
    _artifact(tmp_path, "101021", "cpu-kv-budget", "cpu-kv-budget",
              approval="APPROVED:scheduler-stats-counters")
    problems = crs._artifact_tl_proposal_unbound(tmp_path)
    assert len(problems) == 1
    assert "tl_approval" in problems[0] and "scheduler-stats-counters" in problems[0]


def test_both_halves_wrong_are_two_findings(tmp_path):
    """The two siblings are separate claims and each is reported on its own."""
    _artifact(tmp_path, "101022", "preempt-self-vs-tail", "stop-floor-start-vs-overlap",
              approval="APPROVED:preempt-self-vs-tail")
    assert len(crs._artifact_tl_proposal_unbound(tmp_path)) == 2


def test_an_empty_approved_prefix_is_reported(tmp_path):
    _artifact(tmp_path, "101023", "cpu-kv-budget", "cpu-kv-budget", approval="APPROVED:")
    problems = crs._artifact_tl_proposal_unbound(tmp_path)
    assert len(problems) == 1 and "no proposal name" in problems[0]


def test_the_signed_and_lane_forms_are_not_approval_ids(tmp_path):
    """SIGNED: and NO_LANE_APPROVED are states, not proposals; the id half is
    the only part that can name one."""
    _artifact(tmp_path, "101024", "cpu-kv-budget", "cpu-kv-budget",
              approval="SIGNED:cpu-kv-budget")
    _artifact(tmp_path, "101025", "cpu-kv-budget", "cpu-kv-budget",
              approval="NO_LANE_APPROVED")
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_the_six_real_breaks_are_still_the_six_after_the_extension():
    """The approval half adds no red: 484 artifacts name an id there and the
    same six, already grandfathered, are the ones that name a foreign one."""
    assert crs._artifact_tl_proposal_unbound(ROOT) == []


def _accepted(root, run, receipt, prose, *, decision=None):
    """The accepted sibling: gate.json, and usually no decision file."""
    gate = Path(root) / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "gate.json").write_text(json.dumps(
        {"approved_proposal": prose, "tl_approval": "APPROVED:" + receipt}))
    if decision is not None:
        (gate / "proposals_decision.json").write_text(json.dumps(decision))
    return gate


def test_the_accepted_sibling_receipt_is_bound_too(tmp_path):
    _accepted(tmp_path, "131313", "gem-131313", "gem-131313")
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_a_foreign_receipt_on_the_accepted_sibling_is_reported(tmp_path):
    """15 accepted artifacts carry a receipt and no arm read gate.json at all."""
    _accepted(tmp_path, "131314", "a205315", "gem-131314")
    problems = crs._artifact_tl_proposal_unbound(tmp_path)
    assert len(problems) == 1
    assert "gate.json" in problems[0] and "a205315" in problems[0]


def test_the_accepted_sibling_prefers_its_decision_over_its_prose(tmp_path):
    """A decision file is the record; the prose is a summary of it."""
    _accepted(tmp_path, "131315", "gem-131315", "some-lane-label",
              decision={"approved": {"id": "gem-131315"}})
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_a_missing_decision_file_does_not_excuse_the_accepted_sibling(tmp_path):
    """The 14 accepted artifacts with no decision file were unreadable before:
    the loader's continue skipped them before any anchor was chosen."""
    _accepted(tmp_path, "131316", "a205315", "gem-131316")
    assert crs._artifact_tl_proposal_unbound(tmp_path) != []


def test_the_prose_anchor_stays_out_of_the_no_gate_reader(tmp_path):
    """lane8 in a no_gate prose field is still not an anchor."""
    _artifact(tmp_path, "131317", "gem-131317", "lane8", approved_id="gem-131317")
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_a_prose_anchor_must_be_id_shaped(tmp_path):
    """A sentence in the prose field is not a proposal id; skipping beats
    inventing a violation, which is exactly what the no_gate lane labels did."""
    _accepted(tmp_path, "131318", "gem-131318", "approved the gem lane 131318")
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_a_receiptless_schema_is_skipped_not_judged(tmp_path):
    """197 real artifacts name an approved id in their decision and carry no
    receipt; their approved_proposal is a sentence, not a proposal name.  A
    "must carry a receipt" rule would red 197 well-formed rows."""
    gate = Path(tmp_path) / "benchmarks" / "results" / "gates" / "000053"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "no_gate.json").write_text(json.dumps({
        "cycle": "000053", "kind": "no_gate", "decision": "rejected",
        "approved_proposal": "a frozen dashboard's accuracy cell must be the row it froze"}))
    (gate / "proposals_decision.json").write_text(json.dumps(
        {"approved": {"id": "dash-freeze"}}))
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_the_receiptless_population_is_still_197():
    """Pinned so that a later rule cannot quietly start judging absence.

    Bounded by the ledger's own clock rather than counting the whole archive:
    every later cycle that records a receipt-less artifact of its own would
    otherwise move the number, and the pin would fail on the round that wrote
    it -- which is exactly what happened on the first post-publish run of this
    case (198 against an expected 197, this cycle's own record being the extra
    one).  A census is a statement about a moment, so the bound is the
    ``created_at`` of each run's ledger row.
    """
    import collections
    gates = ROOT / "benchmarks" / "results" / "gates"
    count = 0
    for artifact in gates.glob("*/no_gate.json"):
        try:
            record = json.loads(artifact.read_text())
        except Exception:
            continue
        if not isinstance(record, dict):
            continue
        try:
            decision = json.loads((artifact.parent / "proposals_decision.json").read_text())
        except Exception:
            continue
        if crs._decision_approval(decision)[0] != "named":
            continue
        if any(record.get(k) is not None for k in
               ("tl_proposal_id", "tl_approval", "tl_approved", "tl_signoff")):
            continue
        row = ROOT / "benchmarks" / "ledger" / f"{artifact.parent.name}.json"
        if row.exists():
            created = json.loads(row.read_text()).get("created_at") or ""
            if created >= "2026-12-19T15:39":
                continue  # recorded after the census, so not part of it
        count += 1
    assert count == 197


def test_a_signoff_naming_its_own_run_is_green(tmp_path):
    _artifact(tmp_path, "101010", "cpu-kv-budget", "cpu-kv-budget",
              signoff="SIGNED:101010")
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_a_signoff_naming_its_decisions_proposal_is_green(tmp_path):
    _artifact(tmp_path, "101010", "cpu-kv-budget", "cpu-kv-budget",
              signoff="SIGNED:cpu-kv-budget")
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_a_signoff_copied_from_another_run_is_reported(tmp_path):
    _artifact(tmp_path, "235959", "cpu-kv-budget", "cpu-kv-budget",
              signoff="SIGNED:165452")
    problems = crs._artifact_tl_proposal_unbound(tmp_path)
    assert len(problems) == 1
    assert "tl_signoff names '165452'" in problems[0]


def test_a_signoff_is_read_on_a_record_with_no_approval_receipt(tmp_path):
    # The receipt-less schema skips *approval* binding, but the signoff names a
    # run id and needs no decision file to be judged.
    _artifact(tmp_path, "235959", None, "a prose sentence describing the change",
              field=None, decision=None, signoff="SIGNED:165452")
    problems = crs._artifact_tl_proposal_unbound(tmp_path)
    assert len(problems) == 1
    assert "tl_signoff" in problems[0]


def test_a_bare_signed_prefix_is_not_a_receipt(tmp_path):
    _artifact(tmp_path, "101010", "cpu-kv-budget", "cpu-kv-budget",
              signoff="SIGNED")
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_a_non_signed_signoff_is_left_alone(tmp_path):
    _artifact(tmp_path, "101010", "cpu-kv-budget", "cpu-kv-budget",
              signoff="REJECTED:something-else")
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []


def test_the_six_foreign_signoffs_are_grandfathered_by_value(tmp_path):
    _artifact(tmp_path, "171700", "preempt-self-vs-tail", "stop-holdback-emit-vs-detect",
              approval="APPROVED:preempt-self-vs-tail", signoff="SIGNED:165452")
    assert crs._artifact_tl_proposal_unbound(tmp_path) == []
    # The exemption is the value, not the run: a different foreign run id in
    # the same record is still read.
    _artifact(tmp_path, "171700", "preempt-self-vs-tail", "stop-holdback-emit-vs-detect",
              approval="APPROVED:preempt-self-vs-tail", signoff="SIGNED:231003")
    problems = crs._artifact_tl_proposal_unbound(tmp_path)
    assert len(problems) == 1 and "tl_signoff" in problems[0]
    # ... and the value is pinned to its run.
    _artifact(tmp_path, "236001", "cpu-kv-budget", "cpu-kv-budget",
              signoff="SIGNED:165452")
    problems = crs._artifact_tl_proposal_unbound(tmp_path)
    assert len(problems) == 2


def _decision(tmp_path, run, body):
    gate = Path(tmp_path) / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(json.dumps(body))
    return gate


def test_a_decision_receipt_that_names_its_own_approved_block_is_green(tmp_path):
    _decision(tmp_path, "101010",
              {"tl_approval": "APPROVED:cpu-kv-budget",
               "approved": {"id": "cpu-kv-budget"}})
    assert crs._decision_self_receipt_unbound(tmp_path) == []


def test_a_decision_receipt_naming_another_proposal_is_reported(tmp_path):
    _decision(tmp_path, "236001",
              {"tl_approval": "APPROVED:scheduler-stats-counters",
               "approved": {"id": "cpu-kv-budget"}})
    problems = crs._decision_self_receipt_unbound(tmp_path)
    assert len(problems) == 1
    assert "scheduler-stats-counters" in problems[0]


def test_a_decision_receipt_with_no_approved_block_is_reported(tmp_path):
    _decision(tmp_path, "236002",
              {"tl_approval": "APPROVED:c7docs", "approved": None})
    problems = crs._decision_self_receipt_unbound(tmp_path)
    assert len(problems) == 1
    assert "names no proposal" in problems[0]


def test_a_decision_signoff_value_is_left_to_the_artifact_reader(tmp_path):
    _decision(tmp_path, "101010",
              {"tl_approval": "NONE (TL selected no proposal)",
               "approved": {"id": "cpu-kv-budget"}})
    assert crs._decision_self_receipt_unbound(tmp_path) == []


def test_a_decision_with_no_receipt_at_all_is_not_judged(tmp_path):
    _decision(tmp_path, "101010", {"approved": {"id": "cpu-kv-budget"}})
    assert crs._decision_self_receipt_unbound(tmp_path) == []


def test_the_one_decision_receipt_with_no_approved_block_is_grandfathered():
    # Pinned by run id: the record is the only one that checks and disagrees,
    # and the archive is append-only.
    assert crs.DECISION_RECEIPT_GRANDFATHERED == frozenset({"080544"})
    assert crs._decision_self_receipt_unbound(ROOT) == []


def _bare_verdicts_by_time():
    """The archive's bare tl_signoff verdicts, ordered by the ledger's clock."""
    gates = ROOT / "benchmarks" / "results" / "gates"
    ledger = ROOT / "benchmarks" / "ledger"
    rows = []
    for path in sorted(gates.glob("*/no_gate.json")):
        try:
            record = json.loads(path.read_text())
        except ValueError:
            continue
        signoff = record.get("tl_signoff") if isinstance(record, dict) else None
        if not isinstance(signoff, str) or signoff.strip().upper() not in ("APPROVED", "REJECTED"):
            continue
        try:
            created = json.loads((ledger / f"{path.parent.name}.json").read_text())["created_at"]
        except (OSError, ValueError, KeyError):
            continue
        rows.append((created, path.parent.name, signoff.strip().upper()))
    return sorted(rows)


def test_the_bare_signoff_verdict_is_one_epoch_not_a_convention():
    # 84 REJECTED + 17 APPROVED, and the 17 are one contiguous run: the field
    # held the approval verb for about four hours and the cycle verb otherwise.
    rows = _bare_verdicts_by_time()
    approved = [row for row in rows if row[2] == "APPROVED"]
    assert len(approved) == 17
    assert len(rows) == 101
    start, end = approved[0][0], approved[-1][0]
    inside = [row for row in rows if start <= row[0] <= end]
    assert inside == approved, "the APPROVED verdicts are not one contiguous window"


def test_a_verdict_rule_would_have_to_carve_out_that_epoch():
    # Both sides of the window write REJECTED, so no anchor distinguishes them
    # and no rule is written: the reader leaves bare verdicts unbound.
    rows = _bare_verdicts_by_time()
    start = [row for row in rows if row[2] == "APPROVED"][0][0]
    end = [row for row in rows if row[2] == "APPROVED"][-1][0]
    outside = [row for row in rows if not (start <= row[0] <= end)]
    assert outside and all(row[2] == "REJECTED" for row in outside)
    assert start == "2026-12-16T15:45:00+08:00"
    assert end == "2026-12-16T19:34:00+08:00"
