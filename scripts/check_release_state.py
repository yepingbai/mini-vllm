"""Assert one published cycle really landed: ledger <-> versions <-> prerelease.

Read-only; safe from any bench branch (the branch is reported, never asserted).
Run after ``prelease_publish.py`` + ``git push origin prerelease``; before that
push it MUST exit 1 ("publish push not landed yet?") -- that is the go-push signal.

"Accepted" is not trusted from the row: it is re-derived with the canonical
predicate (``accepted_cycle`` in ``benchmarks/make_dashboard.py``) over
``load_cycles`` output, so the count is exactly what the dashboard and the
immutable ``versions/vNNN`` bundles were built from.  The cumulative chain is
recomputed from the ledger and compared with the dashboard summary and with
every version manifest, because the chain is the number that multiplies every
headline forever: a tampered ``perf_index`` keeps the accepted *count* at 8 while
silently moving the chain.

That comparison proves the chain is *consistent* across artifacts, not that it is
*true*: every artifact is generated from the same ``perf_index`` scalar, so a
coherently re-published tamper agrees with itself.  The scalar is therefore
re-derived from the row's own ``metrics`` too, with the formula the gate applies
(``RELEASE_STANDARD.md:205``, ``run_gate.py:250``): the geometric mean of the
three case ratios.  A row is refused when its ratios are missing or when they
imply a different number than the one it records.

``accuracy`` is checked the same way: the gate's ``G2_accuracy`` flag is the
row's own assertion, so an accepted row whose recorded ``exact``/``total`` pair is
not a clean sweep (or is not a pair of case counts at all) is refused instead of
silently multiplying the chain.
"""

from __future__ import annotations

import argparse, csv, hashlib, json, math, os, re, subprocess, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.make_dashboard import CASES, load_cycles  # noqa: E402
from scripts.ledger_integrity import LedgerIntegrityError  # noqa: E402

DECISIONS = {"accepted", "rejected", "inconclusive", "timeout", "skipped"}
GATES = {"G0_scope", "G1_tests", "G2_accuracy", "G3_performance", "G4_reproducibility",
         "G5_review", "G6_merge"}
# The first accepted row that actually carries G1_tests=true is 172002
# (2026-11-30T17:26:54+0800); the seven earlier accepted rows predate the
# recorder writing the flag at all and stay grandfathered as None.
TEST_EVIDENCE_SINCE = "2026-11-30T17:00:00"
# The four accepted rows that predate the receipt contract: the writer's own
# docstring names exactly these (``record_ledger.signoff_format_error``), and
# their ``tl_signoff`` is the prose the recorder accepted at the time
# ("APPROVED_ONE", "approved: only lever...", ...).  Grandfathering them by
# run_id is the narrowest reading of an append-only archive: the rule binds
# every row written after the contract, and cannot retro-fail rows the writer
# of that era could not have written any other way.
SIGNOFF_GRANDFATHERED = frozenset({"033005", "082254", "091641", "172002"})
# The paths whose modification makes a throughput number meaningless
# (``check_evidence.GATE_TIMED_ROOTS``).  A row that carries both a
# ``timed_path_untouched: true`` claim and a ``changed_files`` list naming one of
# these is contradicting itself, and no reader paid attention until now.
TIMED_ROOTS = ("mini_vllm", "benchmarks/bench_gate.py", "scripts/run_gate.py",
               "benchmarks/golden")
# Two archived rows claim the timed path was untouched while citing a file under
# ``mini_vllm/``: 155631 (server/api_server.py, protocol.py) and 233002
# (utils/loader.py).  Both are ``rejected`` with perf_index 1.0, i.e. they carry
# the claim without ever making a throughput claim, and the archive is
# append-only -- so the rule binds rows written after it and these two stay
# grandfathered by run_id.
TIMED_PATH_GRANDFATHERED = frozenset({"155631", "233002"})
# The three accepted rows that predate the *approval* contract: the writer's
# own docstring (``record_ledger.approval_format_error``) names exactly these --
# 172002 and 082254 carry a bare proposal id, 033005 carries "APPROVED_ONE".
# Note this is not the signoff set: 091641 passes the approval rule while its
# signoff is prose, and 033005 fails approval while its signoff is prose too.
# Grandfathering by run_id is the narrowest reading of an append-only archive.
APPROVAL_GRANDFATHERED = frozenset({"033005", "082254", "172002"})
# The gate artifacts whose own approval receipt names a proposal their
# ``proposals_decision.json`` never approved.  Three copied a neighbouring
# cycle's winning id (``232002-r4``/``233311``/``234002-r2`` all name
# ``scheduler-stats-counters``, which is 231003's), three name
# ``preempt-self-vs-tail`` while their decision file approved a stop-string
# proposal (``171700``/``175249``/``181154``).  Both are the same shape: the
# receipt half of a no_gate record was copied from another run and nothing ever
# compared it with the filing record.  The archive is append-only, so the six
# stay grandfathered by run_id and the rule binds what is written after it.
# It pins the *value* as well as the run: a blanket per-run skip would hide any
# new or re-filed receipt inside those six, so the exemption is "this run once
# filed this exact foreign id", and anything else written there is still read.
ARTIFACT_APPROVAL_GRANDFATHERED = {
    "171700": "preempt-self-vs-tail",
    "175249": "preempt-self-vs-tail",
    "181154": "preempt-self-vs-tail",
    "232002-r4": "scheduler-stats-counters",
    "233311": "scheduler-stats-counters",
    "234002-r2": "scheduler-stats-counters",
}
# The signoff half of those same six no_gate records, which is the field's real
# population and not a proposal receipt at all.  ``tl_signoff`` carries
# ``SIGNED:<x>`` on 350 artifacts, and x names the cycle's own run id 299 times
# and its decision's approved proposal 45 times -- two conventions, one field.
# Six name neither: 171700/175249/181154 write ``SIGNED:165452`` and
# 232002-r4/233311/234002-r2 write ``SIGNED:231003``, i.e. the run id of the
# neighbouring cycle whose *approval* receipt the same record copied.  That is
# an independent witness for the six above rather than a new defect, and the
# archive is append-only, so they are grandfathered by value here too: the
# exemption is "this run once signed this exact foreign run", not the run.
ARTIFACT_SIGNOFF_GRANDFATHERED = {
    "171700": "165452",
    "175249": "165452",
    "181154": "165452",
    "232002-r4": "231003",
    "233311": "231003",
    "234002-r2": "231003",
}
# The one decision file whose own approval receipt names a proposal its
# ``approved`` block never recorded (``approved`` is null): an approval with no
# approved block.  Append-only archive, so the row is grandfathered by run id
# and the rule binds what is written after it.
DECISION_RECEIPT_GRANDFATHERED = frozenset({"080544"})
# The boundary is an instant, not a string prefix.  Compared as text, a row
# with no ``created_at`` at all collapses to ``""`` and sorts before every
# boundary; so does a genuine UTC spelling of an instant *after* it
# (``2026-11-30T10:00:00Z`` is 18:00+08:00).  Both silently switched the
# obligation off, which is the one direction this check must never fail.
_TEST_EVIDENCE_BOUNDARY = datetime.fromisoformat(TEST_EVIDENCE_SINCE).replace(
    tzinfo=timezone(timedelta(hours=8)))


def _before_test_boundary(created_at) -> bool:
    """True only for a stamp that proves the row predates the boundary.

    Missing, empty, non-string, offset-less and unparseable stamps all return
    False: an unreadable timestamp is not evidence of age, so the row is
    judged rather than grandfathered.
    """
    if not isinstance(created_at, str) or not created_at.strip():
        return False
    text = created_at.strip()
    if len(text) > 5 and text[-5] in "+-" and text[-4:].isdigit():
        text = f"{text[:-2]}:{text[-2:]}"  # %z writes +0800; 3.10 needs the colon
    try:
        stamp = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return False
    if stamp.tzinfo is None:
        return False  # no offset => cannot be placed against a +0800 boundary
    return stamp < _TEST_EVIDENCE_BOUNDARY


def _accepted_without_test_evidence(cycles) -> list[str]:
    """Accepted rows after the boundary must carry ``G1_tests is True``.

    ``bad_gates`` below re-checks only G2/G3, so a row accepted while its unit
    suite was red (``G1_tests: false``) or never ran (``None``) still multiplied
    the chain and shipped in a bundle.  Legacy rows before the recorder wrote
    the flag are exempt by timestamp, not by run_id (run_ids are clock-shaped
    but not monotonic across days).
    """
    bad: list[str] = []
    for cycle in cycles:
        if cycle["decision"] != "accepted":
            continue
        if _before_test_boundary(cycle.get("created_at")):
            continue
        gates = cycle["gates"] if isinstance(cycle["gates"], dict) else {}
        if gates.get("G1_tests") is not True:
            bad.append(f"{cycle['run_id']}: G1_tests={gates.get('G1_tests')!r} on an "
                       f"accepted row created at/after {TEST_EVIDENCE_SINCE}")
    return bad

def _accepted_test_evidence_unbound(cycles, entries, root: Path) -> list[str]:
    """A ``G1_tests: True`` square must be re-derivable from the cited artifact.

    ``_accepted_without_test_evidence`` above only asks whether the *row* says
    True.  The flag is written once by ``record_ledger`` from
    ``Path(comparison).parent / "pytest.json"`` and no reader ever opens that
    file again, so a True square is a claim with no witness.  Here the writer's
    own tri-state parser is replayed over the writer's own path, and only a
    green verdict certifies the square: ``None`` -- missing, unreadable,
    skipped or zero-collection -- leaves the claim unbound, because that is
    exactly what the writer records as ``None``, never as ``True``.
    """
    from scripts.record_ledger import tests_passed  # the writer's own tri-state

    bad: list[str] = []
    for cycle in cycles:
        if cycle["decision"] != "accepted":
            continue
        gates = cycle["gates"] if isinstance(cycle["gates"], dict) else {}
        if gates.get("G1_tests") is not True:
            continue  # the boundary check above owns every other value
        row = entries.get(cycle["run_id"]) or {}
        cited = row.get("gate_artifact")
        if isinstance(cited, str) and cited:
            artifact = Path(cited)
            stamp = (artifact if artifact.is_absolute() else root / artifact).parent / "pytest.json"
        else:
            # Rows recorded before gate_artifact was stamped still name their
            # cycle by run_id; the gate directory convention is all they have.
            stamp = root / "benchmarks/results/gates" / cycle["run_id"] / "pytest.json"
        # Lexical containment is not evidence.  ``stamp.is_relative_to(root)``
        # compares path *parts*, so ``gates/1/../../../../outside`` (or an
        # absolute citation, or a symlinked stamp) reads a green file outside
        # the archive while still printing a repo-relative label.  Resolve both
        # sides -- /home/lucasbai is an alias of /data/home/lucasbai here, so a
        # one-sided resolve would call a legitimate in-repo stamp foreign -- and
        # let a failed containment mean "unbound", never "certified".
        try:
            resolved = stamp.resolve()
            label = str(resolved.relative_to(root.resolve()))
        except (OSError, RuntimeError, ValueError):
            # Outside the archive (ValueError), or unresolvable: a symlink cycle
            # raises RuntimeError on 3.11/3.12 and OSError on 3.13.  Both are
            # reported, never raised -- an uncaught error here would abort main()
            # and replace the release go/no-go report with a crash.
            resolved, label = None, str(stamp)
        try:
            verdict = (tests_passed(json.loads(resolved.read_text(encoding="utf-8")))
                       if resolved is not None else None)
        except (OSError, ValueError):
            verdict = None
        if verdict is not True:
            bad.append(f"{cycle['run_id']}: G1_tests=true but {label} does not report a "
                       f"green suite (verdict={verdict!r})")
    return bad


def _timed_path_contradiction(entries) -> list[str]:
    """A row must not claim the timed path was untouched while citing it.

    ``timed_path_untouched`` is the field that says "no file under
    ``check_evidence.GATE_TIMED_ROOTS`` changed, so the tok/s number is
    comparable".  ``check_release_state.py`` never read it, and neither did any
    other reader: 27 rows carry the claim and nothing compares it against the
    same row's ``changed_files``.  The contradiction is decidable from the row
    alone -- no external truth, no tolerance -- so it costs nothing to judge.
    A row that does not carry the claim is not judged: the field is a later
    convention (no accepted row carries it) and an absent claim is not a lie.
    """
    bad: list[str] = []
    for run, row in sorted(entries.items()):
        if not isinstance(row, dict) or row.get("timed_path_untouched") is not True:
            continue
        if run in TIMED_PATH_GRANDFATHERED:
            continue
        changed = row.get("changed_files")
        if not isinstance(changed, list):
            continue
        cited = [path for path in changed
                 if isinstance(path, str)
                 and any(path == root or path.startswith(root + "/") for root in TIMED_ROOTS)]
        if cited:
            bad.append(f"{run}: timed_path_untouched=true but changed_files cites "
                       f"{', '.join(cited[:3])}"
                       + (f" (+{len(cited) - 3} more)" if len(cited) > 3 else ""))
    return bad


def _accepted_approval_unbound(cycles, entries) -> list[str]:
    """G0: the approval on an accepted row must name that row's own proposal.

    ``G0_scope`` is stored as ``bool(tl_approval)``, so any non-empty token --
    ``yes``, ``NONE``, ``APPROVED:<a sibling proposal>`` -- freezes
    ``G0_scope: true`` into a row that can never be rewritten, and until this
    check nothing downstream re-read the field at all: ``G1``/``G5``/
    ``perf_index``/``timed_path_untouched`` each got a reader in the preceding
    rounds, and this was the last gate bit on the release path that could be
    true without evidence.  The writer already implements the rule
    (``record_ledger.approval_format_error``); replaying that function keeps one
    definition of the contract instead of two that can drift.
    """
    from scripts.record_ledger import approval_format_error  # the writer's own rule

    bad: list[str] = []
    for cycle in cycles:
        if cycle["decision"] != "accepted":
            continue
        run = cycle["run_id"]
        if run in APPROVAL_GRANDFATHERED:
            continue
        row = entries.get(run) or {}
        proposal = row.get("proposal_id")
        proposal = proposal if isinstance(proposal, str) else ""
        approval = row.get("tl_approval")
        if not isinstance(approval, str):
            # A hand-edited row can carry a number, a list or null here; an
            # unreadable receipt is not an approval, so report it rather than
            # letting the writer's ``.strip()`` crash the diagnostic.
            bad.append(f"{run}: G0_scope approval is not a string "
                       f"({type(approval).__name__}: {approval!r})")
            continue
        error = approval_format_error(approval, proposal)
        if error:
            bad.append(f"{run}: {error}")
    return bad


def _tl_proposal_unbound(entries) -> list[str]:
    """A row that records which proposal the TL approved must record its own.

    ``tl_proposal_id`` is a second, legacy spelling of the approval binding: it
    names the proposal the reviewer is claimed to have approved, *beside*
    ``tl_approval``, and nothing read it.  The five rows that carry it
    (194116/195210/200009/201007/202011) are all ``rejected`` and all name
    their own proposal -- so this rule costs the archive nothing today, and the
    shape it forbids is the one A220 exists for on the decision file: a row
    that certifies somebody else's proposal as approved here.

    ``tl_approved`` is deliberately not judged: it is the boolean half of the
    same pair, and the id is the part that can name a foreign row, so reading
    one field keeps the rule about the thing that can be wrong.  A non-string id
    is reported rather than coerced, because ``12`` and ``["x"]`` are not
    spellings of a proposal, and so is a blank one: ``"" == ""`` would make a
    row with no ``proposal_id`` and a whitespace id compare equal, which is the
    shape that switched the rule off when it was first written.

    What this rule does *not* catch, stated here because it is in the same five
    rows: every one of them also carries ``tl_approval: "APPROVED:warn-census"``
    -- 193249's proposal, not their own -- with ``tl_approved: true``.  That is
    the approval half, and ``_accepted_approval_unbound`` only judges accepted
    rows by design (194 rejected rows carry a ``G0_scope`` square they never
    made, and reading them would red the archive for a claim it never stated).
    The five are tabulated in ``docs/CYCLE_RUNBOOK.md:1594-1628``.  The field
    also lives in 436 ``gates/*/no_gate.json`` artifacts, three of which name a
    foreign proposal outright (232002-r4, 233311, 234002-r2 all name
    ``scheduler-stats-counters``) and no arm reads that population at all --
    that is the next reader, and it is an artifact-side rule, not this one.
    """
    bad: list[str] = []
    for run, row in sorted(entries.items()):
        if not isinstance(row, dict):
            # ``load()`` maps a non-object to ``{}``, so ``main()`` cannot reach
            # this; a different caller can, and silently skipping it would be
            # the same fail-open the blank case was.
            bad.append(f"{run}: ledger entry is not a JSON object "
                       f"({type(row).__name__})")
            continue
        if "tl_proposal_id" not in row:
            continue
        recorded = row.get("tl_proposal_id")
        own = row.get("proposal_id")
        own = own.strip() if isinstance(own, str) else ""
        if not isinstance(recorded, str):
            bad.append(f"{run}: tl_proposal_id is not a string "
                       f"({type(recorded).__name__}: {recorded!r})")
        elif not recorded.strip():
            bad.append(f"{run}: tl_proposal_id is blank, so it names no proposal")
        elif recorded.strip() != own:
            bad.append(f"{run}: tl_proposal_id names {recorded.strip()!r} but the "
                       f"row's own proposal_id is {own!r}")
    return bad


def _approved_id_of(decision):
    """The proposal id a ``proposals_decision.json`` says the TL approved."""
    if not isinstance(decision, dict):
        return None
    approved = decision.get("approved")
    if isinstance(approved, str):
        return approved.strip() or None
    if isinstance(approved, dict):
        name = approved.get("id")
        if isinstance(name, str) and name.strip():
            return name.strip()
    return None


def _approval_id_of(value):
    """The proposal id in an ``APPROVED:<id>`` receipt, or None for other forms.

    Case, surrounding space and the colon's width are all spelling, not
    meaning: the writer's own receipt check strips before it compares, so a
    reader that only accepts ``APPROVED:`` exactly would accept a receipt the
    writer wrote and never read it.  ``SIGNED:`` and the ``NO_LANE_APPROVED``
    states are not approval ids and return None.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    head, sep, tail = text.partition(":")
    if sep == "":
        head, sep, tail = text.partition("\uff1a")
    if sep == "" or head.strip().upper() != "APPROVED":
        return None
    return tail.strip()


def _decision_approval(decision):
    """(state, id) for a decision file: 'absent' | 'named' | 'malformed'."""
    if not isinstance(decision, dict) or "approved" not in decision:
        return "absent", None
    approved = decision["approved"]
    if approved is None:
        return "absent", None
    if isinstance(approved, str):
        name = approved.strip()
        return ("named", name) if name else ("malformed", None)
    if isinstance(approved, dict):
        if "id" not in approved:
            return "malformed", None
        name = approved["id"]
        if isinstance(name, str) and name.strip():
            return "named", name.strip()
        return "malformed", None
    return "malformed", None


def _artifact_tl_proposal_unbound(root) -> list[str]:
    """A no_gate receipt must name the proposal its own decision filed.

    ``gates/<run>/no_gate.json`` states two halves of one fact: ``tl_approval``/
    ``tl_proposal_id`` (the receipt) and ``approved_proposal`` (the prose
    summary), and ``proposals_decision.json`` beside it is the record of what
    was actually approved.  ``_tl_proposal_unbound`` binds the same field on the
    *ledger* side, but the field's real population is here: 436 gate artifacts
    carry ``tl_proposal_id`` and no arm read the receipt at all.

    The anchor was the hard part and it is the decision file, not either prose
    field: anchored on ``approved_proposal`` the rule binds 427 artifacts and
    reds 10, seven of which carry a *lane label* (``lane8``) in that field;
    anchored on ``proposals.approved`` it binds 216 and catches none of the real
    ones.  Anchored here it binds 426 and reds exactly 6, every one of them a
    receipt copied from another cycle.

    Two receipts, read independently.  The pair is checked field by field so
    that a bad ``tl_proposal_id`` cannot hide a bad ``tl_approval`` or the
    reverse: an artifact is bound if it carries *either* receipt.  That
    widening closes a latent hole rather than a live one -- 56 artifacts carry
    an approval receipt and no id receipt, but none of them has a decision file
    that names an approved proposal, so the bindable count stays 426 and the
    same six are still the only breaks.  The two siblings also agree wherever
    both are present (0 of 428 disagree), which is why binding the second one
    costs nothing and there is nothing to arbitrate when they do disagree.

    The accepted sibling ``gates/<run>/gate.json`` carries the same receipt and
    no arm read it at all: 15 accepted artifacts (the cycles that actually
    merged) name a proposal there, 14 of them with no decision file beside them,
    so their anchor is their own ``approved_proposal``.  On the no_gate side that
    field is a lane label seven times and must never be an anchor; here it is the
    proposal id, and the decision file still wins when there is one.

    Absence is not judged, and that is a measured decision rather than a
    shortcut: 197 artifacts have a decision file that names an approved id and
    carry none of the four receipt fields at all.  They are not an early era --
    they span 000053 to 235003, all carry ``cycle``, ``pytest.json`` and a
    reason, and their ``approved_proposal`` is a prose sentence describing the
    change rather than a proposal name.  Their schema simply has no receipt
    slot, so a "must carry one" rule would red 197 well-formed rows; the honest
    rule is the one written here, which binds a receipt where one exists.

    The signoff is a third receipt and it is not a proposal receipt at all:
    ``tl_signoff`` carries ``SIGNED:<x>`` on 350 artifacts, where x is the run's
    own id 299 times and its decision's approved proposal 45 times.  One field,
    two conventions, so it gets two anchors rather than the approval anchor: a
    signoff may name its cycle or the thing it approved, and anything else is a
    receipt copied from a neighbouring cycle.  Six name neither --
    ``SIGNED:165452`` on 171700/175249/181154 and ``SIGNED:231003`` on
    232002-r4/233311/234002-r2 -- and those handful are the *same six* rows
    whose approval receipt was copied, which makes the signoff a second
    witness to one defect instead of six new ones.  They stay grandfathered by
    value.  Reading it costs nothing: with the exemption in place the reader
    binds 350 signoffs and reds 0.

    The same slot also carries bare verdicts -- 84 ``REJECTED`` and 17
    ``APPROVED`` -- and those are not read, for a reason that is measured
    rather than stylistic.  Ordered by the ledger's own ``created_at`` they are
    not two conventions in parallel but one window in sequence: the last
    ``REJECTED`` before the window is 145812 (2026-12-16T15:02), then
    152522..192448 (15:45 to 19:34, 17 consecutive cycles) all write
    ``APPROVED`` beside an ``APPROVED:<proposal>`` approval, and from 032353
    (2026-12-17T03:32) every one of them writes ``REJECTED`` again.  So for
    about four hours the field held the *approval* verb and everywhere else the
    *cycle* verb, all rows otherwise identical.  A verdict rule would therefore
    have to carve out an epoch, which is the failure §7.552.1 names: a horizon
    used to *judge* rather than to count.  The honest reading is that a bare
    verdict is unbound, and this paragraph is the record of why.

    An artifact with no decision file, or a decision file that names no
    approved proposal at all, is skipped: the archive has 340 of those and none
    states what would be violated.  A decision file whose ``approved`` is
    present but names nothing is not skipped -- that is a malformed record, and
    it would silently switch the rule off for its run.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for artifact in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        run = artifact.parent.name
        kind = artifact.name
        try:
            record = load(artifact)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        receipts: list[tuple[str, str]] = []
        recorded = record.get("tl_proposal_id")
        if recorded is not None:
            if not isinstance(recorded, str):
                bad.append(f"{run}: {kind} tl_proposal_id is not a proposal "
                           f"name ({type(recorded).__name__}: {recorded!r})")
            elif not recorded.strip():
                bad.append(f"{run}: {kind} tl_proposal_id is blank")
            else:
                receipts.append(("tl_proposal_id", recorded.strip()))
        approval = record.get("tl_approval")
        if approval is not None:
            if not isinstance(approval, str):
                bad.append(f"{run}: {kind} tl_approval is not a receipt "
                           f"({type(approval).__name__}: {approval!r})")
            else:
                named = _approval_id_of(approval)
                if named == "":
                    bad.append(f"{run}: {kind} tl_approval is APPROVED: with "
                               f"no proposal name")
                elif named is not None:
                    receipts.append(("tl_approval", named))
        signoffs: list[str] = []
        signoff = record.get("tl_signoff")
        if isinstance(signoff, str) and signoff.strip().upper().startswith("SIGNED"):
            named = signoff.split(":", 1)[1].strip() if ":" in signoff else ""
            if named:
                signoffs.append(named)
        if not receipts and not signoffs:
            continue
        try:
            decision = load(artifact.parent / "proposals_decision.json")
        except (OSError, ValueError):
            decision = None
        state, approved = _decision_approval(decision)
        if state == "absent" and kind == "gate.json":
            prose = record.get("approved_proposal")
            # Only an id-shaped token can be an anchor.  The no_gate side shows
            # what happens without this guard: seven artifacts write a lane
            # label in the prose field, and a prose anchor there manufactures
            # violations out of a formatting convention.
            if isinstance(prose, str) and prose.strip() and not any(
                    c.isspace() for c in prose.strip()):
                state, approved = "named", prose.strip()
        foreign = ARTIFACT_SIGNOFF_GRANDFATHERED.get(run)
        for named in signoffs:
            # Two conventions in one field, so two anchors: the cycle's own run
            # id (299 artifacts) or the proposal its decision approved (45).
            # Anything else is a receipt copied from a neighbouring run.
            if named == run or (state == "named" and named == approved):
                continue
            if foreign is not None and named == foreign:
                continue
            bad.append(f"{run}: {kind} tl_signoff names {named!r}, which is "
                       f"neither this run nor the proposal its decision "
                       f"approved ({approved!r})")
        if state == "malformed":
            bad.append(f"{run}: proposals_decision.json approved names no proposal, "
                       f"so its receipt cannot be bound")
            continue
        if state == "absent":
            continue
        grandfathered = ARTIFACT_APPROVAL_GRANDFATHERED.get(run)
        for field, named in receipts:
            if grandfathered is not None and named == grandfathered:
                continue
            if named != approved:
                bad.append(f"{run}: {kind} {field} names {named!r} but its own "
                           f"decision approved {approved!r}")
    return bad


def _decision_self_receipt_unbound(root) -> list[str]:
    """A decision file's own approval receipt must name its own approved block.

    ``proposals_decision.json`` is the record the artifact readers anchor on,
    and 79 of the 966 carry their own ``tl_approval`` receipt -- the TL's
    answer written beside the ``approved`` block it produced.  No arm compared
    the two halves of that one file: ``_artifact_tl_proposal_unbound`` reads
    the *artifact*, ``_tl_proposal_unbound`` reads the *ledger row*, and the
    file that both of them trust was never checked against itself.

    It is consistent where it can be checked: 62 receipts name the id their
    ``approved`` block names.  Sixteen are not approval receipts at all -- a
    bare ``NONE`` or ``NONE (TL selected ...)``, i.e. a signoff verdict -- and
    those belong to the artifact readers, which own that convention.  The one
    that does check and does not agree is ``080544``, whose receipt says
    ``APPROVED:c7docs`` while ``approved`` is null: an approval recorded with
    no approved block, so the link between the TL's answer and what it
    answered for is missing from the record itself.  That is the failure this
    rule exists to catch, and it is the only one in the archive; the archive is
    append-only, so it is grandfathered by run id.

    Absence is not judged: the 887 decision files with no receipt at all
    predate the field or record the answer only in their ``approved`` block.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for path in sorted(gates.glob("*/proposals_decision.json")):
        run = path.parent.name
        try:
            record = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        receipt = record.get("tl_approval")
        if receipt is None:
            continue
        if not isinstance(receipt, str):
            bad.append(f"{run}: proposals_decision.json tl_approval is not a "
                       f"receipt ({type(receipt).__name__}: {receipt!r})")
            continue
        named = _approval_id_of(receipt)
        if named is None:
            continue
        if named == "":
            bad.append(f"{run}: proposals_decision.json tl_approval is "
                       f"APPROVED: with no proposal name")
            continue
        state, approved = _decision_approval(record)
        if state == "named" and named == approved:
            continue
        if run in DECISION_RECEIPT_GRANDFATHERED:
            continue
        if state == "named":
            bad.append(f"{run}: proposals_decision.json tl_approval names "
                       f"{named!r} but its own approved block names {approved!r}")
        else:
            bad.append(f"{run}: proposals_decision.json tl_approval names "
                       f"{named!r} but its own approved block names no proposal")
    return bad


def _artifact_identifier_unbound(root) -> list[str]:
    """An artifact must name the run whose directory it sits in.

    Every gate artifact stamps ``cycle`` and/or ``run_id``, and the directory it
    lives in is the run it belongs to.  No arm compared the two: the readers
    read receipts, verdicts and changed files out of these records, but an
    artifact copied into a neighbour's directory would keep answering questions
    as if it were that neighbour.  The archive already has this failure class on
    the receipt side -- six artifacts carry an approval receipt copied from a
    neighbouring cycle -- so the identifier is worth binding for the same
    reason.

    The comparison is by *value*, not spelling.  1315 artifacts stamp an
    identifier and all 1315 agree; five of them agree numerically rather than
    textually (``run_id: 2`` in 000002, and four bare integers in
    204130/205315/234625/235159 where the directory name is the same digits as
    text).  A textual rule would red those five for a type drift that says
    nothing about identity, so a numeric spelling is compared as a number: the
    identifier must denote this directory, and how it is spelled is not the
    claim.  An artifact that stamps neither field is not judged.

    A non-string, non-integer identifier is reported: ``true`` and ``["000002"]``
    are not spellings of a run id, and coercing them would make the rule fire on
    a value that no writer produces.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for artifact in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        run = artifact.parent.name
        try:
            record = load(artifact)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        for field in ("cycle", "run_id"):
            stated = record.get(field)
            if stated is None:
                continue
            if isinstance(stated, bool) or not isinstance(stated, (str, int)):
                bad.append(f"{run}: {artifact.name} {field} is not a run "
                           f"identifier ({type(stated).__name__}: {_text(stated)})")
                continue
            text = stated.strip() if isinstance(stated, str) else str(stated)
            if text == run:
                continue
            if text.isdigit() and run.isdigit() and int(text) == int(run):
                continue
            bad.append(f"{run}: {artifact.name} {field} names {text!r}, which is "
                       f"not this artifact's own run")
    return bad


def _artifact_suite_citation_unbound(root) -> list[str]:
    """An artifact's test-suite citation must resolve inside its own run directory.

    Both the ledger row and the gate artifact point at the suite that licensed
    the round: the row through ``test_suite.artifact`` and the artifact through
    the same key.  The row's pointer is bounded to the archive; the artifact's
    was not bounded to anything.  Measured: 1082 artifacts cite a suite, every
    citation is a relative path, and every one of them resolves inside its own
    run directory, so the rule costs nothing today.  What it forbids is a run
    quoting a neighbour's suite -- the copy failure that already exists on the
    receipt side.

    Not judged: ten artifacts keep ``test_suite`` as a prose string and four
    cite an empty string.  Both are absences, not citations; demanding a
    citation would red records older than the field and rewrite evidence to fit
    a parser.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for artifact in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        run = artifact.parent.name
        try:
            record = load(artifact)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        suite = record.get("test_suite")
        if not isinstance(suite, dict):
            continue
        cited = suite.get("artifact")
        if cited is None or (isinstance(cited, str) and not cited.strip()):
            continue
        if not isinstance(cited, str):
            bad.append(f"{run}: {artifact.name} test_suite.artifact is not a path "
                       f"({type(cited).__name__}: {_text(cited)})")
            continue
        path = Path(cited)
        candidates = ([path] if path.is_absolute()
                      else [artifact.parent / path, Path(root) / path])
        resolved = next((c for c in candidates if c.exists()), None)
        if resolved is None:
            bad.append(f"{run}: {artifact.name} cites a test suite that is not in "
                       f"the archive ({cited})")
            continue
        try:
            inside = resolved.resolve().parent == artifact.parent.resolve()
        except OSError:
            inside = False
        if not inside:
            bad.append(f"{run}: {artifact.name} cites a suite outside its own run "
                       f"directory ({cited})")
    return bad


RECORD_SHAPES = ("pytest.json", "proposals.json", "proposals_decision.json")


def _record_identifier_unbound(root) -> list[str]:
    """The other records a run leaves behind must also name that run.

    The binding above reads the gate artifact; a run directory holds three more
    records that stamp the same identifier -- the suite it cites and the two
    proposal files -- and those shapes were left unread.  Measured: 249 suites,
    237 proposal files and 767 decision files stamp ``cycle``/``run_id``, every
    one of them denotes its own directory, and three suites agree numerically
    rather than textually.  The comparison is the same one, by value: the
    identifier must denote this directory and the spelling is not the claim.

    Not judged: records that stamp neither field (1066 suites, 11 proposal
    files, 211 decision files) predate the key.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for shape in RECORD_SHAPES:
        for record_path in sorted(gates.glob(f"*/{shape}")):
            run = record_path.parent.name
            try:
                record = load(record_path)
            except (OSError, ValueError):
                continue
            if not isinstance(record, dict):
                continue
            for field in ("cycle", "run_id"):
                stated = record.get(field)
                if stated is None:
                    continue
                if isinstance(stated, bool) or not isinstance(stated, (str, int)):
                    bad.append(f"{run}: {record_path.name} {field} is not a run "
                               f"identifier ({type(stated).__name__}: {_text(stated)})")
                    continue
                text = stated.strip() if isinstance(stated, str) else str(stated)
                if text == run:
                    continue
                if text.isdigit() and run.isdigit() and int(text) == int(run):
                    continue
                bad.append(f"{run}: {record_path.name} {field} names {text!r}, which "
                           f"is not this record's own run")
    return bad


def _decision_membership_unbound(root) -> list[str]:
    """A decision may only name proposals its own proposals file lists.

    ``proposals_decision.json`` names the members it approved and rejected by id;
    ``proposals.json`` in the same directory lists the proposals by id.  No arm
    read the two together, so a decision could approve an id that no lane ever
    proposed -- an invented approval.  Measured: 65 run directories give their
    proposals ids, and every approved and rejected id named in the decision is a
    member of that list (one decision names no approved member).

    Not judged: 144 run directories keep the proposal file as prose without an
    ``id`` key on any entry.  Their decisions name ids the file never spells,
    which is a vocabulary difference, not an invented proposal; demanding ids
    would red records that predate the field.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for decision_path in sorted(gates.glob("*/proposals_decision.json")):
        run = decision_path.parent.name
        proposals_path = decision_path.parent / "proposals.json"
        if not proposals_path.exists():
            continue
        try:
            decision = load(decision_path)
            proposals = load(proposals_path)
        except (OSError, ValueError):
            continue
        if not isinstance(decision, dict) or not isinstance(proposals, dict):
            continue
        entries = proposals.get("proposals")
        if not isinstance(entries, list):
            continue
        members = {entry["id"] for entry in entries
                   if isinstance(entry, dict) and isinstance(entry.get("id"), str)}
        if not members:
            continue
        approved = decision.get("approved")
        named = approved.get("id") if isinstance(approved, dict) else approved
        if isinstance(named, str) and named and named not in members:
            bad.append(f"{run}: decision approves {named!r}, which its own "
                       f"proposals file does not list")
        for rejected in decision.get("rejected") or []:
            if not isinstance(rejected, dict):
                continue
            name = rejected.get("id")
            if isinstance(name, str) and name and name not in members:
                bad.append(f"{run}: decision rejects {name!r}, which its own "
                           f"proposals file does not list")
    return bad


def _artifact_metric_unbound(root) -> list[str]:
    """The artifact's headline metric must be the row's headline metric.

    Both files state ``perf_index`` for the same run: the artifact is the gate's
    record and the row is the cycle's.  Every reader took the number from one of
    them and no arm compared the two.  Measured: 1239 pairs state both, 82 rows
    state one -- and the pairs agree to within 7e-8 (``045005`` rounds
    0.9947289307 to six places), which is a spelling of the same measurement,
    not a different one.

    The comparison is numeric with a 1e-6 tolerance for that rounding; anything
    larger is two different measurements wearing the same name.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for artifact in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        run = artifact.parent.name
        row_path = Path(root) / "benchmarks" / "ledger" / f"{run}.json"
        if not row_path.exists():
            continue
        try:
            record = load(artifact)
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict) or not isinstance(row, dict):
            continue
        stated, published = record.get("perf_index"), row.get("perf_index")
        if stated is None or published is None:
            continue
        try:
            stated_value, published_value = float(stated), float(published)
        except (TypeError, ValueError):
            bad.append(f"{run}: {artifact.name} perf_index is not a number "
                       f"({_text(stated)}) beside a row that publishes "
                       f"{_text(published)}")
            continue
        if abs(stated_value - published_value) > 1e-6:
            bad.append(f"{run}: {artifact.name} states perf_index={stated_value} "
                       f"but its ledger row publishes {published_value}")
    return bad


def _artifact_pass_accuracy_unbound(root) -> list[str]:
    """A gate that says it passed must report every case exact.

    ``passed`` is the artifact's verdict and the ``accuracy`` block beside it
    reports how many cases the two arms agreed on (``exact``) out of how many
    ran (``total``).  Nothing read the two together, so an artifact could
    declare a pass while its own accuracy block reports a missed case.

    Measured: exactly 2 artifacts declare a pass and both report ``exact`` 12 of
    ``total`` 12 (082254, 091641); the other 1245 reject and are not judged,
    because a rejection is a statement about the whole gate and not about the
    block.  So the rule is one direction, and it needs no case count: a pass
    must not sit beside a block that disagrees with itself.

    A missing block, a non-dict block, or a non-integer ``exact``/``total`` is
    not judged -- the block states the count or it does not.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for artifact in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        run = artifact.parent.name
        try:
            record = load(artifact)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict) or record.get("passed") is not True:
            continue
        block = record.get("accuracy")
        if not isinstance(block, dict):
            continue
        exact, total = block.get("exact"), block.get("total")
        if isinstance(exact, bool) or isinstance(total, bool):
            continue
        if not isinstance(exact, int) or not isinstance(total, int):
            continue
        if exact != total:
            bad.append(f"{run}: {artifact.name} declares passed=true while its "
                       f"accuracy block reports {exact} of {total} cases exact")
    return bad


def _proposals_single_approval_unbound(root) -> list[str]:
    """A round approves at most one proposal.

    ``proposals.json`` is where the read-only lanes put what they proposed and
    where the TL's decision is first written down: the protocol is one approved
    proposal per round, one variable.  Nothing read the ``status`` field of the
    file itself -- the decision reader compares the decision's ids to the file's
    ids, never how many of them it calls approved -- so a round could mark two
    lanes approved and land one of them while both read as accepted work.

    Measured: 63 files give their entries a status, and 62 of them mark exactly
    one approved (one round marks none); no file marks two.  So the archive
    agrees with the rule today and the rule costs no budget.

    Not judged: the 242 files whose entries carry no ``status`` (the prose
    schema, where a proposal is a sentence, not a record) and the files whose
    body is a bare list or has no ``proposals`` list -- older shapes that
    predate the field (``load`` reports a non-dict document as {}, so a
    list-shaped file never reaches this arm).  A ``status`` that is not a string
    is not judged either.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for path in sorted(gates.glob("*/proposals.json")):
        run = path.parent.name
        try:
            payload = load(path)
        except (OSError, ValueError):
            continue
        entries = payload if isinstance(payload, list) else (
            payload.get("proposals") if isinstance(payload, dict) else None)
        if not isinstance(entries, list):
            continue
        approved = [entry.get("id") for entry in entries
                    if isinstance(entry, dict) and entry.get("status") == "approved"]
        if len(approved) > 1:
            named = ", ".join(_text(item) for item in approved)
            bad.append(f"{run}: proposals.json marks {len(approved)} proposals "
                       f"approved ({named}); a round approves one")
    return bad


def _gate_artifacts_both_unbound(root) -> list[str]:
    """A run's directory holds one verdict file, not two.

    ``no_gate.json`` says the round made no perf claim and ``gate.json`` says it
    ran the gate; they are the two answers to one question, and every reader
    takes whichever it globs first (the metric and verdict arms walk both lists
    in one loop).  If a directory held both, the same round would have two
    verdicts and a reader could disagree with itself depending on iteration
    order.

    Measured: 1367 run directories, none holds both -- 1325 hold one and 42 hold
    neither (their artifacts were never kept, which is a shape rule's business
    and not this one's).  So this is a contradiction check between two files
    that exist, not a demand that either exist.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for directory in sorted(item for item in gates.glob("*") if item.is_dir()):
        if (directory / "no_gate.json").exists() and (directory / "gate.json").exists():
            bad.append(f"{directory.name}: holds both no_gate.json and gate.json; "
                       f"a round has one verdict")
    return bad


def _approved_scope_unbound(root) -> list[str]:
    """The files the TL approved are among the files the round records changing.

    ``proposals_decision.json`` states ``approved_scope`` -- the files the TL
    allowed the round to touch -- and the artifact (or the row, when the
    artifact predates the field) states ``changed_files``.  Both describe the
    same round's work and no arm put them side by side: a round could be
    approved for one file, edit another, and the record would read as a clean
    single-variable round.

    Measured: 35 runs state a string list for both and every approved scope file
    appears among the changed files -- zero exceptions, so the rule costs no
    budget.  Not judged: the far larger set of runs whose decision carries no
    ``approved_scope`` (most of the archive writes the scope into the artifact,
    or into prose) and runs with no verdict artifact or row to compare against.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for path in sorted(gates.glob("*/proposals_decision.json")):
        run = path.parent.name
        try:
            decision = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(decision, dict):
            continue
        scope = decision.get("approved_scope")
        if not isinstance(scope, list) or not scope:
            continue
        if not all(isinstance(item, str) for item in scope):
            continue
        changed = None
        for name in ("no_gate.json", "gate.json"):
            artifact = path.parent / name
            if artifact.exists():
                record = load(artifact)
                candidate = record.get("changed_files") if isinstance(record, dict) else None
                if isinstance(candidate, list):
                    changed = candidate
                    break
        if changed is None:
            row = load(Path(root) / "benchmarks" / "ledger" / f"{run}.json")
            candidate = row.get("changed_files") if isinstance(row, dict) else None
            if isinstance(candidate, list):
                changed = candidate
        if changed is None:
            continue
        missing = [item for item in scope if item not in changed]
        if missing:
            bad.append(f"{run}: the TL approved scope files the round does not "
                       f"record changing: {', '.join(missing[:4])}")
    return bad


def _proposal_ids_unique_unbound(root) -> list[str]:
    """Two proposals in one file cannot share an id.

    Every later reader keys on ``id``: the decision names the ids it approved
    and rejected, and the membership arm holds those names to the set the
    proposal file lists.  A repeated id collapses the set -- one decision would
    read as naming both entries, and a rejection would silently cover the other
    proposal too -- so the file's own keys have to be distinct before any of
    that reading means anything.

    Measured: 297 proposal files state string ids and none repeats one, so the
    archive agrees with the rule and it costs no budget.  Files whose entries
    carry no id (the prose schema) are not judged: there is nothing to collide.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for path in sorted(gates.glob("*/proposals.json")):
        run = path.parent.name
        try:
            payload = load(path)
        except (OSError, ValueError):
            continue
        entries = payload if isinstance(payload, list) else (
            payload.get("proposals") if isinstance(payload, dict) else None)
        if not isinstance(entries, list):
            continue
        seen: dict[str, int] = {}
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            ident = entry.get("id")
            if not isinstance(ident, str):
                continue
            seen[ident] = seen.get(ident, 0) + 1
        repeated = sorted(name for name, count in seen.items() if count > 1)
        if repeated:
            bad.append(f"{run}: proposals.json repeats the id(s) "
                       f"{', '.join(repeated[:4])}; a decision names an id once")
    return bad


def _main_touched_unbound(root) -> list[str]:
    """Nothing in the archive may record that ``main`` was touched.

    The one prohibition that outranks every other rule in the protocol is that a
    cycle never touches ``main``.  Both files carry the field that answers it --
    the artifact's ``main_touched`` and the row's -- and nothing read it: the
    verifier checked which *ref* the branch sits on, never what the round said
    about ``main`` itself.

    Measured: 1155 artifacts and 1388 rows state ``false``; 173 artifacts and 17
    rows state nothing at all (they predate the field); none states ``true``.
    So the archive agrees with the rule today.  A missing or null field is not
    judged -- absence is the schema before the field, not a claim.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    artifacts = sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json")))
    for artifact in artifacts:
        record = load(artifact)
        if isinstance(record, dict) and record.get("main_touched") is True:
            bad.append(f"{artifact.parent.name}: {artifact.name} records main_touched=true")
    for path in sorted((Path(root) / "benchmarks" / "ledger").glob("*.json")):
        row = load(path)
        if isinstance(row, dict) and row.get("main_touched") is True:
            bad.append(f"{path.stem}: the ledger row records main_touched=true")
    return bad


def _row_run_id_names_its_file_unbound(root) -> list[str]:
    """A ledger row's ``run_id`` must name the file the row lives in.

    The ledger is read two ways: the file name is the cycle identifier in every
    index and dashboard link, and ``run_id`` is the identifier inside the record.
    If the two drift, the row is addressed as one cycle and describes another --
    a duplicate under a second key, or a copy of one cycle filed under another
    cycle's name, and no reader that trusts either one alone can see it.

    Measured: 1417 rows state a ``run_id`` and every one of them names its own
    file.

    Every file in the ledger is a row -- all 1417 are named as cycles -- so the
    arm reads the directory, not a pattern.

    Not judged: the rows that state no ``run_id``, and a value that is not a
    string -- absence is the schema before the field, and a number is not a name.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    for path in sorted(ledger.glob("*.json")):
        try:
            row = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        stated = row.get("run_id")
        if not isinstance(stated, str):
            continue
        if stated.strip() != path.stem:
            bad.append(f"{path.stem}: the row states run_id {stated.strip()!r}, which "
                       f"is not the file it lives in")
    return bad


ROW_VERDICT_KINDS = {"no_gate.json": "no_gate", "gate.json": "gate"}


def _row_kind_agreement_unbound(root) -> list[str]:
    """The ledger row and its artifact must agree on what kind of round it was.

    The ledger row is what the dashboard, the trend line and the report read; the
    artifact is what the gate reader reads.  Both say whether the round ran the
    gate, and nothing compared the two statements.  A row calling a gated round
    ``no_gate`` is a passing round filed as a tooling round in every view built on
    rows, while the artifact itself still reads as a gate -- and each file is
    internally fine.

    Measured: 1272 rounds state one of the two roles on the row side beside an
    artifact of that shape, and every row names its artifact's kind.

    Not judged: the 65 older rows whose ``kind`` is a vocabulary of its own
    (``gate_comparison``, ``comparison``, ``pytest``), the 33 rows that state no
    kind, a kind that is not a string, and rounds with no row at all.  A word this
    archive no longer uses is not a claim about the gate.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    for artifact in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        run = artifact.parent.name
        row_path = ledger / f"{run}.json"
        if not row_path.exists():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        stated = row.get("kind")
        if not isinstance(stated, str):
            continue
        if stated.strip() not in ROW_VERDICT_KINDS.values():
            continue
        expected = ROW_VERDICT_KINDS[artifact.name]
        if stated.strip() != expected:
            bad.append(f"{run}: the ledger row records kind {stated.strip()!r} but "
                       f"the artifact is {artifact.name}, which means {expected!r}")
    return bad


PERF_INDEX_AGREEMENT_TOL = 1e-6


def _perf_index_row_agreement_unbound(root) -> list[str]:
    """A row and the artifact it was recorded from must state the same perf index.

    ``perf_index`` is the number the merge decision rests on.  The artifact
    computes it and ``record_ledger.py`` copies it into the row, and two readers
    -- the dashboard, which reads rows, and the gate reader, which reads the
    artifact -- can therefore be looking at two different numbers for the same
    round while each file checks out on its own.

    Measured: 1256 verdict artifacts have a row beside them and both state the
    index; one pair differs by 7e-8 because the artifact rounds to six decimals
    (045005: 0.994729 against 0.9947289307976362).  The tolerance is the rounding
    width, not slack for disagreement: a transcription that goes wrong goes wrong
    in the third decimal.

    Not judged: a round with no row, an artifact or row whose ``perf_index`` is
    absent or not a number, and a boolean, which is not a metric.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    for artifact in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        run = artifact.parent.name
        row_path = ledger / f"{run}.json"
        if not row_path.exists():
            continue
        try:
            record = load(artifact)
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict) or not isinstance(row, dict):
            continue
        stated = record.get("perf_index")
        recorded = row.get("perf_index")
        if any(isinstance(value, bool) or not isinstance(value, (int, float))
               for value in (stated, recorded)):
            continue
        if abs(float(stated) - float(recorded)) > PERF_INDEX_AGREEMENT_TOL:
            bad.append(f"{run}: the artifact states perf_index={stated:g} and its "
                       f"ledger row states {recorded:g}")
    return bad


def _accuracy_verdict_arithmetic_unbound(root) -> list[str]:
    """A failed accuracy verdict may not report a full sweep.

    ``_artifact_pass_accuracy_unbound`` reads one direction: a declared pass must
    have ``exact == total``.  The other direction was never read.  A round whose
    accuracy block says ``passed: false`` beside ``exact: 12, total: 12`` reports
    a sweep and a failure at once, and both numbers are in the block, so the
    contradiction is arithmetic rather than a matter of reading.

    Measured: 56 artifacts and 130 ledger rows state a boolean verdict beside both
    counts; every one of them agrees -- no failed block reports a full sweep.

    Not judged: a block without a boolean verdict, and a block whose counts are
    absent or not numbers (a boolean is not a count).  Missing is not a number.
    """
    bad: list[str] = []

    def judge(block, label: str) -> None:
        if not isinstance(block, dict):
            return
        passed = block.get("passed")
        exact = block.get("exact")
        total = block.get("total")
        if not isinstance(passed, bool):
            return
        for value in (exact, total):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return
        if passed is False and float(exact) == float(total):
            bad.append(f"{label}: accuracy says passed=false beside exact={exact:g} "
                       f"of total={total:g}, which is a full sweep")

    gates = Path(root) / "benchmarks" / "results" / "gates"
    for artifact in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        try:
            record = load(artifact)
        except (OSError, ValueError):
            continue
        if isinstance(record, dict):
            judge(record.get("accuracy"), f"{artifact.parent.name}/{artifact.name}")
    for path in sorted((Path(root) / "benchmarks" / "ledger").glob("*.json")):
        try:
            row = load(path)
        except (OSError, ValueError):
            continue
        if isinstance(row, dict):
            judge(row.get("accuracy"), f"{path.stem} ledger row")
    return bad


def _accuracy_pass_token_agreement_unbound(root) -> list[str]:
    """A passing accuracy block must report full token agreement.

    The block carries two statements of the same reading: the verdict the round
    reached, and the fraction of generated tokens that matched the golden trace.
    The gate admits a round only on twelve exact cases, so a pass IS unanimity --
    the fraction is 1.0 by arithmetic, not by convention.  Nothing compared the
    two.  A block saying ``passed: true`` beside an agreement below 1.0 reports a
    pass the case tally it stands on cannot have produced, and the verdict, the
    tally and the fraction can each be read on their own terms.

    Measured: 257 accuracy blocks state ``passed: true``, and all 257 state the
    agreement as the number 1.0 -- the archive is unanimous at construction time.
    Arm the rule, then, to keep the next block from splitting the two.

    Not judged: a block without a verdict (1725 predate the field), a block whose
    verdict is not a boolean, and an agreement written as a string -- a spelling
    is not a measurement.  The tolerance is the width of a float sum, not room
    for a disagreement: every honest block states exactly 1.0.
    """
    bad: list[str] = []

    def judge(block, label: str) -> None:
        if not isinstance(block, dict):
            return
        if block.get("passed") is not True:
            return
        agreement = block.get("token_agreement")
        if isinstance(agreement, bool) or not isinstance(agreement, (int, float)):
            return
        if abs(float(agreement) - 1.0) > 1e-9:
            bad.append(f"{label}: accuracy says passed=true beside "
                       f"token_agreement={agreement:g}, which is not the unanimity "
                       f"a pass reports")

    gates = Path(root) / "benchmarks" / "results" / "gates"
    for artifact in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        try:
            record = load(artifact)
        except (OSError, ValueError):
            continue
        if isinstance(record, dict):
            judge(record.get("accuracy"), f"{artifact.parent.name}/{artifact.name}")
    for path in sorted((Path(root) / "benchmarks" / "ledger").glob("*.json")):
        try:
            row = load(path)
        except (OSError, ValueError):
            continue
        if isinstance(row, dict):
            judge(row.get("accuracy"), f"{path.stem} ledger row")
    return bad


def _gate_document_cycle_unbound(root) -> list[str]:
    """Every document a run leaves behind names the run it belongs to.

    ``_record_identifier_unbound`` reads four shapes -- the gate artifact, the
    suite and the two proposal files.  A run directory holds more than that: the
    timing proof, the read-only lanes' proposals, the b8 breakdown, the gate
    resolution.  Those documents were never read for the identifier they carry,
    and the identifier is the only thing tying a document to the round whose
    directory it sits in -- a document filed under one round's name while saying
    it belongs to another is invisible to every by-id reader.

    Measured: 5509 JSON documents live under run directories, 2513 state ``cycle``,
    and every one of them names the run whose directory it is at -- the 147 that
    this arm reads for the first time (58 timing proofs, 50 lane proposals, and
    the rest) agree as the older shapes do.

    Not judged: the documents that state no ``cycle`` (2996 predate the key), and
    an identifier that is not a string or an integer -- a boolean is not a name.
    An integer is compared by value, not by spelling: two artifacts state the run
    as a number and both denote their own directory.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for document in sorted(gates.rglob("*.json")):
        relative = document.relative_to(gates)
        if len(relative.parts) < 2:
            continue
        run = relative.parts[0]
        inside = Path(*relative.parts[1:]).as_posix()
        try:
            record = load(document)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        stated = record.get("cycle")
        if stated is None:
            continue
        if isinstance(stated, bool) or not isinstance(stated, (str, int)):
            bad.append(f"{run}: {inside} states a cycle that is not "
                       f"a run identifier")
            continue
        if str(stated) != run:
            bad.append(f"{run}: {inside} states cycle={stated!r}, "
                       f"which is a different run than the directory it sits in")
    return bad


def _accuracy_case_list_unbound(root) -> list[str]:
    """The cases a block enumerates must be the sweep it reports.

    An accuracy block that records its cases carries the whole sweep twice: once
    as a list of per-case results and once as the tally and verdict summarising
    them.  Nothing read the list against the summary.  A block reporting ``total:
    12`` while enumerating three cases reports a sweep it does not show, and a
    block that passes while one of its own listed cases says ``exact: false``
    contradicts itself inside one document -- the verdict is the conjunction of
    the entries it carries, so the list is the evidence for the verdict, not a
    decoration beside it.

    Measured: 86 documents enumerate their cases, every list has exactly ``total``
    entries (1032 case results), and no listed case contradicts the pass the block
    reports.

    Not judged: a block that enumerates no cases (the field is younger than most
    of the archive), a block without a numeric ``total``, and a case entry that is
    not a mapping or states no boolean ``exact`` -- absence is not a mismatch.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for document in sorted(gates.rglob("*.json")):
        try:
            record = load(document)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        block = record.get("accuracy")
        if not isinstance(block, dict):
            continue
        cases = block.get("cases")
        if not isinstance(cases, list):
            continue
        label = document.relative_to(Path(root)).as_posix()
        total = block.get("total")
        if not isinstance(total, bool) and isinstance(total, (int, float)):
            if len(cases) != int(total):
                bad.append(f"{label}: accuracy enumerates {len(cases)} cases but "
                           f"reports total={total:g}")
        if block.get("passed") is True:
            for entry in cases:
                if not isinstance(entry, dict):
                    continue
                if entry.get("exact") is False:
                    bad.append(f"{label}: accuracy passes while its own case "
                               f"{entry.get('id', '?')!r} reports exact=false")
    return bad


def _suite_quote_agreement_unbound(root) -> list[str]:
    """The suite quote in a decision must be the counts its own citation holds.

    ``_artifact_suite_counts_unbound`` binds the quote in the two gate artifacts,
    and only there.  The same quote sits in ``proposals_decision.json`` beside the
    approval that sent the round to the gate -- the decision repeats the suite
    result as the evidence it decided on -- and no reader touched it: the
    decision-side arms read the approval and the identifier, never the numbers.
    A decision claiming a failing suite while citing a clean record reports
    evidence that exists nowhere, and the decision and the record each read fine.

    Measured: 350 quotes of ``failed``/``errors``/``skipped`` sit in decision
    documents beside a countable citation, and every one equals the cited record.

    Not judged: the gate artifacts themselves (the older arm owns them, and it
    carries the three measured ``passed`` drifts as grandfathers), a decision
    citing nothing or a path that names no file, and a count that is absent or
    not a number.  ``passed`` is not judged here at all: seven decision documents
    keep 0 in that slot while citing 509-992 passing tests, the same drift the
    older arm measured in three artifacts -- binding it would only force a table
    keyed by run id, which is a lie about the rule.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    base = Path(root).resolve()
    for document in sorted(gates.rglob("*.json")):
        if document.name in ("no_gate.json", "gate.json"):
            continue
        try:
            record = load(document)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        suite = record.get("test_suite")
        if not isinstance(suite, dict):
            continue
        cited = suite.get("artifact")
        if not isinstance(cited, str) or not cited.strip():
            continue
        target = (base / cited.strip())
        try:
            target = target.resolve()
        except OSError:
            continue
        if not target.is_file() or base not in target.parents:
            continue
        try:
            cited_record = load(target)
        except (OSError, ValueError):
            continue
        if not isinstance(cited_record, dict):
            continue
        label = document.relative_to(Path(root)).as_posix()
        for field in ("failed", "errors", "skipped"):
            stated = suite.get(field)
            recorded = cited_record.get(field)
            for value in (stated, recorded):
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    break
            else:
                if float(stated) != float(recorded):
                    bad.append(f"{label}: test_suite {field}={stated:g} but the "
                               f"cited {cited.strip()} reports {recorded:g}")
    return bad







def _runbook_section_run_unbound(root) -> list[str]:
    """Every run the runbook narrates must exist in the archive.

    ``docs/CYCLE_RUNBOOK.md`` is the narrative half of the archive: each section
    starts by naming the round it tells the story of.  Every reader arm reads the
    ledgers, the gate directories and the bundles; nothing ever followed a
    section's heading back to the round it names.  A section can narrate a run id
    that no ledger row and no gate directory records -- a story with no evidence
    behind it -- and both the page and the archive read fine alone.

    Measured: 73 sections name a round, each of those rounds has a ledger row and
    a gate directory, and no round is narrated twice.

    Not judged: a section whose heading names no run id at all (the early
    chapters are procedures, not cycles), and a tree with no runbook.
    """
    bad: list[str] = []
    runbook = Path(root) / "docs" / "CYCLE_RUNBOOK.md"
    if not runbook.is_file():
        return bad
    try:
        text = runbook.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return bad
    ledger = Path(root) / "benchmarks" / "ledger"
    gates = Path(root) / "benchmarks" / "results" / "gates"
    seen: dict[str, int] = {}
    for match in re.finditer(r"^#+\s.*?Cycle\s+(\d{6}(?:-r\d+)?)", text, re.M):
        run = match.group(1)
        seen[run] = seen.get(run, 0) + 1
        if not (ledger / f"{run}.json").is_file():
            bad.append(f"runbook narrates {run} but benchmarks/ledger/{run}.json does not exist")
        elif not (gates / run).is_dir():
            bad.append(f"runbook narrates {run} but its run directory does not exist")
    for run, count in sorted(seen.items()):
        if count > 1:
            bad.append(f"runbook narrates {run} {count} times")
    return bad



def _verdict_agreement_unbound(root) -> list[str]:
    """A round's artifact and its ledger row must state the same verdict.

    Each round writes its verdict twice: once in the gate artifact it ships
    (``no_gate.json`` or ``gate.json``) and once in its ledger row.  The arms that
    read either side bind the fields within one record -- the artifact's counts
    to each other, the row's gates to its blocks -- and never compare the two
    records' verdicts.  An artifact can say the round was accepted while the row
    that registers it says rejected, and both files read fine alone.

    Judged only where both sides use the same two-word vocabulary: the value must
    be exactly ``accepted`` or ``rejected`` on both sides.  A verdict written in
    prose ("rejected (gate-inert correctness landing, no gate burned)") or in
    another word ("timeout") is not compared, because the two records never
    promised to share a longer sentence, and turning that into an equality would
    judge wording rather than agreement.

    Measured: 1284 pairs state a bare verdict, and all 1284 agree.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not ledger.is_dir() or not gates.is_dir():
        return bad
    valid = ("accepted", "rejected")
    for path in sorted(ledger.glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        verdict = row.get("decision")
        if verdict not in valid:
            continue
        run = path.stem
        for name in ("no_gate.json", "gate.json"):
            artifact_path = gates / run / name
            if not artifact_path.is_file():
                continue
            artifact = load(artifact_path)
            if not isinstance(artifact, dict):
                continue
            stated = artifact.get("decision")
            if stated not in valid:
                continue
            if stated != verdict:
                bad.append(f"{run}: {name} says {stated} but the row says {verdict}")
    return bad


def _timed_path_claim_agreement_unbound(root) -> list[str]:
    """A round's row and its artifact must agree on whether timed files moved.

    ``timed_path_untouched`` is the flag every later claim rests on: a round that
    says no timed file moved is allowed to land without burning a gate.  It is
    written twice -- in the gate artifact the round ships and in its ledger row --
    and the arms that read it read one side only: the artifact's flag against the
    artifact's own proof, the row's flag against the row's own file list.  The two
    records can disagree about whether timed files moved, and each reads fine
    alone: one says the round was free, the other says it was not.

    Measured: 80 rounds state the flag as a boolean in both records, and all 80
    agree.

    Not judged: either side missing the flag or stating it as something other than
    a boolean, and a round with no artifact.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not ledger.is_dir() or not gates.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        claimed = row.get("timed_path_untouched")
        if not isinstance(claimed, bool):
            continue
        run = path.stem
        for name in ("no_gate.json", "gate.json"):
            artifact_path = gates / run / name
            if not artifact_path.is_file():
                continue
            artifact = load(artifact_path)
            if not isinstance(artifact, dict):
                continue
            stated = artifact.get("timed_path_untouched")
            if not isinstance(stated, bool):
                continue
            if stated != claimed:
                bad.append(f"{run}: {name} says timed_path_untouched={stated} "
                           f"but the row says {claimed}")
    return bad


def _record_run_name_unbound(root) -> list[str]:
    """A round's own records must name the round they live in.

    Every round writes several records into one directory: its proposals, the
    decision, the gate artifact and the suite artifact.  Each of them stamps the
    run id it was made for.  The arms that read them read fields inside a record
    or across two records' numbers, and the reader that walks the gate tree takes
    the directory name as the run.  Nothing compared a record's own stamp to the
    directory it sits in, so a round whose files were copied from another round --
    or a directory renamed after its records were written -- still reads fine: the
    directory says one thing, the file inside it says another.

    Measured: 929 records state a run id, and all 929 state their own directory's.

    Not judged: a record that states no run id (most early rounds never stamped
    one) and ``comparison.json``, which records the gate harness's own run key
    (``20261203-041343``) rather than the cycle's -- a different namespace.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    names = ("proposals.json", "proposals_decision.json", "no_gate.json", "gate.json", "pytest.json")
    for folder in sorted(gates.iterdir()):
        if not folder.is_dir():
            continue
        run = folder.name
        for name in names:
            path = folder / name
            if not path.is_file():
                continue
            record = load(path)
            if not isinstance(record, dict):
                continue
            stated = record.get("run_id")
            if not isinstance(stated, str) or not stated:
                continue
            if stated != run:
                bad.append(f"{run}/{name} says its run is {stated}")
    return bad


def _gate_tick_value_unbound(root) -> list[str]:
    """A gate tick is a boolean or nothing -- never a string, never a number.

    The row's ``gates`` mapping is what every reader consults to ask "was this gate
    cleared?".  Every arm reads a specific key and compares it with ``True``, so a
    tick written as the string ``"false"`` (or ``"no"``, or ``0`` grown into a
    string) is simply not ``True`` there -- while any reader that asks ``if
    row["gates"].get(key)`` sees a truthy value and reports the gate as cleared.
    The two readers disagree because the value is not a boolean at all.

    Measured: 9772 tick values across the archive, every one either a boolean or
    ``None`` -- 8242 ticks and 1530 explicit non-ticks, and not a single string or
    number in the whole history.

    Not judged: a row with no ``gates`` mapping, and a value that is ``None`` (that
    is how a round says "this gate was not run", which is a fact, not a tick).
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        gates = row.get("gates")
        if not isinstance(gates, dict):
            continue
        run = path.stem
        for key in sorted(gates):
            value = gates[key]
            if value is None or isinstance(value, bool):
                continue
            bad.append(f"{run}: gates.{key} is {type(value).__name__} "
                       f"({value!r}) rather than a boolean")
    return bad


def _runbook_commit_touch_unbound(root, show=None) -> list[str]:
    """The commit a runbook section credits must have touched that round's files.

    A section closes with the commit that built the round -- ``施工 <sha>``.  The
    round's ledger row declares which files the round shipped.  Nothing read the
    two together, so a section can credit a commit and name a round whose declared
    work that commit never touched: the page says "this is what built it", the row
    says "these are the files it changed", and both read fine alone.

    The commit is read with ``git show --name-only``; a sha git cannot resolve is
    the same finding, because a credit to a commit nobody can look at is not a
    credit.

    Measured: 54 sections both name a round and credit a commit, every one of those
    commits touches at least one file its round declares.

    Not judged: a section that names no round or credits no commit, a round with no
    ledger row (the section-to-run arm owns that finding), and a row that declares
    no changed files.
    """
    bad: list[str] = []
    runbook = Path(root) / "docs" / "CYCLE_RUNBOOK.md"
    if not runbook.is_file():
        return bad
    try:
        text = runbook.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return bad
    if show is None:
        def show(sha):
            try:
                done = subprocess.run(
                    ["git", "-C", str(root), "show", "--name-only", "--pretty=", "--no-renames", sha],
                    capture_output=True, text=True, timeout=60)
            except (OSError, subprocess.SubprocessError):
                return None
            if done.returncode != 0:
                return None
            return [line.strip() for line in done.stdout.splitlines() if line.strip()]
    ledger = Path(root) / "benchmarks" / "ledger"
    pattern = re.compile(r"^##\s+(\d+\.\d+)(.*?)$([\s\S]*?)(?=^##\s+\d+\.\d+|\Z)", re.M)
    for match in pattern.finditer(text):
        heading, body = match.group(2), match.group(3)
        run_match = re.search(r"Cycle\s+(\d{6}(?:-r\d+)?)", heading)
        sha_match = re.search(r"施工\s*`([0-9a-f]{7,40})`", body)
        if not run_match or not sha_match:
            continue
        run, sha = run_match.group(1), sha_match.group(1)
        row = load(ledger / f"{run}.json")
        if not isinstance(row, dict):
            continue
        declared = {p for p in (row.get("changed_files") or []) if isinstance(p, str) and p}
        if not declared:
            continue
        touched = show(sha)
        if touched is None:
            bad.append(f"runbook credits {sha} for {run} but that commit cannot be read")
        elif not (set(touched) & declared):
            bad.append(f"runbook credits {sha} for {run} but that commit touched none "
                       f"of the {len(declared)} files the round declares")
    return bad


def _metric_spread_unbound(root) -> list[str]:
    """A metrics block's sample count and CV must follow from the samples it lists.

    Each case block records the per-run values beside a summary of them:
    ``samples``, ``primary_tok_s`` and ``primary_tok_s_cv``.  The arms that read
    these numbers use them -- the CV decides whether a round is reproducible, the
    sample count decides how much the CV is worth -- and nothing recomputed either
    one from the list.  A block can report a CV of 0.01 over values that scatter by
    5%, or count eight samples beside twelve values, and every field reads fine
    alone: the summary says "steady", the list is not steady.

    The CV is recomputed as population standard deviation over mean, which is how
    the harness defines it.

    Measured: 558 blocks list their per-run values, and all 558 state their own
    length and their own CV to within 1e-9 relative.  (Their ``primary_tok_s`` is
    not compared with the plain mean: the primary value is read off the run set,
    not averaged, so the two were never meant to agree.)

    Not judged: a block with no value list, a non-numeric CV or count, and a list
    holding anything but numbers.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        metrics = row.get("metrics")
        if not isinstance(metrics, dict):
            continue
        run = path.stem
        for case in sorted(metrics):
            block = metrics[case]
            if not isinstance(block, dict):
                continue
            for side in ("baseline", "candidate"):
                stat = block.get(side)
                if not isinstance(stat, dict):
                    continue
                values = stat.get("primary_tok_s_values")
                if (not isinstance(values, list) or not values
                        or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values)):
                    continue
                samples = stat.get("samples")
                if isinstance(samples, int) and not isinstance(samples, bool) and samples != len(values):
                    bad.append(f"{run}: {case}.{side} counts {samples} samples beside "
                               f"{len(values)} values")
                cv = stat.get("primary_tok_s_cv")
                if not isinstance(cv, (int, float)) or isinstance(cv, bool):
                    continue
                mean = sum(values) / len(values)
                if mean == 0:
                    continue
                spread = math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))
                recomputed = spread / mean
                if abs(recomputed - cv) > 1e-9 * max(1.0, abs(cv)):
                    bad.append(f"{run}: {case}.{side} states cv {cv} over values that "
                               f"spread {recomputed}")
    return bad

def _perf_index_ratios_unbound(root) -> list[str]:
    """The headline perf_index must follow from the case ratios beside it.

    ``perf_index`` is the geometric mean of the three case ratios, and the ratios
    are recoverable from the ``metrics`` block stored in the same row: each case
    records ``primary_tok_s`` for baseline and candidate.  The arms that read the
    number compare it with other copies of itself -- the artifact's, the version
    manifest's -- so a row whose three cases improved by 1% and whose headline
    says 1.03 is consistent with every other field of the record, because the
    headline is the only place the geometric mean is written down.

    The recomputation is not exact: the headline is taken from the run set before
    the per-case values are rounded into the block, so the two differ in the fifth
    decimal.  1e-3 relative is far below one round's movement and far above that
    rounding.

    Measured: 93 rows carry both a numeric perf_index and all three cases with
    both sides, and all 93 agree with the recomputation to within 2.3e-4 relative
    (largest: 022341, 0.9949690380123227 against 0.9951888405735099).

    Not judged: a row without a numeric perf_index (a tooling round has none), a
    row missing a case or a side, and a non-positive throughput.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        published = row.get("perf_index")
        if not isinstance(published, (int, float)) or isinstance(published, bool):
            continue
        metrics = row.get("metrics")
        if not isinstance(metrics, dict):
            continue
        ratios: list[float] = []
        incomplete = False
        for case in ("decode_b1", "decode_b8", "prefill_512"):
            block = metrics.get(case)
            if not isinstance(block, dict):
                incomplete = True
                break
            pair: list[float] = []
            for side in ("baseline", "candidate"):
                stat = block.get(side)
                value = stat.get("primary_tok_s") if isinstance(stat, dict) else None
                if (not isinstance(value, (int, float)) or isinstance(value, bool)
                        or value <= 0):
                    incomplete = True
                    break
                pair.append(float(value))
            if incomplete:
                break
            ratios.append(pair[1] / pair[0])
        if incomplete or len(ratios) != 3 or published <= 0:
            continue
        recomputed = math.prod(ratios) ** (1.0 / 3.0)
        if abs(recomputed / published - 1.0) > 1e-3:
            bad.append(f"{path.stem}: perf_index {published} does not follow from "
                       f"case ratios that give {recomputed}")
    return bad


def _ttft_summary_unbound(root) -> list[str]:
    """A case block's ttft summary must follow from the ttft values it lists.

    Each case block records the per-run time-to-first-token values beside two
    summaries of them: ``ttft_p50_ms`` and ``ttft_cv``.  The reader arms bind the
    sample count and the CV of the throughput values, and the ``primary_tok_s_cv``
    beside them, but the ttft pair is written once and compared with nothing: a
    block can state a median of 12 ms over values whose middle is 30 ms, or a CV
    of 0.01 over a list that scatters by 10%, and every field reads fine alone.

    The median is the middle value of the sorted list (the mean of the two middle
    values for an even count), and the CV is the population standard deviation
    over the mean, which is how the harness defines it.

    Measured: 558 blocks list their ttft values, and all 558 state a median equal
    to those values' middle and a CV equal to their spread, both to within 1e-9
    relative (largest: 120420 decode_b1 baseline, cv 0.021488017295120582 against
    0.02148801729512059).

    Not judged: a block with no ttft value list, a list holding anything but
    numbers, a summary that is not a number, and a mean of zero.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        metrics = row.get("metrics")
        if not isinstance(metrics, dict):
            continue
        run = path.stem
        for case in sorted(metrics):
            block = metrics[case]
            if not isinstance(block, dict):
                continue
            for side in ("baseline", "candidate"):
                stat = block.get(side)
                if not isinstance(stat, dict):
                    continue
                values = stat.get("ttft_values")
                if (not isinstance(values, list) or not values
                        or not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                   for v in values)):
                    continue
                ordered = sorted(float(v) for v in values)
                middle = len(ordered) // 2
                if len(ordered) % 2:
                    median = ordered[middle]
                else:
                    median = (ordered[middle - 1] + ordered[middle]) / 2.0
                p50 = stat.get("ttft_p50_ms")
                if isinstance(p50, (int, float)) and not isinstance(p50, bool):
                    if abs(median - p50) > 1e-9 * max(1.0, abs(p50)):
                        bad.append(f"{run}: {case}.{side} states p50 {p50} over values "
                                   f"whose middle is {median}")
                cv = stat.get("ttft_cv")
                if not isinstance(cv, (int, float)) or isinstance(cv, bool):
                    continue
                mean = sum(ordered) / len(ordered)
                if mean == 0:
                    continue
                spread = math.sqrt(sum((v - mean) ** 2 for v in ordered) / len(ordered))
                recomputed = spread / mean
                if abs(recomputed - cv) > 1e-9 * max(1.0, abs(cv)):
                    bad.append(f"{run}: {case}.{side} states ttft_cv {cv} over values "
                               f"that spread {recomputed}")
    return bad


def _accuracy_agreement_ratio_unbound(root) -> list[str]:
    """A row's token_agreement must be the ratio its own case counts give.

    The accuracy block states three things about the same run: how many cases
    matched (``exact``), how many were run (``total``), and the agreement
    fraction (``token_agreement``).  The arm that reads the fraction only binds
    it to the verdict -- a passing run must state 1.0 -- so a row that records
    8 of 12 cases and an agreement of 1.0 contradicts itself while every field
    reads fine alone: the counts say "eight matched", the fraction says "all".

    The fraction is recomputed as ``exact / total``.  A rejected round can state
    any fraction its counts give, including 1.0 with a failing verdict, which is
    the arm's business only when the counts disagree with the fraction.

    Measured: 126 rows state all three numbers, and all 126 state the fraction
    their counts give to within 1e-9.

    Not judged: a row without a numeric exact/total/token_agreement, and a total
    of zero.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        block = row.get("accuracy")
        if not isinstance(block, dict):
            continue
        exact = block.get("exact")
        total = block.get("total")
        stated = block.get("token_agreement")
        numbers = (exact, total, stated)
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                   for v in numbers):
            continue
        if total <= 0:
            continue
        recomputed = exact / total
        if abs(recomputed - stated) > 1e-9 * max(1.0, abs(stated)):
            bad.append(f"{path.stem}: states token_agreement {stated} over counts "
                       f"that give {recomputed} ({exact} of {total})")
    return bad


def _trend_chain_unbound(root) -> list[str]:
    """A version bundle's trend chain must be the product of the rounds it lists.

    Each ``versions/vNNN/trend.json`` carries the whole history it was built on:
    one point per round, with a ``decision``, a ``perf_index`` and a
    ``cumulative`` running product.  The arm that reads the bundle compares the
    manifest's cumulative with the chain re-derived from the ledger, but the
    chain inside the snapshot itself is written once and compared with nothing:
    a point can state a cumulative that skips a round, repeats one, or counts a
    round the archive rejected, and every point still reads fine alone.

    The chain is recomputed by multiplying the perf_index of each point whose
    decision is ``accepted``, in list order; any other decision carries the
    product forward.  The header ``cumulative`` must be the final value.

    Measured: 697 of 903 points carry both a numeric perf_index and a numeric
    cumulative across 11 bundles, and all 697 state the product their own list
    gives to within 1e-9; all 11 headers equal their list's final value.  (The
    other 206 points record no perf_index -- a tooling round -- and are skipped.)

    Not judged: a point without a numeric perf_index, a point without a numeric
    cumulative, and a bundle without points or without a numeric header.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    for path in sorted(versions.glob("v*/trend.json")):
        bundle = path.parent.name
        try:
            data = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        points = data.get("points")
        if not isinstance(points, list) or not points:
            continue
        product = 1.0
        for point in points:
            if not isinstance(point, dict):
                continue
            index = point.get("perf_index")
            if not isinstance(index, (int, float)) or isinstance(index, bool):
                continue
            if point.get("decision") == "accepted":
                product *= float(index)
            stated = point.get("cumulative")
            if not isinstance(stated, (int, float)) or isinstance(stated, bool):
                continue
            if abs(product - stated) > 1e-9 * max(1.0, abs(stated)):
                bad.append(f"versions/{bundle}: point {point.get('n')} states "
                           f"cumulative {stated} over a chain that gives {product}")
        header = data.get("cumulative")
        if isinstance(header, (int, float)) and not isinstance(header, bool):
            if abs(product - header) > 1e-9 * max(1.0, abs(header)):
                bad.append(f"versions/{bundle}: header states cumulative {header} "
                           f"over a chain that ends at {product}")
    return bad


def _metrics_csv_manifest_unbound(root) -> list[str]:
    """A version bundle's numbers table must be its manifest rounded to four places.

    Each ``versions/vNNN`` ships the same three case numbers twice: once exact in
    ``manifest.json`` and once in the human-readable ``metrics.csv``.  Nothing
    compares the two files -- the arms that read a bundle read the manifest -- so
    the table beside it can state a baseline of 15.09 under a manifest that says
    15.0944, or drop a case, and both files still read fine alone.

    The table is written to four decimals, so each cell must equal the manifest's
    value rounded to four places; the case names must be the manifest's own.

    Measured: 11 bundles state 99 numeric cells and all 99 equal the manifest
    rounded to four places; every case named in a table is a manifest case of the
    same bundle.

    Not judged: a bundle without a table or without a manifest, a manifest
    without a ``cases`` mapping, a row without a case name, and a cell that does
    not parse as a number.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    for table in sorted(versions.glob("v*/metrics.csv")):
        bundle = table.parent.name
        manifest_path = table.parent / "manifest.json"
        try:
            manifest = load(manifest_path)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict):
            continue
        cases = manifest.get("cases")
        if not isinstance(cases, dict):
            continue
        try:
            with table.open(newline="") as handle:
                rows = list(csv.DictReader(handle))
        except (OSError, ValueError, UnicodeDecodeError):
            continue
        seen: set[str] = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            case = row.get("case")
            if not isinstance(case, str) or case not in cases:
                bad.append(f"versions/{bundle}: table names case {case!r} that the "
                           f"manifest does not")
                continue
            seen.add(case)
            block = cases.get(case)
            if not isinstance(block, dict):
                continue
            for column, key in (("baseline", "baseline"), ("candidate", "candidate"),
                                ("ratio_vs_baseline", "ratio")):
                raw = row.get(column)
                reference = block.get(key)
                if not isinstance(reference, (int, float)) or isinstance(reference, bool):
                    continue
                try:
                    cell = float(raw)
                except (TypeError, ValueError):
                    bad.append(f"versions/{bundle}: {case} states {column} {raw!r} "
                               f"that does not read as a number")
                    continue
                rounded = round(float(reference), 4)
                if abs(cell - rounded) > 1e-9:
                    bad.append(f"versions/{bundle}: {case} states {column} {cell} "
                               f"beside a manifest value of {reference}")
        for case in sorted(cases):
            if case not in seen:
                bad.append(f"versions/{bundle}: table has no row for manifest case "
                           f"{case}")
    return bad


def _runbook_suite_count_unbound(root) -> list[str]:
    """A runbook section's suite counts must be the counts its run recorded.

    Every closing section states the suite it ran in prose -- "N passed / M
    failed", the baseline it grew from, and the number of cases it added -- and
    the same numbers are written down in ``gates/<run>/pytest.json``.  The arms
    that read a section bind the run it names to the files that run wrote, but
    not one of them reads the counts in the prose: a section can claim 1299
    passed over a run that recorded 1284, and the heading still resolves, the
    files still exist, and the sentence still reads fine alone.

    Only the two counts the artifact records as the suite's own result are read.
    The section also names the baseline it grew from and the number it added, and
    that narration is not judged: four sections in the archive state it
    differently from their own artifacts (7.549 and 7.555 add up differently,
    7.594 states a baseline of 1029 over an artifact recording 1059), and the
    runbook is append-only, so those sentences cannot be corrected in place.

    Measured: 61 sections state their counts beside a named run, and all 61 match
    the passed and failed numbers their run's ``pytest.json`` recorded.

    Not judged: a section that states no counts (an earlier round whose prose did
    not carry them), one that names no run, and a run with no ``pytest.json``.
    """
    bad: list[str] = []
    runbook = Path(root) / "docs" / "CYCLE_RUNBOOK.md"
    if not runbook.is_file():
        return bad
    try:
        text = runbook.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return bad
    sections = re.findall(r"^##\s+(\d+\.\d+)(.*?)$([\s\S]*?)(?=^##\s+\d+\.\d+|\Z)",
                          text, re.M)
    counts = re.compile(r"(\d+)\s*passed\s*/\s*(\d+)\s*failed")
    baseline = re.compile(r"基线\s*(\d+)")
    added = re.compile(r"\+\s*(\d+)")
    for number, heading, body in sections:
        stated = counts.search(body)
        if not stated:
            continue
        run = re.search(r"Cycle\s+(\d{6}(?:-r\d+)?)", heading)
        if not run:
            continue
        run_id = run.group(1)
        base = baseline.search(body)
        delta = added.search(body)
        passed, failed = int(stated.group(1)), int(stated.group(2))
        artifact = Path(root) / "benchmarks" / "results" / "gates" / run_id / "pytest.json"
        if not artifact.is_file():
            continue
        try:
            record = load(artifact)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        for field, claimed in (("passed", passed), ("failed", failed)):
            recorded = record.get(field)
            if not isinstance(recorded, (int, float)) or isinstance(recorded, bool):
                continue
            if recorded != claimed:
                bad.append(f"§{number} ({run_id}): states {field} {claimed} beside a "
                           f"run that recorded {recorded}")
    return bad


def _runbook_clock_claim_unbound(root) -> list[str]:
    """A runbook section's stated clock must pass its own time-box.

    Each closing section states the time its construction was committed -- "施工
    `<sha>` 于 HH:MM:SS（起 HH:MM:SS，T+6 HH:MM:SS，盒内）" -- and the three clock
    readings in that sentence are related to each other: the box opens at 起, the
    T+6 deadline is six minutes later, and the verdict says whether the commit
    landed inside it.  The arms that read a section bind the run it names to the
    files that run wrote, its suite counts, and its verdict word, but none of them
    reads the times: a section can state 于 05:41:00（起 05:03:06，T+6 05:09:06，盒内）
    and the run resolves, the counts match, and the sentence still reads fine.

    Measured: 59 sections state all three readings, the deadline is start + 6
    minutes in all 59, the commit is never stated before the box opens, and all
    59 verdicts are 盒内 with a commit inside the window.

    Not judged: the commit's own git timestamp (six sections state a time 1-7 s
    off it and §7.581 states 21:32:03 over a commit stamped 21:38:01, so the
    stated clock is the minute the commit was written, not the commit record),
    the second by which 起 may trail the run id it is derived from (three
    sections: 7.567, 7.588, 7.605), and a section that states no clock, names no
    run, or carries no verdict.
    """
    bad: list[str] = []
    runbook = Path(root) / "docs" / "CYCLE_RUNBOOK.md"
    if not runbook.is_file():
        return bad
    try:
        text = runbook.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return bad
    sections = re.findall(r"^##\s+(\d+\.\d+)(.*?)$([\s\S]*?)(?=^##\s+\d+\.\d+|\Z)",
                          text, re.M)
    stamps = re.compile(
        r"施工\s*`([0-9a-f]{7,40})`\s*于\s*(\d{2}):(\d{2}):(\d{2})"
        r"（起\s*(\d{2}):(\d{2}):(\d{2})，T\+6\s*(\d{2}):(\d{2}):(\d{2})，([^）]*)）")

    def seconds(hh, mm, ss):
        return int(hh) * 3600 + int(mm) * 60 + int(ss)

    for number, _heading, body in sections:
        stated = stamps.search(body)
        if not stated:
            continue
        commit = seconds(*stated.group(2, 3, 4))
        start = seconds(*stated.group(5, 6, 7))
        deadline = seconds(*stated.group(8, 9, 10))
        verdict = stated.group(11).strip()
        if (start + 360) % 86400 != deadline:
            bad.append(f"§{number}: T+6 {deadline // 3600:02d}:{deadline % 3600 // 60:02d}"
                       f":{deadline % 60:02d} is not six minutes after start {start // 3600:02d}"
                       f":{start % 3600 // 60:02d}:{start % 60:02d}")
            continue
        elapsed = (commit - start) % 86400
        if elapsed > 43200:
            bad.append(f"§{number}: states the commit before the box opens "
                       f"({commit // 3600:02d}:{commit % 3600 // 60:02d}:{commit % 60:02d} "
                       f"before {start // 3600:02d}:{start % 3600 // 60:02d}:"
                       f"{start % 60:02d})")
        elif verdict == "盒内" and elapsed > 360:
            bad.append(f"§{number}: says 盒内 over a commit stated {elapsed // 60} min "
                       f"{elapsed % 60} s after the box opened")
        elif not verdict:
            bad.append(f"§{number}: states a clock with no verdict")
    return bad


def _versions_index_manifest_unbound(root) -> list[str]:
    """A version index entry must be the entry its own manifest records.

    ``benchmarks/results/versions/index.json`` is the list every reader of the
    archive meets first -- the table the dashboard and the trend pages are built
    from -- and each entry carries its run id, its cumulative product, its three
    case readings and the ratio each case is summarised by.  The arms that read
    the archive bind the manifests to the ledger rows and to the chain, but none
    of them reads this list: an entry can publish a cumulative of 2.9 over a
    manifest whose own recorded product is 1.9, or a decode ratio of 1.3 over
    case readings that divide to 0.8, and every other arm stays green.

    Three relations are judged, all inside one entry against its own manifest:
    the run id and the cumulative product are equal, each case's baseline and
    candidate readings are equal, and each case's ratio is the reading pair
    divided the way that case is summarised -- candidate over baseline for the
    decode cases, baseline over candidate for the prefill case, whose recorded
    numbers are milliseconds so its ratio rises as the candidate gets faster.
    The entry's perf_index is then the geometric mean of its three ratios.

    Measured: 11 versions, 33 case cells, and every one agrees.

    Not judged: an entry with no manifest directory, a manifest with no cases,
    and the entry's own ``cycle`` and ``proposal_id`` labels, which no manifest
    carries.
    """
    bad: list[str] = []
    index_path = Path(root) / "benchmarks" / "results" / "versions" / "index.json"
    if not index_path.is_file():
        return bad
    try:
        index = load(index_path)
    except (OSError, ValueError):
        return bad
    entries = index.get("versions") if isinstance(index, dict) else None
    if not isinstance(entries, list):
        return bad

    def same(left, right) -> bool:
        if not isinstance(left, (int, float)) or not isinstance(right, (int, float)):
            return False
        if isinstance(left, bool) or isinstance(right, bool):
            return False
        return abs(left - right) <= 1e-9 * max(1.0, abs(right))

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        version = entry.get("version")
        if not isinstance(version, str):
            continue
        manifest_path = (Path(root) / "benchmarks" / "results" / "versions" / version
                         / "manifest.json")
        if not manifest_path.is_file():
            continue
        try:
            manifest = load(manifest_path)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict):
            continue
        if entry.get("run_id") != manifest.get("run_id"):
            bad.append(f"{version}: index run_id {entry.get('run_id')!r} is not the "
                       f"manifest's {manifest.get('run_id')!r}")
        if not same(entry.get("cumulative"), manifest.get("cumulative")):
            bad.append(f"{version}: index cumulative {entry.get('cumulative')!r} is not "
                       f"the manifest's {manifest.get('cumulative')!r}")
        recorded = manifest.get("cases") or {}
        cells = entry.get("cases") or {}
        if not isinstance(cells, dict):
            continue
        ratios = []
        for case, cell in cells.items():
            if not isinstance(cell, dict):
                continue
            source = recorded.get(case) if isinstance(recorded, dict) else None
            if not isinstance(source, dict):
                bad.append(f"{version}/{case}: index lists a case the manifest does not record")
                continue
            for field in ("baseline", "candidate"):
                if not same(cell.get(field), source.get(field)):
                    bad.append(f"{version}/{case}: index {field} {cell.get(field)!r} is not "
                               f"the manifest's {source.get(field)!r}")
            baseline, candidate = cell.get("baseline"), cell.get("candidate")
            if not (isinstance(baseline, (int, float)) and isinstance(candidate, (int, float))):
                continue
            if baseline == 0:
                continue
            if case.startswith("prefill"):
                want = baseline / candidate if candidate else None
            else:
                want = candidate / baseline
            if want is None or not same(cell.get("ratio"), want):
                bad.append(f"{version}/{case}: index ratio {cell.get('ratio')!r} is not the "
                           f"readings divided ({want!r})")
            if isinstance(cell.get("ratio"), (int, float)):
                ratios.append(cell["ratio"])
        if len(ratios) == 3 and all(r > 0 for r in ratios):
            mean = math.prod(ratios) ** (1 / 3)
            if not same(entry.get("perf_index"), mean):
                bad.append(f"{version}: index perf_index {entry.get('perf_index')!r} is not "
                           f"the geometric mean of its ratios ({mean!r})")
    return bad


def _perf_trend_row_unbound(root) -> list[str]:
    """Every row of the trend table must be the ledger row it names.

    ``benchmarks/results/PERF_TREND.md`` is the generated table a reader scrolls
    to see the whole history: one row per round, naming its run, its decision, its
    perf_index and the baseline-to-candidate reading of each case.  The arms that
    read the archive bind the ledger rows to the gate artifacts and the chain, but
    none of them reads the table: a row can publish accepted over a rejected run,
    or a perf_index of 1.09 over the 1.02 its ledger recorded, and the summary
    above it, the versions, and every artifact stay green.

    Judged inside one row against the run it names: the run's ledger row exists,
    the decision word is that row's decision, the perf_index is that row's index
    rounded the way the table prints it, and - when the run left a comparison
    artifact - the B1 and B8 cells are that artifact's baseline and candidate
    primary throughputs rounded to the two places the table prints.

    Measured: 1328 rows, and every one names a ledger row with its own decision
    and its own index.

    Not judged: the prefill cell, which prints a TTFT in milliseconds derived from
    the case's throughput through the gate's own conversion, and the accuracy and
    reason columns, which are prose the table re-wraps.
    """
    bad: list[str] = []
    trend = Path(root) / "benchmarks" / "results" / "PERF_TREND.md"
    if not trend.is_file():
        return bad
    try:
        text = trend.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return bad
    pair = re.compile(r"([0-9.]+)\s*→\s*([0-9.]+)")
    rows = []
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 7:
            continue
        named = re.fullmatch(r"`([^`]+)`", cells[1])
        if not named:
            continue
        reading = []
        for cell in (cells[5], cells[6]):
            found = pair.search(cell)
            reading.append((found.group(1), found.group(2)) if found else None)
        rows.append((named.group(1), cells[3], cells[4], reading[0], reading[1]))
    for run_id, decision, index, b1_cell, b8_cell in rows:
        row_path = Path(root) / "benchmarks" / "ledger" / f"{run_id}.json"
        if not row_path.is_file():
            bad.append(f"{run_id}: the table lists a run with no ledger row")
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        if row.get("decision") != decision:
            bad.append(f"{run_id}: the table says {decision} over a row recording "
                       f"{row.get('decision')!r}")
        index_value = row.get("perf_index")
        if isinstance(index_value, (int, float)) and not isinstance(index_value, bool):
            if abs(round(index_value, 3) - float(index)) > 1e-9:
                bad.append(f"{run_id}: the table prints perf_index {index} over the row's "
                           f"{index_value}")
        artifact = (Path(root) / "benchmarks" / "results" / "gates" / run_id
                    / "comparison.json")
        if not artifact.is_file():
            continue
        try:
            comparison = load(artifact)
        except (OSError, ValueError):
            continue
        cases = comparison.get("metrics") if isinstance(comparison, dict) else None
        if not isinstance(cases, dict):
            continue
        for case, printed_pair in (("decode_b1", b1_cell), ("decode_b8", b8_cell)):
            if printed_pair is None:
                continue
            base_cell, cand_cell = printed_pair
            pair = cases.get(case)
            if not isinstance(pair, dict):
                continue
            for side, printed in (("baseline", base_cell), ("candidate", cand_cell)):
                reading = pair.get(side)
                if not isinstance(reading, dict):
                    continue
                value = reading.get("primary_tok_s")
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    continue
                if abs(round(value, 2) - float(printed)) > 1e-9:
                    bad.append(f"{run_id}/{case}: the table prints {printed} over the "
                               f"artifact's {side} {value}")
    return bad


def _dashboard_cycle_unbound(root) -> list[str]:
    """Every cycle the dashboard draws must be the ledger row it names.

    ``benchmarks/results/dashboard/dashboard.json`` carries the per-cycle series the
    page plots: for each round its created_at, its decision, its perf_index, the
    cumulative chain value at that point, and the candidate reading of the B1 and B8
    cases.  The summary above the series is read by other arms -- the accepted count,
    the chain total -- but the series itself is not: an entry can plot a rejected
    round as accepted, or carry a cumulative of 2.9 over a ledger row at 1.4, and
    every summary check still agrees because none of them reads a single entry.

    Judged inside one entry against the ledger row it names: the row exists, the
    created_at, decision, perf_index and cumulative fields are the row's, and -- when
    the round left a comparison artifact -- the b1 and b8 readings are that
    artifact's candidate primary throughputs.

    Measured: 1444 entries, every one resolves to its ledger row and agrees on all
    four fields, and the 148 case readings resolve to their artifacts.

    Not judged: the entry's ordinal ``n`` (the ledger has no such field), its
    ``perf_ok`` boolean (the board's own threshold reading, judged where the gate
    clause is read), and ``prefill_ms``, which prints a TTFT derived from the case's
    throughput through the gate's own conversion.
    """
    bad: list[str] = []
    board_path = Path(root) / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    if not board_path.is_file():
        return bad
    try:
        board = load(board_path)
    except (OSError, ValueError):
        return bad
    entries = board.get("cycles") if isinstance(board, dict) else None
    if not isinstance(entries, list):
        return bad
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        run_id = entry.get("run_id")
        if not isinstance(run_id, str):
            continue
        row_path = Path(root) / "benchmarks" / "ledger" / f"{run_id}.json"
        if not row_path.is_file():
            bad.append(f"{run_id}: the board plots a cycle with no ledger row")
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        for field in ("created_at", "decision", "perf_index", "cumulative"):
            if field == "cumulative" and row.get(field) is None:
                continue
            if entry.get(field) != row.get(field):
                bad.append(f"{run_id}: the board prints {field} {entry.get(field)!r} over "
                           f"the row's {row.get(field)!r}")
        artifact = (Path(root) / "benchmarks" / "results" / "gates" / run_id
                    / "comparison.json")
        if not artifact.is_file():
            continue
        try:
            comparison = load(artifact)
        except (OSError, ValueError):
            continue
        cases = comparison.get("metrics") if isinstance(comparison, dict) else None
        if not isinstance(cases, dict):
            continue
        for case, field in (("decode_b1", "b1"), ("decode_b8", "b8")):
            pair = cases.get(case)
            if not isinstance(pair, dict):
                continue
            reading = pair.get("candidate")
            if not isinstance(reading, dict):
                continue
            value = reading.get("primary_tok_s")
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                continue
            plotted = entry.get(field)
            if not isinstance(plotted, (int, float)) or isinstance(plotted, bool):
                bad.append(f"{run_id}/{case}: the board plots no {field} reading over "
                           f"the artifact's {value}")
                continue
            if abs(plotted - value) > 1e-9 * max(1.0, abs(value)):
                bad.append(f"{run_id}/{case}: the board plots {field}={plotted} over the "
                           f"artifact's {value}")
    return bad


def _trend_summary_unbound(root) -> list[str]:
    """The trend page's summary must be the numbers the archive records.

    The four bullets under ``## 摘要`` are the headline a reader takes away -- the
    latest accepted round and its index, the cumulative chain, the accepted count
    over the cycle count, and the last accepted round's B1, B8 and prefill TTFT.  No
    arm reads them: a page can keep saying 11 / 1445 while the ledger has grown to
    1446 rows, or print 78.76 tok/s for a round whose artifact measured 70.00, and
    every row of the table below it, every artifact and every summary field the
    other arms do check stay green.

    Judged in two steps.  The four bullets are compared with
    ``dashboard.json``'s summary, printed the way each bullet prints (three places
    for the index and the chain, whole numbers for the counts, two for the
    throughputs, none for the TTFT).  The summary's own latest fields are then
    compared with the archive: the latest cycle is the last accepted ledger row by
    created_at, its index is that row's perf_index, and -- when the round left a
    comparison artifact -- its B1, B8 and prefill TTFT are that artifact's candidate
    primary throughputs and its prefill ttft_p50.

    Measured: the page and the summary agree on all seven prints, and the summary's
    latest fields resolve to the row and artifact of run 033005.

    Not judged: the endpoint citation in the chain sentence (an external A/B this
    tree does not hold), and the deltas the summary keeps against cycle #1.
    """
    bad: list[str] = []
    trend = Path(root) / "benchmarks" / "results" / "PERF_TREND.md"
    board = Path(root) / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    if not trend.is_file() or not board.is_file():
        return bad
    try:
        text = trend.read_text(encoding="utf-8")
        summary = (load(board) or {}).get("summary") or {}
    except (OSError, ValueError, UnicodeDecodeError):
        return bad
    if not isinstance(summary, dict) or not summary:
        return bad
    latest = re.search(r"最近 accepted：`([^`]+)`，perf_index \*\*([0-9.]+)\*\*", text)
    chain = re.search(r"累计 accepted 倍数（几何链乘，非端到端）：\*\*([0-9.]+)×\*\*", text)
    counts = re.search(r"accepted / 总轮次：\*\*(\d+) / (\d+)\*\*", text)
    readings = re.search(r"最新 B1：\*\*([0-9.]+) tok/s\*\*；B8：\*\*([0-9.]+) tok/s\*\*；"
                         r"prefill512 TTFT：\*\*([0-9.]+) ms\*\*（最后一条 accepted："
                         r"`([^`]+)` · [^）]+）", text)

    def number(value):
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    if latest:
        if latest.group(1) != summary.get("latest_cycle"):
            bad.append(f"the page's latest accepted is {latest.group(1)} over the "
                       f"summary's {summary.get('latest_cycle')!r}")
        index = number(summary.get("latest_perf_index"))
        if index is not None and f"{index:.3f}" != latest.group(2):
            bad.append(f"the page prints the latest index {latest.group(2)} over "
                       f"{index:.3f}")
    if chain:
        total = number(summary.get("cumulative"))
        if total is not None and f"{total:.3f}" != chain.group(1):
            bad.append(f"the page prints the chain {chain.group(1)}x over {total:.3f}")
    if counts:
        if (number(summary.get("accepted")) is not None
                and int(counts.group(1)) != summary.get("accepted")):
            bad.append(f"the page prints {counts.group(1)} accepted over the summary's "
                       f"{summary.get('accepted')!r}")
        if (number(summary.get("cycles")) is not None
                and int(counts.group(2)) != summary.get("cycles")):
            bad.append(f"the page prints {counts.group(2)} cycles over the summary's "
                       f"{summary.get('cycles')!r}")
    if readings:
        for field, printed, places in (("b1", readings.group(1), 2),
                                       ("b8", readings.group(2), 2),
                                       ("prefill_ms", readings.group(3), 0)):
            value = number(summary.get(field))
            if value is not None and f"{value:.{places}f}" != printed:
                bad.append(f"the page prints {field} {printed} over the summary's {value}")
        if readings.group(4) != summary.get("latest_cycle"):
            bad.append(f"the last accepted the page names is {readings.group(4)} over the "
                       f"summary's {summary.get('latest_cycle')!r}")

    accepted = []
    for path in sorted((Path(root) / "benchmarks" / "ledger").glob("*.json")):
        try:
            row = load(path)
        except (OSError, ValueError):
            continue
        if isinstance(row, dict) and row.get("decision") == "accepted":
            accepted.append(row)
    if not accepted:
        return bad
    accepted.sort(key=lambda row: str(row.get("created_at") or ""))
    last = accepted[-1]
    if summary.get("latest_cycle") != last.get("run_id"):
        bad.append(f"the summary's latest cycle is {summary.get('latest_cycle')!r} over the "
                   f"last accepted row {last.get('run_id')!r}")
    if number(last.get("perf_index")) is not None and (
            number(summary.get("latest_perf_index")) is None
            or abs(summary["latest_perf_index"] - last["perf_index"]) > 1e-9):
        bad.append(f"the summary's latest index is {summary.get('latest_perf_index')!r} "
                   f"over the row's {last.get('perf_index')!r}")
    artifact = (Path(root) / "benchmarks" / "results" / "gates" / str(last.get("run_id"))
                / "comparison.json")
    if not artifact.is_file():
        return bad
    try:
        cases = (load(artifact) or {}).get("metrics") or {}
    except (OSError, ValueError):
        return bad
    for case, field, key in (("decode_b1", "b1", "primary_tok_s"),
                             ("decode_b8", "b8", "primary_tok_s"),
                             ("prefill_512", "prefill_ms", "ttft_p50_ms")):
        value = number((((cases.get(case) or {}).get("candidate")) or {}).get(key))
        printed = number(summary.get(field))
        if value is None or printed is None:
            continue
        if abs(printed - value) > 1e-9 * max(1.0, abs(value)):
            bad.append(f"the summary's {field} is {printed} over the artifact's {value}")
    return bad


def _version_readme_unbound(root) -> list[str]:
    """A version bundle's README must be the page its manifest records.

    Each ``versions/vNNN/README.md`` is the human page for one accepted round: the
    run and the commits, the round's perf_index and cumulative chain, its accuracy
    and worst CV, and a table of the three cases' baseline, candidate and ratio.  The
    arms that read a bundle bind its manifest to the ledger row, its metrics.csv to
    the manifest and its trend.json to the chain, but none of them reads the page:
    the README can print a candidate of 15.94 over a manifest whose candidate is
    70.00, or a CV of 12.8% over a round that recorded 2.6, and the bundle's own
    files still agree with each other.

    Judged inside one page against its own manifest: the run id, the created_at, the
    proposal id and the two commit shas are equal; the perf_index line prints the
    manifest's index at four places; the cumulative line prints the chain at three
    places; the accuracy and the CV_max line print the manifest's accuracy and its
    CV at two places; and each case row's baseline and candidate print at two places
    with its ratio at four.

    Measured: 11 bundles, and every header field and all 27 case cells agree.

    Not judged: the snapshot aside's "N 版" chain length, which the evidence scanner
    already reports as an advisory on the immutable snapshots (v010 and v011 both
    say 8 over ranks 10 and 11), and the endpoint A/B citation inside the cumulative
    line, which no bundle in this tree holds.
    """
    bad: list[str] = []
    bundles = Path(root) / "benchmarks" / "results" / "versions"
    if not bundles.is_dir():
        return bad
    header = re.compile(r"perf_index：\*\*([0-9.]+)×\*\*")
    chain = re.compile(r"^- 累计[^\n]*?\*\*([0-9.]+)×\*\*", re.M)
    quality = re.compile(r"精度：([0-9/]+) · CV_max：([0-9.]+)%")
    cases = re.compile(r"^\| (B1 decode|B8 decode|prefill 512 TTFT) \| ([0-9.]+) (?:tok/s|ms) \| "
                       r"([0-9.]+) (?:tok/s|ms) \| ×([0-9.]+) \|", re.M)
    fields = {
        "run": (re.compile(r"· run `([^`]+)`"), "run_id"),
        "created": (re.compile(r"合入时间：([^\n]+)"), "created_at"),
        "proposal": (re.compile(r"提案：`([^`]+)`"), "proposal_id"),
        "candidate": (re.compile(r"候选 commit：`([^`]+)`"), "candidate_sha"),
        "baseline": (re.compile(r"基线 commit：`([^`]+)`"), "baseline_sha"),
    }

    def printed(actual, places):
        return f"{actual:.{places}f}"

    def agrees(text, actual, places):
        if not isinstance(actual, (int, float)) or isinstance(actual, bool):
            return True
        if text is None:
            return False
        try:
            return abs(float(text) - round(actual, places)) < 1e-9
        except ValueError:
            return False

    for manifest_path in sorted(bundles.glob("v*/manifest.json")):
        version = manifest_path.parent.name
        page = manifest_path.parent / "README.md"
        if not page.is_file():
            continue
        try:
            text = page.read_text(encoding="utf-8")
            manifest = load(manifest_path)
        except (OSError, ValueError, UnicodeDecodeError):
            continue
        if not isinstance(manifest, dict):
            continue
        for label, (pattern, key) in fields.items():
            found = pattern.search(text)
            if found and found.group(1) != manifest.get(key):
                bad.append(f"{version}: the page's {label} is {found.group(1)!r} over the "
                           f"manifest's {manifest.get(key)!r}")
        found = header.search(text)
        if found and not agrees(found.group(1), manifest.get("perf_index"), 4):
            bad.append(f"{version}: the page prints perf_index {found.group(1)} over "
                       f"{manifest.get('perf_index')!r}")
        found = chain.search(text)
        if found and not agrees(found.group(1), manifest.get("cumulative"), 3):
            bad.append(f"{version}: the page prints the chain {found.group(1)}x over "
                       f"{manifest.get('cumulative')!r}")
        found = quality.search(text)
        if found:
            if found.group(1) != manifest.get("accuracy"):
                bad.append(f"{version}: the page prints accuracy {found.group(1)} over "
                           f"{manifest.get('accuracy')!r}")
            if not agrees(found.group(2), manifest.get("cv_max"), 2):
                bad.append(f"{version}: the page prints CV_max {found.group(2)}% over "
                           f"{manifest.get('cv_max')!r}")
        recorded = manifest.get("cases") or {}
        rows = {name: (base, candidate, ratio)
                for name, base, candidate, ratio in cases.findall(text)}
        for label, case in (("B1 decode", "decode_b1"), ("B8 decode", "decode_b8"),
                            ("prefill 512 TTFT", "prefill_512")):
            source = recorded.get(case) if isinstance(recorded, dict) else None
            if not isinstance(source, dict):
                continue
            row = rows.get(label)
            if row is None:
                continue
            for column, actual, places in (("baseline", source.get("baseline"), 2),
                                           ("candidate", source.get("candidate"), 2),
                                           ("ratio", source.get("ratio"), 4)):
                value = row[("baseline", "candidate", "ratio").index(column)]
                if not agrees(value, actual, places):
                    bad.append(f"{version}/{label}: the page prints {column} {value} over "
                               f"the manifest's {actual!r}")
    return bad


def _gate_registry_tally_unbound(root) -> list[str]:
    """The gate registry must list the ledger's rows and count its own entries.

    ``benchmarks/results/gate_registry.json`` is rebuilt from
    ``benchmarks/ledger/*.json``: every entry it carries is one ledger row, the
    entry's decision and ``created_at`` are that row's, the exempt set is the
    rows it names, and the ``by_decision``/``by_status`` crosses and the
    ``summary`` block are counts of its own entries.  A tally that no longer
    counts its rows is a silent lie even when every row alone is right, so this
    reads the numbers back against the population they claim to summarise.
    """
    path = root / "benchmarks/results/gate_registry.json"
    if not path.exists():
        return []
    try:
        registry = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        return [f"gate_registry.json is unreadable: {exc}"]
    if not isinstance(registry, dict):
        return ["gate_registry.json is not an object"]
    entries = registry.get("entries")
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        return ["gate_registry.json carries no entries list"]
    rows = {}
    for item in sorted((root / "benchmarks/ledger").glob("*.json")):
        try:
            row = json.loads(item.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        rows[str(row.get("run_id") or item.stem)] = row
    bad = []
    listed = {}
    for entry in entries:
        run_id = str(entry.get("run_id") or "")
        if not run_id:
            bad.append("a registry entry names no run")
            continue
        if run_id in listed:
            bad.append(f"{run_id}: the registry lists the round twice")
        listed[run_id] = entry
    for run_id in sorted(set(rows) - set(listed)):
        bad.append(f"{run_id}: a ledger row the registry does not list")
    for run_id in sorted(set(listed) - set(rows)):
        bad.append(f"{run_id}: the registry lists a run the ledger does not hold")
    for run_id in sorted(set(rows) & set(listed)):
        entry, row = listed[run_id], rows[run_id]
        decision = row.get("decision")
        if decision not in (None, "") and entry.get("decision") != decision:
            bad.append(f"{run_id}: the registry calls the round "
                       f"{entry.get('decision')!r} over the ledger's {decision!r}")
        created = row.get("created_at")
        if created not in (None, "") and entry.get("created_at") != created:
            bad.append(f"{run_id}: the registry dates the round "
                       f"{entry.get('created_at')!r} over the ledger's {created!r}")

    def cross(key):
        counts = {}
        for entry in entries:
            name = str(entry.get(key))
            counts[name] = counts.get(name, 0) + 1
        return counts

    statuses = cross("status")
    decisions = cross("decision")
    stored_status = registry.get("by_status") or {}
    if not isinstance(stored_status, dict):
        stored_status = {}
    for name, value in stored_status.items():
        if statuses.get(name, 0) != value:
            bad.append(f"by_status[{name!r}] is {value} over the "
                       f"{statuses.get(name, 0)} entries that carry it")
    for name in sorted(set(statuses) - set(stored_status)):
        bad.append(f"by_status does not count the {statuses[name]} entries with "
                   f"status {name!r}")
    stored_decision = registry.get("by_decision") or {}
    if not isinstance(stored_decision, dict):
        stored_decision = {}
    for name, block in stored_decision.items():
        if decisions.get(name, 0) != sum(block.values()):
            bad.append(f"by_decision[{name!r}] sums to {sum(block.values())} over the "
                       f"{decisions.get(name, 0)} entries that carry it")
        for status, value in block.items():
            actual = sum(1 for entry in entries
                         if str(entry.get("decision")) == name
                         and str(entry.get("status")) == status)
            if actual != value:
                bad.append(f"by_decision[{name!r}][{status!r}] is {value} over the "
                           f"{actual} entries that carry both")
    for name in sorted(set(decisions) - set(stored_decision)):
        bad.append(f"by_decision does not count the {decisions[name]} entries with "
                   f"decision {name!r}")
    invariant = registry.get("invariant") or {}
    exempted = sorted(str(entry.get("run_id")) for entry in entries
                      if entry.get("exempt") is True)
    claimed = sorted(str(run_id) for run_id in (invariant.get("exempt_run_ids") or []))
    if exempted != claimed:
        bad.append(f"the invariant exempts {len(claimed)} runs over the "
                   f"{len(exempted)} entries flagged exempt")
    summary = registry.get("summary") or {}
    if not isinstance(summary, dict):
        summary = {}
    measured = statuses.get("measured_clean", 0) + statuses.get("measured_unstable", 0)
    for label, actual, computed in (
            ("entries", len(entries), len(entries)),
            ("gates_assessed_clean", summary.get("gates_assessed_clean"),
             statuses.get("measured_clean", 0)),
            ("measured_entries", summary.get("measured_entries"), measured),
            ("measured_unstable", summary.get("measured_unstable"),
             statuses.get("measured_unstable", 0)),
            ("not_assessed", summary.get("not_assessed"),
             statuses.get("not_assessed", 0)),
            ("recorded_true_unmeasured", summary.get("recorded_true_unmeasured"),
             statuses.get("recorded_true_unmeasured", 0)),
            ("moves", summary.get("moves"),
             statuses.get("recorded_true_unmeasured", 0))):
        if label == "entries":
            if summary.get("entries") != actual:
                bad.append(f"summary entries is {summary.get('entries')} over the "
                           f"{actual} entries carried")
            continue
        if actual != computed:
            bad.append(f"summary {label} is {actual} over the {computed} entries "
                       f"that carry it")
    return bad


def _live_cycles_entry_unbound(root) -> list[str]:
    """Every cycle the dashboard plots must be the ledger row it came from.

    ``benchmarks/results/dashboard/live-cycles-data.js`` is generated from
    ``benchmarks/ledger/*.json`` and is what the live page reads on refresh.
    No arm reads it: the page can plot a round the archive does not hold, print
    a decision the row does not carry, keep a stale perf_index, or hand an
    accepted round the cumulative chain of the round before it, and the
    dashboard.json / trend page arms stay green because they never look here.
    """
    path = root / "benchmarks/results/dashboard/live-cycles-data.js"
    if not path.exists():
        return []
    try:
        text = path.read_text()
    except OSError as exc:
        return [f"live-cycles-data.js is unreadable: {exc}"]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return ["live-cycles-data.js carries no payload"]
    try:
        data = json.loads(text[start:end + 1])
    except ValueError as exc:
        return [f"live-cycles-data.js does not parse as json: {exc}"]
    cycles = data.get("cycles") if isinstance(data, dict) else None
    if not isinstance(cycles, list) or not all(isinstance(c, dict) for c in cycles):
        return ["live-cycles-data.js carries no cycles list"]
    rows = {}
    for item in sorted((root / "benchmarks/ledger").glob("*.json")):
        try:
            row = json.loads(item.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(row, dict):
            rows[str(row.get("run_id") or item.stem)] = row
    bad = []
    if len(cycles) != len(rows):
        bad.append(f"the page plots {len(cycles)} cycles over the archive's "
                   f"{len(rows)} rows")
    plotted = set()
    for cycle in cycles:
        run_id = str(cycle.get("run_id") or "")
        if not run_id:
            bad.append("a plotted cycle names no run")
            continue
        if run_id in plotted:
            bad.append(f"{run_id}: the page plots the round twice")
        plotted.add(run_id)
    for run_id in sorted(set(rows) - plotted):
        bad.append(f"{run_id}: a ledger row the page does not plot")
    for run_id in sorted(plotted - set(rows)):
        bad.append(f"{run_id}: the page plots a run the archive does not hold")

    def same(left, right):
        if left is None or right is None:
            return left is right
        if isinstance(left, bool) or isinstance(right, bool):
            return left == right
        if isinstance(left, str) or isinstance(right, str):
            return left == right
        try:
            return abs(float(left) - float(right)) <= 1e-12 * max(
                1.0, abs(float(left)), abs(float(right)))
        except (TypeError, ValueError):
            return left == right

    chain = 1.0
    previous = None
    for index, cycle in enumerate(cycles):
        run_id = str(cycle.get("run_id") or "")
        if cycle.get("n") != index + 1:
            bad.append(f"{run_id or index}: the page numbers the round "
                       f"{cycle.get('n')!r} at position {index + 1}")
        created = cycle.get("created_at")
        if isinstance(created, str) and isinstance(previous, str) and created < previous:
            bad.append(f"{run_id}: the page plots the round before {previous}")
        if isinstance(created, str):
            previous = created
        row = rows.get(run_id)
        if row is None:
            continue
        row_created = row.get("created_at")
        if row_created not in (None, "") and cycle.get("created_at") != row_created:
            bad.append(f"{run_id}: the page dates the round "
                       f"{cycle.get('created_at')!r} over the ledger's {row_created!r}")
        decision = row.get("decision")
        if decision not in (None, "") and cycle.get("decision") != decision:
            bad.append(f"{run_id}: the page calls the round "
                       f"{cycle.get('decision')!r} over the ledger's {decision!r}")
        if cycle.get("accepted") is not (decision == "accepted"):
            bad.append(f"{run_id}: the page marks accepted={cycle.get('accepted')!r} "
                       f"over the ledger's decision {decision!r}")
        if not same(cycle.get("perf_index"), row.get("perf_index")):
            bad.append(f"{run_id}: the page plots perf_index "
                       f"{cycle.get('perf_index')!r} over the ledger's "
                       f"{row.get('perf_index')!r}")
        wanted = row.get("proposal_id") or None
        if (cycle.get("proposal_id") or None) != wanted:
            bad.append(f"{run_id}: the page names proposal "
                       f"{cycle.get('proposal_id')!r} over the ledger's {wanted!r}")
        candidate = row.get("candidate") if isinstance(row.get("candidate"), dict) else {}
        sha = str(candidate.get("sha") or "")
        printed = cycle.get("sha")
        if printed not in (None, "", "—"):
            if not sha:
                bad.append(f"{run_id}: the page prints commit {printed!r} over a row "
                           f"that records none")
            elif not sha.startswith(str(printed)):
                bad.append(f"{run_id}: the page prints commit {printed!r} over the "
                           f"ledger's {sha[:8]!r}")
        accuracy = row.get("accuracy") if isinstance(row.get("accuracy"), dict) else {}
        block = cycle.get("accuracy") if isinstance(cycle.get("accuracy"), dict) else {}
        recorded = (accuracy.get("exact"), accuracy.get("total"), accuracy.get("passed"))
        plotted_accuracy = (block.get("exact"), block.get("total"), block.get("passed"))
        if recorded != (None, None, None) and recorded != plotted_accuracy:
            bad.append(f"{run_id}: the page prints accuracy {plotted_accuracy!r} over "
                       f"the ledger's {recorded!r}")
        metrics = row.get("metrics") if isinstance(row.get("metrics"), dict) else {}
        for name, field, ratio_key in (
                ("decode_b1", "primary_tok_s", "ratio_tok_s"),
                ("decode_b8", "primary_tok_s", "ratio_tok_s"),
                ("prefill_512", "ttft_p50_ms", "ratio_ttft_base_over_candidate")):
            cell = (cycle.get("cases") or {}).get(name)
            if not isinstance(cell, dict):
                continue
            source = metrics.get(name) if isinstance(metrics.get(name), dict) else {}
            base = (source.get("baseline") or {}).get(field)
            cand = (source.get("candidate") or {}).get(field)
            if not all(isinstance(value, (int, float)) and value > 0
                       for value in (base, cand)):
                if cell.get("baseline") is not None or cell.get("candidate") is not None:
                    bad.append(f"{run_id}/{name}: the page plots a reading over a row "
                               f"that carries none")
                continue
            if not same(cell.get("baseline"), base) or not same(cell.get("candidate"), cand):
                bad.append(f"{run_id}/{name}: the page plots "
                           f"{cell.get('baseline')!r} -> {cell.get('candidate')!r} over "
                           f"the row's {base!r} -> {cand!r}")
            recorded_ratio = source.get(ratio_key)
            if isinstance(recorded_ratio, (int, float)) and not same(cell.get("ratio"),
                                                                    recorded_ratio):
                bad.append(f"{run_id}/{name}: the page plots the ratio "
                           f"{cell.get('ratio')!r} over the row's {recorded_ratio!r}")
        if decision == "accepted" and isinstance(row.get("perf_index"), (int, float)):
            chain *= float(row["perf_index"])
        if not same(cycle.get("cumulative"), chain):
            bad.append(f"{run_id}: the page plots the chain {cycle.get('cumulative')!r} "
                       f"over the {chain!r} its accepted rows multiply to")
    return bad


def _ledger_index_run_list_unbound(root) -> list[str]:
    """The run index the live page pages through must be the archive's own order.

    ``benchmarks/results/dashboard/ledger-index.json`` is the list of runs the
    dashboard walks: its ``runs`` array, its ``count``, its ``gate`` bar and the
    ``generated_at`` stamp it was built at.  No arm reads it, so the page can
    page through a list that drops a round, repeats one, sits in the wrong
    order, or was built at a different instant than the cycle data beside it.
    """
    path = root / "benchmarks/results/dashboard/ledger-index.json"
    if not path.exists():
        return []
    try:
        index = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        return [f"ledger-index.json is unreadable: {exc}"]
    if not isinstance(index, dict):
        return ["ledger-index.json is not an object"]
    runs = index.get("runs")
    if not isinstance(runs, list) or not all(isinstance(r, str) for r in runs):
        return ["ledger-index.json carries no runs list"]
    rows = {}
    for item in sorted((root / "benchmarks/ledger").glob("*.json")):
        try:
            row = json.loads(item.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(row, dict):
            rows[str(row.get("run_id") or item.stem)] = row
    bad = []
    if index.get("count") != len(runs):
        bad.append(f"the index counts {index.get('count')!r} runs over the {len(runs)} "
                   f"it lists")
    if len(runs) != len(rows):
        bad.append(f"the index lists {len(runs)} runs over the archive's {len(rows)}")
    seen = set()
    for run_id in runs:
        if run_id in seen:
            bad.append(f"{run_id}: the index lists the round twice")
        seen.add(run_id)
    for run_id in sorted(set(rows) - seen):
        bad.append(f"{run_id}: a ledger row the index does not list")
    for run_id in sorted(seen - set(rows)):
        bad.append(f"{run_id}: the index lists a run the archive does not hold")
    previous = None
    for run_id in runs:
        row = rows.get(run_id)
        created = (row or {}).get("created_at")
        if not isinstance(created, str):
            continue
        if isinstance(previous, tuple) and created < previous[1]:
            bad.append(f"{run_id}: the index lists the round before {previous[0]}, "
                       f"which the archive dates later")
        previous = (run_id, created)
    live = root / "benchmarks/results/dashboard/live-cycles-data.js"
    if live.exists():
        try:
            text = live.read_text()
            payload = json.loads(text[text.find("{"):text.rfind("}") + 1])
        except (OSError, ValueError):
            payload = None
        if isinstance(payload, dict):
            if index.get("gate") != payload.get("gate"):
                bad.append(f"the index carries the gate bar {index.get('gate')!r} over the "
                           f"cycle data's {payload.get('gate')!r}")
            if index.get("generated_at") != payload.get("built_at"):
                bad.append(f"the index is stamped {index.get('generated_at')!r} over the "
                           f"cycle data's {payload.get('built_at')!r}")
    return bad


def _registry_g4_invariant_unbound(root) -> list[str]:
    """The registry's recorded G4 invariant must hold on the archive it claims.

    ``gate_registry.json`` carries an ``invariant`` block: the boundary run that
    closes the grandfather window, the run ids exempted from the rule, the rule
    itself, and ``violations`` -- the rounds the last build found breaking it.
    The tallies beside the block are read by other arms; the block's own claim is
    not checked against the ledger, so the registry can publish an empty
    violation list over an archive that breaks the rule, or exempt a round that
    its own entry does not mark exempt.

    Judged: every ledger row recorded after the boundary run that ticks
    ``G4_reproducibility`` without recording metrics must appear in
    ``violations`` (and every listed violation must be such a row); every exempt
    run id must be marked ``exempt: true`` on its own registry entry when that
    entry exists.

    Measured: boundary 131730, 1400 rows after it, 23 exemptions, none exempt
    entry missing the flag, and no violating row -- the list is empty and the
    archive agrees.

    Not judged: rows at or before the boundary (the window the exemptions
    closed), an exempt id with no entry and no row, a row that ticks the gate
    and records metrics, and a registry without an ``invariant`` block.
    """
    path = Path(root) / "benchmarks/results/gate_registry.json"
    ledger = Path(root) / "benchmarks/ledger"
    if not path.is_file() or not ledger.is_dir():
        return []
    try:
        registry = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        return [f"gate_registry.json is unreadable: {exc}"]
    if not isinstance(registry, dict):
        return []
    invariant = registry.get("invariant")
    if not isinstance(invariant, dict):
        return []
    boundary = invariant.get("boundary_run_id")
    exempt = invariant.get("exempt_run_ids")
    listed = invariant.get("violations")
    if not isinstance(boundary, str) or not isinstance(exempt, list) \
            or not isinstance(listed, list):
        return []
    rows = {}
    for item in sorted(ledger.glob("*.json")):
        try:
            row = json.loads(item.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(row, dict):
            rows[str(row.get("run_id") or item.stem)] = row
    if not rows or boundary not in rows:
        return []
    edge = rows[boundary].get("created_at")
    if not isinstance(edge, str):
        return []
    exempt_ids = {run for run in exempt if isinstance(run, str)}
    expected = set()
    for run_id, row in rows.items():
        if run_id in exempt_ids:
            continue
        created = row.get("created_at")
        if not isinstance(created, str) or created <= edge:
            continue
        gates = row.get("gates")
        if not isinstance(gates, dict) or gates.get("G4_reproducibility") is not True:
            continue
        if row.get("metrics"):
            continue
        expected.add(run_id)
    printed = set()
    for item in listed:
        if isinstance(item, str):
            printed.add(item)
        elif isinstance(item, dict) and isinstance(item.get("run_id"), str):
            printed.add(item["run_id"])
    bad = []
    for run_id in sorted(expected - printed):
        bad.append(f"{run_id}: recorded after the {boundary} window with G4_reproducibility "
                   f"and no metrics, but the registry does not list it")
    for run_id in sorted(printed - expected):
        bad.append(f"{run_id}: the registry lists a violation that its own row does not "
                   f"record")
    entries = registry.get("entries")
    if isinstance(entries, list):
        by_run = {str(entry.get("run_id")): entry for entry in entries
                  if isinstance(entry, dict) and entry.get("run_id") is not None}
        for run_id in sorted(exempt_ids):
            entry = by_run.get(run_id)
            if isinstance(entry, dict) and entry.get("exempt") is not True:
                bad.append(f"{run_id}: the invariant exempts it but its own entry is not "
                           f"marked exempt")
    return bad


def _dashboard_version_list_unbound(root) -> list[str]:
    """The board's published-version list must be the bundles' own manifests.

    ``dashboard.json`` carries a ``versions`` array beside its per-cycle series:
    the label, run id, created_at, perf_index, cumulative product and candidate
    sha of every published version, which is what the page's version strip is
    built from.  The arms that read the board read its ``summary`` and its
    ``cycles``; none reads this array, so the strip can label a version with
    another round's perf_index, pair a cumulative with the wrong candidate, or
    date a version before the one above it, and the series beside it stays green.

    Measured: 11 entries, each one agreeing with its own manifest on the six
    fields, in the bundles' own order.

    Not judged: an entry whose ``version`` names no bundle on disk (the board may
    outlive a directory this checkout does not carry); a field one side leaves
    out (absence states no number); a tree with no ``dashboard.json``, no
    ``versions`` list, or no bundles at all.
    """
    board_path = Path(root) / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    versions_dir = Path(root) / "benchmarks" / "results" / "versions"
    if not board_path.is_file() or not versions_dir.is_dir():
        return []
    if not any(path.is_dir() for path in versions_dir.glob("v*")):
        return []
    try:
        board = json.loads(board_path.read_text())
    except (OSError, ValueError) as exc:
        return [f"dashboard.json is unreadable: {exc}"]
    if not isinstance(board, dict):
        return []
    entries = board.get("versions")
    if not isinstance(entries, list):
        return []

    def same(left, right) -> bool:
        if not isinstance(left, (int, float)) or not isinstance(right, (int, float)):
            return False
        if isinstance(left, bool) or isinstance(right, bool):
            return False
        return abs(left - right) <= 1e-9 * max(1.0, abs(right))

    bad = []
    seen = set()
    previous = None
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = entry.get("version")
        if not isinstance(name, str) or not name:
            continue
        if name in seen:
            bad.append(f"the board lists {name} twice")
        seen.add(name)
        manifest_path = versions_dir / name / "manifest.json"
        if not manifest_path.is_file():
            continue
        try:
            manifest = json.loads(manifest_path.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict):
            continue
        for field in ("run_id", "created_at", "candidate_sha"):
            if entry.get(field) is None:
                continue
            if entry.get(field) != manifest.get(field):
                bad.append(f"{name}: the board states {field} {entry.get(field)!r} over the "
                           f"manifest's {manifest.get(field)!r}")
        for field in ("perf_index", "cumulative"):
            left, right = entry.get(field), manifest.get(field)
            if left is None:
                continue
            if same(left, right):
                continue
            bad.append(f"{name}: the board states {field} {left!r} over the manifest's "
                       f"{right!r}")
        created = manifest.get("created_at")
        if isinstance(created, str):
            if isinstance(previous, tuple) and created < previous[1]:
                bad.append(f"{name}: the board lists it before {previous[0]}, which the "
                           f"bundles date earlier")
            previous = (name, created)
    return bad


def _dashboard_page_census_unbound(root) -> list[str]:
    """The static dashboard's headline numbers must be the archive's own census.

    ``benchmarks/results/dashboard/index.html`` is the page a reader opens: it
    prints "合入 / 总轮次" as a pair, the chained ratio with the number of versions
    it multiplies, the cycle count above the curve, and one card per published
    version.  The arms that read the page's data files bind those files; nothing
    reads the page itself, so the rendered page can carry a stale census -- a
    pair from before the last round, a chain over one version fewer, a curve
    count that dropped the round it plots -- while every JSON beside it agrees.

    Measured: 1451 ledger rows and 11 accepted ones printed as 11 / 1451, the
    chain 2.8370 printed as 2.837 over 11 版, 1451 个周期 above the curve, and 11
    version cards for 11 bundles.

    Not judged: a page missing any of these marks (the markup may change and an
    absent mark states no number); a tree without ledger rows or without a
    ``dashboard/index.html`` at all.
    """
    page = Path(root) / "benchmarks" / "results" / "dashboard" / "index.html"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not page.is_file() or not ledger.is_dir():
        return []
    try:
        text = page.read_text()
    except OSError as exc:
        return [f"dashboard/index.html is unreadable: {exc}"]
    rows = []
    for item in sorted(ledger.glob("*.json")):
        try:
            row = json.loads(item.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(row, dict):
            rows.append(row)
    if not rows:
        return []
    accepted = [row for row in rows if row.get("decision") == "accepted"]
    chain = 1.0
    for row in accepted:
        value = row.get("perf_index")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            chain *= float(value)
    bad = []
    pair = re.search(r"合入\s*/\s*总轮次</div><div class=\"kpi-value\">"
                     r"(\d+)\s*/\s*(\d+)<", text)
    if pair:
        merged, total = int(pair.group(1)), int(pair.group(2))
        if merged != len(accepted):
            bad.append(f"the page headlines {merged} merged rounds over the archive's "
                       f"{len(accepted)} accepted rows")
        if total != len(rows):
            bad.append(f"the page headlines {total} rounds over the archive's {len(rows)}")
    cum = re.search(r"<div class=\"kpi-value\">([0-9.]+)×</div>"
                    r"<div class=\"kpi-note\">(\d+)\s*版同轮比值连乘", text)
    if cum:
        printed, versions = float(cum.group(1)), int(cum.group(2))
        if abs(printed - round(chain, 3)) > 1e-9:
            bad.append(f"the page prints the chain {printed!r} over the {round(chain, 3)!r} "
                       f"its accepted rows multiply to")
        if versions != len(accepted):
            bad.append(f"the page multiplies {versions} versions over the archive's "
                       f"{len(accepted)} accepted rows")
    hint = re.search(r"<span class=\"hint\">(\d+)\s*个周期", text)
    if hint and int(hint.group(1)) != len(rows):
        bad.append(f"the curve announces {int(hint.group(1))} cycles over the archive's "
                   f"{len(rows)} rows")
    versions_dir = Path(root) / "benchmarks" / "results" / "versions"
    if versions_dir.is_dir():
        bundles = [p for p in versions_dir.glob("v*") if p.is_dir()]
        cards = text.count('class="vcard"')
        if cards != len(bundles):
            bad.append(f"the page draws {cards} version cards over the {len(bundles)} "
                       f"bundles on disk")
    return bad


def _version_ledger_snapshot_unbound(root) -> list[str]:
    """Each version bundle freezes the ledger row it was cut from.

    ``benchmarks/results/versions/vNNN/ledger.jsonl`` is the bundle's own copy of
    the round it publishes: one JSON object, the same row the archive keeps in
    ``benchmarks/ledger/<run_id>.json``.  The index arms bind the manifests to the
    archive; nothing binds the frozen snapshot sitting beside them, so a bundle
    can ship a copy of another round, an older draft of its own row, or a stale
    one whose decision and perf_index no longer match, and every manifest still
    reads fine.

    Measured: 11 bundles, 11 snapshots, each one object agreeing with its own
    archive row on the seven provenance fields, each under a manifest naming the
    same run, the bundles in the archive's own created_at order.

    Not judged: keys the archive gained after the bundle was cut (the snapshot is
    frozen at cut time, so a later enrichment is not a contradiction); which
    accepted cycles have a bundle at all (that population is the index arm's);
    bundles whose manifest is already red.
    """
    fields = ("run_id", "created_at", "branch", "proposal_id", "agent",
              "decision", "perf_index")
    ledger = Path(root) / "benchmarks" / "ledger"
    rows = {}
    if ledger.is_dir():
        for item in sorted(ledger.glob("*.json")):
            try:
                row = json.loads(item.read_text())
            except (OSError, ValueError):
                continue
            if isinstance(row, dict):
                rows[str(row.get("run_id") or item.stem)] = row
    bundle_root = Path(root) / "benchmarks" / "results" / "versions"
    if not bundle_root.is_dir():
        return []
    bad: list[str] = []
    seen = set()
    previous = None
    for bundle in sorted(bundle_root.glob("v*")):
        path = bundle / "ledger.jsonl"
        if not path.is_file():
            continue
        name = bundle.name
        try:
            text = path.read_text()
        except OSError as exc:
            bad.append(f"versions/{name}: the snapshot is unreadable: {exc}")
            continue
        try:
            snap, end = json.JSONDecoder().raw_decode(text.lstrip())
        except ValueError as exc:
            bad.append(f"versions/{name}: the snapshot is not one JSON object: {exc}")
            continue
        if not isinstance(snap, dict):
            bad.append(f"versions/{name}: the snapshot is not an object")
            continue
        if text.lstrip()[end:].strip():
            bad.append(f"versions/{name}: the snapshot holds more than one record")
            continue
        run_id = snap.get("run_id")
        if not isinstance(run_id, str) or not run_id:
            bad.append(f"versions/{name}: the snapshot names no run")
            continue
        if run_id in seen:
            bad.append(f"versions/{name}: the snapshot repeats run {run_id}")
        seen.add(run_id)
        row = rows.get(run_id)
        if row is None:
            bad.append(f"versions/{name}: freezes run {run_id}, which the archive "
                       f"does not hold")
            continue
        for field in fields:
            left, right = snap.get(field), row.get(field)
            if field == "perf_index" and all(isinstance(v, (int, float))
                                             and not isinstance(v, bool)
                                             for v in (left, right)):
                if abs(float(left) - float(right)) > 1e-9:
                    bad.append(f"versions/{name}: states {field} {left!r} over the "
                               f"archive's {right!r}")
                continue
            if left != right:
                bad.append(f"versions/{name}: states {field} {left!r} over the "
                           f"archive's {right!r}")
        manifest_path = bundle / "manifest.json"
        if manifest_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text())
            except (OSError, ValueError):
                manifest = None
            if isinstance(manifest, dict) and "run_id" in manifest \
                    and manifest.get("run_id") != run_id:
                bad.append(f"versions/{name}: freezes run {run_id} under a manifest "
                           f"for {manifest.get('run_id')!r}")
        created = snap.get("created_at")
        if isinstance(created, str):
            if isinstance(previous, tuple) and created < previous[1]:
                bad.append(f"versions/{name}: freezes run {run_id} cut before "
                           f"{previous[0]}, which the bundles place earlier")
            previous = (run_id, created)
    return bad


def _proposals_header_unbound(root) -> list[str]:
    """A gate proposal file's own header must agree with the archive's row.

    ``benchmarks/results/gates/<run>/proposals.json`` opens with the round's
    identity: which run it was written for, which commit it was written on, and
    which agent wrote it.  The archive already holds the same three facts in
    ``benchmarks/ledger/<run>.json``.  This arm reads the header back and
    measures it against the row, so a file that restates the round under another
    run, another base, or another agent contradicts the archive.

    Nearly half the population wrote a bare list of proposals with no header at
    all, and the older rows that do carry a header leave ``base_sha`` or
    ``agent`` out.  Absence states no number: a field is compared only where
    both sides state it, and a list-shaped file states nothing.
    """
    gates = root / "benchmarks/results/gates"
    if not gates.is_dir():
        return []
    bad = []
    for path in sorted(gates.glob("*/proposals.json")):
        prop = load(path)
        if not isinstance(prop, dict):
            continue
        run_id = path.parent.name
        row = load(root / "benchmarks/ledger" / f"{run_id}.json")
        if not isinstance(row, dict):
            continue
        stated = prop.get("run_id")
        if isinstance(stated, str) and stated and stated != run_id:
            bad.append(f"gates/{run_id}/proposals.json: states run {stated!r} in a "
                       f"directory for {run_id}")
        for field in ("base_sha", "agent"):
            left = prop.get(field)
            right = row.get(field)
            if not isinstance(left, str) or not left:
                continue
            if not isinstance(right, str) or not right:
                continue
            if left != right:
                bad.append(f"gates/{run_id}/proposals.json: states {field} {left!r} "
                           f"where the row states {right!r}")
    return bad


def _gate_dir_run_identity_unbound(root) -> list[str]:
    """Every artifact in a gate directory must name that directory's run.

    A round's directory is the only place its artifacts live together:
    ``proposals.json``, ``proposals_decision.json``, ``no_gate.json``,
    ``pytest.json`` and ``gate.json``.  Each of them may carry a ``run_id``, and
    the archive's own identity for the round is the directory name.  This arm
    reads that field back out of all five names, so an artifact copied in from
    another round -- or the same round rewritten under a different id -- cannot
    sit beside the rest while the directory still reads as one run.

    Run ids were written both as strings and as integers, and one early round
    zero-pads its directory, so a value is compared by its decimal spelling
    rather than by its type.  A file that states no ``run_id`` states nothing.
    """
    gates = root / "benchmarks/results/gates"
    if not gates.is_dir():
        return []
    names = ("proposals.json", "proposals_decision.json", "no_gate.json",
             "pytest.json", "gate.json")

    def spelling(value):
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return str(value)
        if isinstance(value, str):
            text = value.strip()
            if text.isdigit():
                return str(int(text))
            return text or None
        return None

    bad = []
    for gate in sorted(p for p in gates.iterdir() if p.is_dir()):
        run = spelling(gate.name)
        stated = {}
        for name in names:
            path = gate / name
            if not path.is_file():
                continue
            body = load(path)
            if not isinstance(body, dict) or "run_id" not in body:
                continue
            value = spelling(body.get("run_id"))
            if value is None:
                continue
            stated[name] = value
            if value != run:
                bad.append(f"gates/{gate.name}/{name}: states run "
                           f"{body.get('run_id')!r} in a directory for {gate.name}")
        if len(set(stated.values())) > 1:
            bad.append(f"gates/{gate.name}: its own artifacts name {len(set(stated.values()))} "
                       f"different runs ({', '.join(f'{n}={v}' for n, v in sorted(stated.items()))})")
    return bad


def _perf_trend_figure_unbound(root) -> list[str]:
    """The committed trend figure must plot the archive's own rows.

    ``benchmarks/results/figs/perf_trend.svg`` is the picture beside
    ``PERF_TREND.md``: its first series is the accepted versions drawn on their
    own scale, its second is every other row that recorded a ``perf_index``, and
    the y axis is the metric itself.  The figure is regenerated with the rest of
    the artifacts but nothing read it back, so a picture can plot another set of
    numbers while the table beside it stays correct.

    The pixels are read the way the drawing wrote them: the y-axis tick labels
    give the scale, the circles give one point per row, and the second series
    begins where the x coordinate falls back.  A point is the row's metric when
    it decodes to it within the half-pixel the drawing rounds to.
    """
    path = root / "benchmarks/results/figs/perf_trend.svg"
    if not path.is_file():
        return []
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return []
    points = [(float(x), float(y)) for x, y in
              re.findall(r'<circle cx="([-\d.]+)" cy="([-\d.]+)"', text)]
    ticks = sorted(((float(v), float(y)) for y, v in
                    re.findall(r'<text x="54" y="([-\d.]+)"[^>]*>([-\d.]+)</text>', text)))
    grids = sorted({float(y) for y in
                    re.findall(r'<line x1="62" y1="([-\d.]+)" x2="604"', text)},
                   reverse=True)
    if len(points) < 2 or len(ticks) < 2 or len(grids) < len(ticks):
        return []
    (v0, _), (v1, _) = ticks[0], ticks[-1]
    y0, y1 = grids[0], grids[len(ticks) - 1]
    if y0 == y1 or v1 == v0:
        return []
    scale = (y0 - y1) / (v1 - v0)

    def metric(cy):
        return v0 + (y0 - cy) / scale

    split = len(points)
    for index in range(1, len(points)):
        if points[index][0] < points[index - 1][0]:
            split = index
            break

    rows = []
    for row_path in sorted((root / "benchmarks/ledger").glob("*.json")):
        row = load(row_path)
        if isinstance(row, dict) and isinstance(row.get("perf_index"), (int, float)) \
                and not isinstance(row.get("perf_index"), bool):
            rows.append(row)
    rows.sort(key=lambda row: (str(row.get("created_at") or ""), str(row.get("run_id") or "")))
    accepted = [row for row in rows if row.get("decision") == "accepted"]
    rest = [row for row in rows if row.get("decision") != "accepted"]

    bad = []
    for name, drawn, wanted, start in (("accepted", points[:split], accepted, 0),
                                       ("other", points[split:], rest, split)):
        if len(drawn) != len(wanted):
            bad.append(f"figs/perf_trend.svg: draws {len(drawn)} {name} points over "
                       f"{len(wanted)} rows that recorded a metric")
            continue
        for offset, (row, (_, cy)) in enumerate(zip(wanted, drawn)):
            value = metric(cy)
            if abs(value - row.get("perf_index")) > 5e-4:
                bad.append(f"figs/perf_trend.svg: {name} point {start + offset} plots "
                           f"{value:.4f} over {row.get('run_id')}'s "
                           f"{row.get('perf_index')!r}")
                break
    return bad


def _registry_entry_reading_unbound(root) -> list[str]:
    """A registry entry's own reading of its row must be that row's reading.

    Each entry in ``benchmarks/results/gate_registry.json`` states two facts
    about the round that no tally can see: whether it *measured* anything
    (``metrics``: ``measured``, ``empty`` or ``null``) and whether the
    reproducibility gate was *recorded* (``recorded_g4``).  The ledger row is
    the only other place those two readings live, so an entry can call a
    metricless round measured, or record a gate whose tick its row never set,
    while every count and cross in the same file still adds up.

    The entry's decision and date are already read by the tallies arm and are
    not read again here.
    """
    path = root / "benchmarks/results/gate_registry.json"
    if not path.is_file():
        return []
    registry = load(path)
    entries = registry.get("entries") if isinstance(registry, dict) else None
    if not isinstance(entries, list):
        return []
    rows = {}
    for item in sorted((root / "benchmarks/ledger").glob("*.json")):
        row = load(item)
        if isinstance(row, dict):
            rows[str(row.get("run_id") or item.stem)] = row
    bad = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        run_id = str(entry.get("run_id") or "")
        row = rows.get(run_id)
        if row is None:
            continue
        metrics = row.get("metrics")
        if metrics is None:
            shape = "null"
        elif isinstance(metrics, dict) and not metrics:
            shape = "empty"
        else:
            shape = "measured"
        stated = entry.get("metrics")
        if isinstance(stated, str) and stated in ("measured", "empty", "null") \
                and stated != shape:
            bad.append(f"{run_id}: the registry calls the round's metrics "
                       f"{stated!r} over the ledger's {shape!r}")
        tick = (row.get("gates") or {}).get("G4_reproducibility")
        recorded = entry.get("recorded_g4")
        if isinstance(tick, bool) and isinstance(recorded, bool) and recorded is not tick:
            bad.append(f"{run_id}: the registry records G4 as {recorded} over the "
                       f"ledger's {tick}")
    return bad


def _gate_registry_md_table_unbound(root) -> list[str]:
    """The registry page's full table must list the registry's own entries.

    ``benchmarks/results/GATE_REGISTRY.md`` is the page a reader opens: its
    "全表" lists one row per ledger entry with that entry's decision, recorded
    and structural G4 readings, and metrics word.  ``gate_registry.json`` is the
    same census in machine form, and the checks that read the archive read the
    JSON.  The page is only protected by the byte comparison that regenerates it,
    so a hand-edited table can tell a different story about every round while the
    JSON beside it stays right.

    A cell is read as the page wrote it: bold and warning marks are dropped, and
    the em dash the page prints for an unmeasured gate states no value.
    """
    page = root / "benchmarks/results/GATE_REGISTRY.md"
    registry_path = root / "benchmarks/results/gate_registry.json"
    if not page.is_file() or not registry_path.is_file():
        return []
    try:
        text = page.read_text(errors="replace")
    except OSError:
        return []
    registry = load(registry_path)
    entries = registry.get("entries") if isinstance(registry, dict) else None
    if not isinstance(entries, list):
        return []
    order = [str(entry.get("run_id") or "") for entry in entries
             if isinstance(entry, dict)]
    entries = {str(entry.get("run_id") or ""): entry for entry in entries
               if isinstance(entry, dict)}

    def cell(value):
        if value is None:
            return None
        if isinstance(value, bool):
            return "true" if value else "false"
        return str(value)

    def printed(value):
        value = value.replace("**", "").replace("⚠", "").strip()
        if value in ("true", "false"):
            return value
        if value in ("—", "-", ""):
            return None
        return value

    listed = []
    started = False
    for line in text.splitlines():
        if line.startswith("| run_id | decision |"):
            started = True
            continue
        if not started:
            continue
        if not line.startswith("| "):
            if listed:
                break
            continue
        cells = [part.strip() for part in line.strip().strip("|").split("|")]
        if len(cells) != 7 or set(cells[0]) <= set("-: "):
            continue
        listed.append(cells)

    if not started:
        return []
    bad = []
    if len(listed) != len(entries):
        bad.append(f"GATE_REGISTRY.md: the table lists {len(listed)} rows over the "
                   f"registry's {len(entries)} entries")
    seen = set()
    for cells in listed:
        run_id = cells[0]
        if run_id in seen:
            bad.append(f"GATE_REGISTRY.md: the table lists {run_id} twice")
        seen.add(run_id)
        entry = entries.get(run_id)
        if entry is None:
            bad.append(f"GATE_REGISTRY.md: the table lists a run the registry does "
                       f"not hold ({run_id})")
            continue
        for index, key in ((1, "decision"), (2, "recorded_g4"),
                           (3, "structural_g4"), (4, "metrics")):
            left, right = printed(cells[index]), cell(entry.get(key))
            if left != right:
                bad.append(f"GATE_REGISTRY.md: {run_id} prints {key} {left!r} over "
                           f"the registry's {right!r}")
        if entry.get("run_id") != run_id:
            bad.append(f"GATE_REGISTRY.md: the table renames an entry to {run_id}")
    if not bad and [cells[0] for cells in listed] != order:
        bad.append("GATE_REGISTRY.md: the table is not the registry's own entry order")
    return bad


def _runbook_heading_sequence_unbound(root) -> list[str]:
    """The runbook numbers its own sections.  A number that heads two sections,
    or that goes backwards, tells a reader an order the file does not have."""
    import re

    runbook = root / "docs" / "CYCLE_RUNBOOK.md"
    if not runbook.is_file():
        return []
    text = runbook.read_text(encoding="utf-8", errors="replace")
    numbers = []
    for line in text.splitlines():
        found = re.match(r"^##\s+7\.(\d{3})\b", line)
        if found:
            numbers.append(int(found.group(1)))
    if not numbers:
        return []
    bad: list[str] = []
    seen = set()
    prev = None
    for number in numbers:
        if number in seen:
            bad.append(f"7.{number:03d} heads more than one section")
        seen.add(number)
        if prev is not None and number <= prev:
            bad.append(
                f"7.{number:03d} comes after 7.{prev:03d}, so the numbering "
                "goes backwards"
            )
        prev = number
    return bad


def _scripts_define_once_unbound(root) -> list[str]:
    """A script defines each top-level function once.  A second ``def`` of the same
    name silently replaces the first, so the reading the file appears to make is
    not the one that runs."""
    import re

    scripts = root / "scripts"
    if not scripts.is_dir():
        return []
    bad: list[str] = []
    for path in sorted(scripts.glob("*.py")):
        if path.name == "run_gate.py":
            # the gate runner is a timed path; this arm reads no timed file
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        seen: dict[str, int] = {}
        for line in text.splitlines():
            found = re.match(r"^def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", line)
            if found:
                seen[found.group(1)] = seen.get(found.group(1), 0) + 1
        for name, count in seen.items():
            if count > 1:
                bad.append(f"scripts/{path.name} defines {name} {count} times")
    return bad


def _proposal_outcome_word_unbound(root) -> list[str]:
    """A proposal that states its own outcome must be decided that way: the one
    the decision file approves is the one that says approved, and every proposal
    that says rejected is on the rejected list."""
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return []
    bad: list[str] = []
    for directory in sorted(p for p in gates.iterdir() if p.is_dir()):
        props_path = directory / "proposals.json"
        decision_path = directory / "proposals_decision.json"
        if not (props_path.is_file() and decision_path.is_file()):
            continue
        props = load(props_path)
        decision = load(decision_path)
        if props is None or decision is None:
            continue
        items = props.get("proposals") if isinstance(props, dict) else props
        if not isinstance(items, list) or not isinstance(decision, dict):
            continue
        approved = decision.get("approved") or {}
        approved_id = approved.get("id") if isinstance(approved, dict) else None
        rejected = decision.get("rejected")
        rejected_ids = set()
        if isinstance(rejected, list):
            for item in rejected:
                if isinstance(item, dict) and isinstance(item.get("id"), str):
                    rejected_ids.add(item["id"])
        for item in items:
            if not isinstance(item, dict):
                continue
            word = item.get("outcome")
            pid = item.get("id")
            if not isinstance(word, str) or not isinstance(pid, str):
                continue
            if word == "approved":
                if approved_id != pid:
                    bad.append(
                        f"gates/{directory.name}/proposals.json calls {pid} approved, "
                        f"but proposals_decision.json approves {approved_id!r}"
                    )
            elif word == "rejected" and pid not in rejected_ids:
                bad.append(
                    f"gates/{directory.name}/proposals.json calls {pid} rejected, "
                    "but proposals_decision.json does not list it as rejected"
                )
    return list(dict.fromkeys(bad))


def _runbook_start_clock_unbound(root) -> list[str]:
    """A runbook section's stated 起 must be the clock its run id names.

    A closing section opens its timing sentence with the minute the cycle was
    taken -- "起 HH:MM:SS" -- and that reading is not free prose: the guard names
    the round ``HHMMSS`` from the same clock, so the two are the same instant
    written twice.  ``_runbook_clock_claim_unbound`` reads the sentence's three
    readings against each other (T+6 is start + 6 min, the commit is inside the
    box) but takes 起 as given, so a section can carry a start copied from the
    previous round -- the shape that appears when a closing sentence is written
    from memory instead of from ``date`` -- and the deadline, the verdict and the
    commit time all stay consistent with the wrong minute.

    The tolerance is two seconds: the run id is cut to the second by the guard,
    and the prose reading is taken a moment later by hand, so four published
    sections differ by exactly one second (7.567, 7.588, 7.605, 7.622 -- three
    trail, one leads).  Anything past that is a different instant, not a rounding.

    Measured: 85 sections state a start beside a run id, all 85 land within the
    two-second tolerance, and none is off by more.

    Not judged: a section that states no 起, one whose heading names no run, and
    a start written without seconds.
    """
    bad: list[str] = []
    runbook = Path(root) / "docs" / "CYCLE_RUNBOOK.md"
    if not runbook.is_file():
        return bad
    try:
        text = runbook.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return bad
    sections = re.findall(r"^##\s+(\d+\.\d+)(.*?)$([\s\S]*?)(?=^##\s+\d+\.\d+|\Z)",
                          text, re.M)
    start = re.compile(r"起\s*(\d{1,2}):(\d{2}):(\d{2})")
    for number, heading, body in sections:
        run = re.search(r"Cycle\s+(\d{6})", heading)
        if not run:
            continue
        stated = start.search(body)
        if not stated:
            continue
        clock = int(stated.group(1)) * 3600 + int(stated.group(2)) * 60 + int(stated.group(3))
        named = run.group(1)
        guard = int(named[:2]) * 3600 + int(named[2:4]) * 60 + int(named[4:])
        delta = (clock - guard) % 86400
        if delta > 43200:
            delta -= 86400
        if abs(delta) > 2:
            bad.append(
                f"§{number} ({named}): states 起 {stated.group(1).zfill(2)}:{stated.group(2)}:"
                f"{stated.group(3)}, which is {abs(delta)}s from the clock the run id names"
            )
    return bad


def _gate_scope_files_exist_unbound(root) -> list[str]:
    """Every file a gate directory says it ran must still be on the tree.

    ``gates/<run>/pytest.json`` records the scope a round actually passed to
    pytest, file by file, so a reviewer can take that list and re-run the round.
    Nothing read the list itself: the arms that open pytest.json read its counts,
    its run id and the timed-path claim, so a scope naming a module that was
    later renamed or dropped leaves an artifact whose rerun command cannot run --
    the count still matches, the row still agrees, and only the list is stale.

    Measured: 1430 gate directories, 0 missing paths -- every relative path any
    recorded scope names is still on the tree.

    Not judged: a directory with no pytest.json, a scope recorded as a bare
    integer (the older rounds counted files instead of listing them), an
    absolute path (the scope file lives under /tmp and is not part of the tree),
    and a path that escapes the repository root.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    base = Path(root)
    for directory in sorted(p for p in gates.iterdir() if p.is_dir()):
        artifact = directory / "pytest.json"
        if not artifact.is_file():
            continue
        payload = load(artifact)
        if not isinstance(payload, dict):
            continue
        listed = payload.get("files")
        if not isinstance(listed, list):
            continue
        missing = []
        for entry in listed:
            if not isinstance(entry, str) or not entry.strip():
                continue
            if entry.startswith("/") or ".." in Path(entry).parts:
                continue
            if not (base / entry).is_file():
                missing.append(entry)
        if missing:
            bad.append(
                f"gates/{directory.name}/pytest.json lists {len(missing)} file(s) that are "
                f"not on the tree: " + ", ".join(sorted(missing)[:4])
                + (" ..." if len(missing) > 4 else "")
            )
    return bad


def _row_changed_files_gate_dir_unbound(root) -> list[str]:
    """A row's changed_files must not claim another round's gate directory.

    ``changed_files`` is the row's own account of what the cycle wrote, so every
    ``benchmarks/results/gates/<dir>/...`` entry in it belongs to that round's
    directory.  Copying the previous round's list and editing a few paths is the
    shape that produces an off-by-one round: the row then names evidence another
    cycle produced, and each artifact it names still exists, so nothing reds --
    only the ownership is wrong.

    Measured: 130 rows carry a changed_files list, 0 of them name another
    round's gate directory.  One row (122003) names
    ``gates/aa_calibration/summary.json``, a shared calibration directory that is
    not a round at all.

    Not judged: a row without changed_files, a gate directory that is not a run
    id and has no ledger row (the calibration and scenario fixtures), and a path
    that only mentions a gate-like directory in prose.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    pattern = re.compile(r"^benchmarks/results/gates/([^/]+)/")
    run_pattern = re.compile(r"^\d{6}(?:-r\d+)?$")
    for path in sorted(ledger.glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        listed = row.get("changed_files")
        if not isinstance(listed, list):
            continue
        run = row.get("run_id") if isinstance(row.get("run_id"), str) else path.stem
        foreign = []
        for entry in listed:
            if not isinstance(entry, str):
                continue
            match = pattern.match(entry)
            if not match or match.group(1) == run:
                continue
            other = match.group(1)
            looks_like_a_round = (
                bool(run_pattern.match(other))
                or (ledger / f"{other}.json").is_file()
            )
            if looks_like_a_round:
                foreign.append(f"gates/{other}/...")
        if foreign:
            bad.append(
                f"{path.stem}: changed_files names a gate directory of another run: "
                + ", ".join(sorted(set(foreign))[:3])
            )
    return bad


def _gate_config_bar_unbound(root) -> list[str]:
    """An archived gate's own config must describe the shape the engine runs.

    Every ``gates/<run>/comparison.json`` records the configuration it was
    measured under and, from schema version 2 on, the bar that judged it.  A file
    that records a different case list, a different thread count, prefix caching
    switched on, or a bar looser than the one the engine enforces is not a gate
    any more: a round pointing at it would be claiming evidence produced under a
    different measurement.  The case list read here is the same constant the
    dashboard groups rounds by, so the two cannot drift apart silently.

    Measured: 74 archived comparison files, every one with the same three cases,
    8 threads and prefix cache off; the 65 that record a bar all record
    ``min_perf_index`` 1.03, ``max_cv`` 0.08 and the same three floors.  Nine
    older files (054005, 063006, 104009, 105009, 111014, 112001, 120804, 122800,
    123839) predate the bar fields and record none of them -- a missing field is
    not a looser field, so those are skipped rather than judged.

    Not judged: a comparison file whose config is absent or not a mapping, a
    config that omits a field (older schema), and any threshold key a later
    schema may add.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    cases = sorted(CASES)
    floors = {"decode_b1": 0.98, "decode_b8": 0.98, "prefill_512": 0.95}
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        config = doc.get("config") if isinstance(doc, dict) else None
        if not isinstance(config, dict):
            continue
        problems: list[str] = []
        recorded_cases = config.get("cases")
        if isinstance(recorded_cases, list) and sorted(
            str(name) for name in recorded_cases
        ) != cases:
            problems.append(
                "cases " + ",".join(str(name) for name in recorded_cases)
            )
        threads = config.get("threads")
        if threads is not None and threads != 8:
            problems.append(f"threads {threads}")
        prefix_cache = config.get("prefix_cache")
        if prefix_cache is not None and prefix_cache is not False:
            problems.append(f"prefix_cache {prefix_cache}")
        recorded_floors = config.get("floors")
        if isinstance(recorded_floors, dict) and recorded_floors != floors:
            problems.append(
                "floors " + json.dumps(recorded_floors, sort_keys=True)
            )
        bar = config.get("min_perf_index")
        if bar is not None and bar != 1.03:
            problems.append(f"min_perf_index {bar}")
        max_cv = config.get("max_cv")
        if max_cv is not None and max_cv != 0.08:
            problems.append(f"max_cv {max_cv}")
        if problems:
            bad.append(
                f"gates/{path.parent.name}/comparison.json records a gate the "
                "engine does not run: " + ", ".join(problems)
            )
    return bad


def _gate_factor_is_the_product_of_its_own_ratios_unbound(root) -> list[str]:
    """A gate's factor must be the geometric mean it publishes beside it.

    ``comparison.json`` states the ``perf_index`` the round was judged on and,
    in the same file, the three per-case ratios it was computed from.  The arms
    that read a factor read the index entry's, the ledger row's and the version
    bundle's, each against its own copy of the number; none re-derives the
    artifact's own factor from the artifact's own ratios, so a comparison file
    could publish a headline the samples under it do not multiply to and every
    downstream copy would faithfully repeat it.  A case ratio that is missing or
    not a positive number states no product this archive can re-derive, so it is
    out of scope.  Measured: 74 archived comparisons, every factor equal to the
    geometric mean of its three ratios, deviation exactly zero.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        metrics = doc.get("metrics")
        index = doc.get("perf_index")
        if not isinstance(metrics, dict) or not metrics:
            continue
        if not isinstance(index, (int, float)) or isinstance(index, bool):
            continue
        ratios: list[float] = []
        for case, field in sorted(CASE_RATIO_FIELD.items()):
            block = metrics.get(case)
            value = block.get(field) if isinstance(block, dict) else None
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                ratios = []
                break
            if value <= 0:
                ratios = []
                break
            ratios.append(float(value))
        if len(ratios) != 3:
            continue
        mean = (ratios[0] * ratios[1] * ratios[2]) ** (1 / 3)
        if not math.isclose(mean, float(index), rel_tol=1e-12, abs_tol=1e-12):
            bad.append(
                f"gates/{path.parent.name}/comparison.json states perf_index "
                f"{float(index)!r} over ratios that multiply to {mean!r}"
            )
    return bad


GATE_ACCURACY_VERDICT_FIELDS = (
    "mode",
    "exact",
    "total",
    "token_agreement",
    "passed",
    "model_sha256",
    "golden_sha256",
    "invalid_token_ids",
)


def _gate_accuracy_is_the_artifact_it_carries_unbound(root) -> list[str]:
    """The accuracy a gate carries must be the one its own artifact recorded.

    ``gates/<run>/comparison.json`` embeds the accuracy result it judged with,
    and the same round archives that result beside it as ``accuracy.json``.  The
    arms that read accuracy read the ledger row's copy, the dashboard's copy and
    the version bundle's string; none compares the two copies inside the gate's
    own directory, so an embedded block could report a different mode, a
    different exact count or a different golden file from the one the accuracy
    run actually wrote, and every later copy would repeat it.

    Only the fields that state the verdict are read: a comparison may embed a
    copy of an earlier attempt at the same prompt set (231304 does, dated eight
    seconds apart, with the same twelve tokens), and when an accuracy run
    happened is a clock fact, not a claim about the verdict.

    Measured: 72 archived gates carry both copies and agree on all eight fields;
    two rounds (113627, 122003) archive no standalone artifact, which states no
    second copy this archive can read, so they are out of scope.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        carried = doc.get("accuracy") if isinstance(doc, dict) else None
        if not isinstance(carried, dict) or not carried:
            continue
        artifact = path.parent / "accuracy.json"
        if not artifact.is_file():
            continue
        try:
            recorded = load(artifact)
        except (OSError, ValueError):
            continue
        if not isinstance(recorded, dict) or not recorded:
            continue
        differing = [
            field for field in GATE_ACCURACY_VERDICT_FIELDS
            if carried.get(field) != recorded.get(field)
        ]
        if differing:
            name = f"gates/{path.parent.name}"
            bad.append(
                f"{name}/comparison.json carries an accuracy block that is not "
                f"{name}/accuracy.json's: " + ", ".join(differing)
            )
    return bad


def _gate_round_factor_is_the_product_of_its_case_ratios_unbound(root) -> list[str]:
    """Each recorded round's factor must be the product of its own three ratios.

    ``comparison.json`` records every round as three case ratios plus the
    ``perf_index`` it produced, and the published headline is read against the
    rounds by other arms.  Nothing re-derives a *round's* factor from the three
    numbers printed beside it, so a round could publish a factor its own triad
    does not multiply to; the headline built over four such rounds would inherit
    a population no sample supports.  A round missing one of its three ratios,
    or a ratio that is not a positive number, states no product this archive can
    re-derive, so it is out of scope.  Measured: 296 round records across 74
    archived gates, every factor equal to the geometric mean of its own three
    ratios, deviation exactly zero.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        rounds = doc.get("rounds") if isinstance(doc, dict) else None
        if not isinstance(rounds, list):
            continue
        name = f"gates/{path.parent.name}/comparison.json"
        for position, record in enumerate(rounds):
            if not isinstance(record, dict):
                continue
            index = record.get("perf_index")
            if not isinstance(index, (int, float)) or isinstance(index, bool):
                continue
            ratios: list[float] = []
            for case in sorted(CASES):
                value = record.get(case)
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    ratios = []
                    break
                if value <= 0:
                    ratios = []
                    break
                ratios.append(float(value))
            if len(ratios) != 3:
                continue
            mean = (ratios[0] * ratios[1] * ratios[2]) ** (1 / 3)
            if not math.isclose(mean, float(index), rel_tol=1e-12, abs_tol=1e-12):
                number = record.get("round", position + 1)
                bad.append(
                    f"{name} round {number} states perf_index {float(index)!r} "
                    f"over ratios that multiply to {mean!r}"
                )
    return bad


def _gate_baseline_is_a_commit_its_candidate_builds_on_unbound(root) -> list[str]:
    """A gate must divide a candidate by a baseline that candidate contains.

    ``comparison.json`` names the ``baseline.sha`` the round measured "before"
    and the ``candidate.sha`` it measured "after"; every ratio in the file is
    the quotient of those two trees.  The version bundles that copy these
    commits are checked for reachability, but the gate artifacts themselves are
    only read as text, so a round could measure a candidate against a baseline
    from a branch the candidate never contained -- the "before" side of every
    ratio would be a tree this round did not replace -- and all four round
    records would still add up.  A sha git cannot resolve makes no claim this
    archive can check, so it is out of scope.  Measured: 74 archived gates,
    every baseline sha an ancestor of its candidate sha.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        baseline = doc.get("baseline")
        candidate = doc.get("candidate")
        base = baseline.get("sha") if isinstance(baseline, dict) else None
        cand = candidate.get("sha") if isinstance(candidate, dict) else None
        if not isinstance(base, str) or not base:
            continue
        if not isinstance(cand, str) or not cand:
            continue
        resolved: dict[str, str] = {}
        for label, sha in (("baseline", base), ("candidate", cand)):
            code, out = git(Path(root), "rev-parse", "--verify", "--quiet",
                            f"{sha}^{{commit}}")
            if code != 0 or not out:
                break
            resolved[label] = out.strip()
        if len(resolved) != 2:
            continue
        code, _ = git(Path(root), "merge-base", "--is-ancestor",
                      resolved["baseline"], resolved["candidate"])
        if code != 1:
            continue
        bad.append(
            f"gates/{path.parent.name}/comparison.json divides a candidate by a "
            f"baseline it does not build on: {base!r} is not an ancestor of {cand!r}"
        )
    return bad


def _gate_round_records_unbound(root) -> list[str]:
    """A gate's recorded rounds must be the rounds it configured.

    ``comparison.json`` carries both the configuration (``config.rounds``) and
    the rounds themselves.  The verdict is taken over those recorded rounds --
    the median of their ``perf_index``, the per-round triad of case ratios -- so
    a file that records fewer rounds than it configured, numbers them out of
    order, or drops one of the three cases from a round is a file whose verdict
    was computed over a population nobody described.  The three case names are
    the same ``CASES`` keys the dashboard groups by.

    Measured: 74 archived comparison files, 296 round records, every one
    carrying exactly the three cases plus ``order``, ``perf_index``,
    ``round`` and ``start_order``; the recorded count equals ``config.rounds``
    in all 74, and the indices run 1..N in order in all 74.

    Not judged: a comparison file without a rounds list (older schema), a
    non-mapping round record, and a config that does not state a round count.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    cases = tuple(sorted(CASES))
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        rounds = doc.get("rounds")
        if not isinstance(rounds, list) or not rounds:
            continue
        name = f"gates/{path.parent.name}/comparison.json"
        config = doc.get("config")
        configured = config.get("rounds") if isinstance(config, dict) else None
        if isinstance(configured, int) and configured != len(rounds):
            bad.append(
                f"{name} records {len(rounds)} round(s) but configured "
                f"{configured}"
            )
            continue
        malformed = [
            index for index, record in enumerate(rounds, 1)
            if not isinstance(record, dict)
        ]
        if malformed:
            bad.append(
                f"{name} round " + ",".join(str(i) for i in malformed)
                + " is not a mapping"
            )
            continue
        indices = [record.get("round") for record in rounds]
        if indices != list(range(1, len(rounds) + 1)):
            bad.append(
                f"{name} numbers its rounds " + ",".join(str(i) for i in indices)
            )
            continue
        for index, record in enumerate(rounds, 1):
            missing = [case for case in cases if case not in record]
            if missing:
                bad.append(
                    f"{name} round {index} does not name " + ",".join(missing)
                )
    return bad


def _gate_round_index_arithmetic_unbound(root) -> list[str]:
    """A round's ``perf_index`` must be the cube root of its own three ratios.

    The four-round verdict is the median of the per-round indices, so each of
    those numbers is load bearing: a round that states an index no combination of
    its own three case ratios produces would move the median without moving a
    measurement.  Unlike the row-level check, which has to allow for the
    published index being a median while the recorded bytes-per-second are a
    median of values, this one is exact -- both sides are written by the same
    expression from the same three floats.

    Measured: 296 round records across 74 archived gates, every one agreeing
    with the cube root of its own ``decode_b8``, ``decode_b1`` and
    ``prefill_512`` ratios to within 1e-9 relative; the largest gap is 0.0, since
    the two sides are the same computation.

    Not judged: a round without a numeric index, a round whose case values are
    absent or not numeric, and a non-positive product (a cube root of a negative
    is not a ratio the engine can produce).
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    cases = ("decode_b8", "decode_b1", "prefill_512")
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        rounds = doc.get("rounds") if isinstance(doc, dict) else None
        if not isinstance(rounds, list):
            continue
        name = f"gates/{path.parent.name}/comparison.json"
        for index, record in enumerate(rounds, 1):
            if not isinstance(record, dict):
                continue
            stated = record.get("perf_index")
            if isinstance(stated, bool) or not isinstance(stated, (int, float)):
                continue
            values = []
            for case in cases:
                value = record.get(case)
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    values = []
                    break
                values.append(float(value))
            if not values:
                continue
            product = values[0] * values[1] * values[2]
            if not product > 0 or not math.isfinite(product):
                continue
            derived = product ** (1.0 / 3.0)
            if abs(derived - stated) > 1e-9 * max(abs(stated), 1.0):
                bad.append(
                    f"{name} round {index}: states perf_index {stated:.6f}, "
                    f"but its own three ratios give {derived:.6f}"
                )
    return bad


def _gate_verdict_reason_unbound(root) -> list[str]:
    """A gate's verdict must agree with the failure reasons recorded beside it.

    ``comparison.json`` carries two statements about the same run: a boolean
    ``passed`` and a ``failure_reasons`` list.  Read alone, either one is
    plausible -- the historic defect that produced a NaN ``perf_index`` shipped a
    file that said ``passed: true`` with an empty reason list, and a file that
    says ``passed: false`` while listing nothing hands the next reader a red gate
    with no cause.  The arms that read this file bind the numbers to each other
    and the config to the engine; none of them compares the verdict to its own
    explanation.

    Measured: 74 archived gates state a boolean verdict -- 4 passed, 70 did not --
    and the two fields never contradict: no passing gate lists a reason, and no
    failing gate leaves the list empty.

    Not judged: a file without a boolean ``passed``, and a file whose
    ``failure_reasons`` is present but not a list (an absent list counts as
    empty, so a failing gate that omits the key is still reported).
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        passed = doc.get("passed")
        if not isinstance(passed, bool):
            continue
        reasons = doc.get("failure_reasons")
        if reasons is None:
            reasons = []
        if not isinstance(reasons, list):
            continue
        name = f"gates/{path.parent.name}/comparison.json"
        if passed and reasons:
            bad.append(
                f"{name} states passed, but also records {len(reasons)} failure "
                f"reason(s), starting with {reasons[0]!r}"
            )
        elif not passed and not reasons:
            bad.append(
                f"{name} records a failed verdict without naming a single "
                f"failure reason"
            )
    return bad


def _pytest_command_scope_unbound(root) -> list[str]:
    """A pytest artifact must be commanded against the scope file it names.

    The artifact carries two statements about the same run: ``scope_file``, the
    list of modules the round decided to run, and ``command``, the line that was
    actually executed.  Every other arm reads the counts these two produced; none
    of them notices when the command reads a different file, which is the shape
    of a run that measured something other than the scope it published -- and of
    a scope file silently reused from an earlier round.

    The file name is part of the statement: the convention is
    ``/tmp/scope<run>.txt``, so a command reading ``/tmp/scope103158.txt``
    inside the ``105130`` artifact is not a run of ``105130``'s scope, whatever
    its counts say.

    Measured: 22 archived pytest artifacts record a command and a scope file, and
    all 22 read exactly the file they name, whose stem carries their own run id.

    Not judged: artifacts with no ``scope_file`` (older shapes), and the two
    rounds that record ``not run: ...`` instead of a command -- nothing ran there,
    and both inherit another round's scope path on purpose.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        scope = doc.get("scope_file")
        command = doc.get("command")
        if not isinstance(scope, str) or not isinstance(command, str):
            continue
        if "pytest" not in command:
            continue
        name = f"gates/{path.parent.name}/pytest.json"
        if scope not in command:
            bad.append(
                f"{name} names {scope} as its scope, but its command reads "
                f"something else: {command!r}"
            )
            continue
        run_id = doc.get("run_id") or path.parent.name
        if Path(scope).stem != f"scope{run_id}":
            bad.append(
                f"{name} is commanded against {scope}, whose name does not "
                f"carry run id {run_id}"
            )
    return bad


def _gate_config_rounds_unbound(root) -> list[str]:
    """A gate must declare the four rounds its bar is sized for.

    ``config.rounds`` is the one field of the gate contract nothing compares to
    the contract itself.  ``_gate_round_records_unbound`` checks that the file
    records as many rounds as it configured, which is a consistency check between
    two fields of the same file: a gate that configures two rounds and records
    two passes it.  But the 1.03 bar is not sized for two rounds -- the power
    table in ``docs/RELEASE_STANDARD.md`` only closes with the four-round cell
    (MDE 1.0423), so a two-round archive claiming the bar claims a resolution its
    own design never had.

    Measured: 74 archived gates carry a config, and every one declares four
    rounds.

    Not judged: a comparison file with no config (older schema) and a ``rounds``
    that is absent or not an integer -- a missing declaration is not a shorter
    gate.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        config = doc.get("config") if isinstance(doc, dict) else None
        if not isinstance(config, dict):
            continue
        rounds = config.get("rounds")
        if isinstance(rounds, bool) or not isinstance(rounds, int):
            continue
        if rounds != 4:
            bad.append(
                f"gates/{path.parent.name}/comparison.json configures {rounds} "
                f"round(s); the 1.03 bar is sized for 4"
            )
    return bad


def _gate_warmup_fields_unbound(root) -> list[str]:
    """A gate must declare its warm-up contract as a unit.

    ``config`` carries three fields about the warm-up between samples:
    ``burn_in`` (how many samples are dropped), ``cooldown`` (the pause between
    rounds) and ``min_samples`` (how many samples the ratio is taken over).  A
    config that declares one or two of them and drops the rest reads as if it
    stated the warm-up while leaving the reader unable to reproduce it: a burn-in
    without ``min_samples`` does not say what the median was taken over, and a
    cooldown without ``burn_in`` does not say what was cooled.

    Measured: 74 archived configs -- 65 declare all three, 9 declare none (the
    same nine that predate ``min_perf_index``, i.e. the older schema), and none
    declares a proper subset.

    Not judged: a comparison file with no config at all; an explicit ``null``
    counts as absent, so the older schema is a clean absence rather than a
    finding.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    fields = ("burn_in", "cooldown", "min_samples")
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        config = doc.get("config") if isinstance(doc, dict) else None
        if not isinstance(config, dict):
            continue
        declared = [name for name in fields if config.get(name) is not None]
        missing = [name for name in fields if config.get(name) is None]
        if declared and missing:
            bad.append(
                f"gates/{path.parent.name}/comparison.json declares "
                f"{', '.join(declared)} but not {', '.join(missing)}"
            )
    return bad


def _trend_page_figures_resolve_unbound(root) -> list[str]:
    """Every figure the trend page draws must exist beside it.

    ``benchmarks/results/PERF_TREND.md`` embeds its charts as relative image links
    (``figs/perf_trend.svg``).  The arms that read this page read the table, the
    rows and the version numbers; none resolves the links, so a regenerated page
    could point at a figure that was never written -- and a reader scrolling the
    page gets a broken image where the trend should be.  Measured: 2 distinct
    links, both present beside the page.
    """
    bad: list[str] = []
    page = Path(root) / "benchmarks" / "results" / "PERF_TREND.md"
    if not page.is_file():
        return bad
    try:
        text = page.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return bad
    seen: list[str] = []
    for match in re.finditer(r"!?\[[^\]]*\]\(([^)\s]+)\)", text):
        target = match.group(1).strip()
        if not target or target in seen:
            continue
        seen.append(target)
        if "://" in target or target.startswith("#"):
            continue
        resolved = (page.parent / target).resolve()
        try:
            resolved.relative_to(page.parent.resolve())
        except ValueError:
            bad.append(
                f"benchmarks/results/PERF_TREND.md links {target!r}, which is outside "
                f"the results directory"
            )
            continue
        if not resolved.exists():
            bad.append(
                f"benchmarks/results/PERF_TREND.md links {target!r}, which is not on disk"
            )
    return bad


def _version_trend_cumulative_is_the_product_of_its_accepted_points_unbound(root) -> list[str]:
    """Each point a bundle plots must carry the product of the rounds before it.

    ``versions/vNNN/trend.json`` states a ``cumulative`` beside every point: the
    chain multiplied up to that round.  The arms that read this list read its
    numbering, its last point and the rounds behind it; none multiplies the chain,
    so a snapshot could print a product that no sequence of its own points reaches.
    Measured: 903 points across 11 bundles, each cumulative equal to the running
    product of the accepted indices before it.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    for path in sorted(versions.glob("v*/trend.json")):
        try:
            trend = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(trend, dict):
            continue
        points = trend.get("points")
        if not isinstance(points, list):
            continue
        bundle = path.parent.name
        product = 1.0
        for point in points:
            if not isinstance(point, dict):
                continue
            index = point.get("perf_index")
            if not isinstance(index, (int, float)):
                continue
            if point.get("decision") == "accepted":
                product *= float(index)
            stated = point.get("cumulative")
            if not isinstance(stated, (int, float)):
                continue
            if not math.isclose(float(stated), product, rel_tol=1e-9, abs_tol=1e-12):
                bad.append(
                    f"versions/{bundle}/trend.json point {point.get('n')} states "
                    f"cumulative={stated!r} but the accepted points up to it multiply to "
                    f"{product!r}"
                )
    return bad


def _version_bundle_states_the_bar_its_trend_page_plots_unbound(root) -> list[str]:
    """A bundle must name the bar its own page draws, and name the same one as the chain.

    ``versions/vNNN/manifest.json`` records the ``gate`` bar the snapshot was cut
    under and ``trend.json`` draws its chart against a bar of its own.  The arms
    that read this directory read the index, the chain and the snapshot; none
    compares the two bars, so a page could plot its points against a threshold
    that the release it belongs to never held, and the chain could quietly drift
    from one bar to another between bundles.  Measured: 11 bundles, both bars
    1.03 in every one.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    bar: float | None = None
    bar_bundle = ""
    for bundle_dir in sorted(versions.glob("v*")):
        if not bundle_dir.is_dir():
            continue
        try:
            manifest = load(bundle_dir / "manifest.json")
            trend = load(bundle_dir / "trend.json")
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict) or not manifest:
            continue
        if not isinstance(trend, dict) or not trend:
            continue
        bundle = bundle_dir.name
        stated = manifest.get("gate")
        plotted = trend.get("gate")
        if not isinstance(stated, (int, float)) or isinstance(stated, bool):
            bad.append(
                f"versions/{bundle}/manifest.json states no numeric gate bar "
                f"({stated!r})"
            )
            continue
        if not isinstance(plotted, (int, float)) or isinstance(plotted, bool):
            bad.append(
                f"versions/{bundle}/trend.json plots against no numeric gate bar "
                f"({plotted!r})"
            )
            continue
        if not math.isclose(float(stated), float(plotted), rel_tol=1e-12, abs_tol=1e-12):
            bad.append(
                f"versions/{bundle}/manifest.json states the bar at {stated!r} but "
                f"its trend.json plots {plotted!r}"
            )
            continue
        if float(stated) <= 1.0:
            bad.append(
                f"versions/{bundle}/manifest.json states the bar at {stated!r}, "
                f"which is not above parity"
            )
            continue
        if bar is None:
            bar, bar_bundle = float(stated), bundle
        elif not math.isclose(float(stated), bar, rel_tol=1e-12, abs_tol=1e-12):
            bad.append(
                f"versions/{bundle}/manifest.json states the bar at {stated!r} but "
                f"{bar_bundle} stated {bar!r}"
            )
    return bad


def _version_bundle_states_the_accuracy_its_round_recorded_unbound(root) -> list[str]:
    """A snapshot's accuracy line must be the sweep its own ledger row recorded.

    ``versions/vNNN/manifest.json`` prints the accuracy as one string beside the
    row it was cut from.  The arms that read this directory read the factor, the
    chain and the row's echo of the run; none checks the sweep the snapshot
    advertises against the exact and total the row counted, so a bundle could
    sell a clean 12/12 while its round recorded a miss.  Measured: 11 bundles,
    every one prints 12/12 and every one's row counted 12 of 12 as passed.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    for path in sorted(versions.glob("v*/manifest.json")):
        try:
            manifest = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict) or not manifest:
            continue
        bundle = path.parent.name
        cited = manifest.get("ledger_entry")
        if not isinstance(cited, str) or not cited:
            continue
        row_path = Path(root) / cited
        if not row_path.is_file():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict) or not row:
            continue
        stated = manifest.get("accuracy")
        if not isinstance(stated, str) or not stated:
            bad.append(
                f"versions/{bundle}/manifest.json states no accuracy line "
                f"({stated!r})"
            )
            continue
        recorded = row.get("accuracy")
        if not isinstance(recorded, dict):
            continue
        exact, total = recorded.get("exact"), recorded.get("total")
        if isinstance(exact, bool) or isinstance(total, bool):
            continue
        if not isinstance(exact, int) or not isinstance(total, int):
            continue
        expected = f"{exact}/{total}"
        if stated != expected:
            bad.append(
                f"versions/{bundle}/manifest.json advertises accuracy {stated!r} but "
                f"its row counted {expected}"
            )
            continue
        if recorded.get("passed") is False:
            bad.append(
                f"versions/{bundle}/manifest.json advertises accuracy {stated!r} but "
                f"its row marks the sweep failed"
            )
    return bad


def _version_trend_points_are_rounds_the_ledger_agrees_with_unbound(root) -> list[str]:
    """Every point a bundle plots must be the round it says it took.

    ``versions/vNNN/trend.json`` stores the chain as ``points``; each names the
    ``run_id`` it came from and the index and decision it recorded.  The arms
    that read this list read its numbering and its last point; none follows a
    point back to the round, so the page could plot an index or a verdict that
    its own ledger row never held.  Measured: 903 points name a plain run id, and
    every one of them agrees with its row on the decision and the index.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not versions.is_dir() or not ledger.is_dir():
        return bad
    for path in sorted(versions.glob("v*/trend.json")):
        try:
            trend = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(trend, dict):
            continue
        points = trend.get("points")
        if not isinstance(points, list):
            continue
        bundle = path.parent.name
        for point in points:
            if not isinstance(point, dict):
                continue
            run_id = point.get("run_id")
            if not isinstance(run_id, str) or not run_id.isdigit() or len(run_id) != 6:
                continue
            row_path = ledger / f"{run_id}.json"
            if not row_path.is_file():
                bad.append(
                    f"versions/{bundle}/trend.json plots a point from cycle {run_id}, "
                    f"which has no ledger row"
                )
                continue
            try:
                row = load(row_path)
            except (OSError, ValueError):
                continue
            if not isinstance(row, dict):
                continue
            if row.get("decision") != point.get("decision"):
                bad.append(
                    f"versions/{bundle}/trend.json plots cycle {run_id} as "
                    f"{point.get('decision')!r} but its row decided {row.get('decision')!r}"
                )
            if row.get("perf_index") != point.get("perf_index"):
                bad.append(
                    f"versions/{bundle}/trend.json plots cycle {run_id} at index "
                    f"{point.get('perf_index')!r} but its row recorded "
                    f"{row.get('perf_index')!r}"
                )
    return bad


def _version_bundle_page_names_the_release_it_draws_unbound(root) -> list[str]:
    """A bundle's own page must name the release it was drawn for.

    ``versions/vNNN/dashboard.html`` is the page a reader opens standalone, with
    the results directory out of reach.  The arms that read a bundle read its
    manifest, its ledger echo, its metrics table and its trend page; none reads
    this page, so a copy could be taken from another release and the reader would
    study a chain labelled with the wrong version.  Measured: 11 bundles, every
    page naming its own version, its run and the commit it measured.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    for path in sorted(versions.glob("v*/dashboard.html")):
        try:
            manifest = load(path.parent / "manifest.json")
            text = path.read_text(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict) or not manifest:
            continue
        bundle = path.parent.name
        if bundle not in text:
            bad.append(
                f"versions/{bundle}/dashboard.html never names {bundle}, the bundle it sits in"
            )
        run_id = manifest.get("run_id")
        if isinstance(run_id, str) and run_id and run_id not in text:
            bad.append(
                f"versions/{bundle}/dashboard.html never names the run {run_id} its manifest records"
            )
        sha = manifest.get("candidate_sha")
        if isinstance(sha, str) and sha and sha not in text:
            bad.append(
                f"versions/{bundle}/dashboard.html never names the commit {sha} its manifest measured"
            )
    return bad


def _dashboard_summary_reads_the_bundle_it_names_unbound(root) -> list[str]:
    """The board's headline must be the readings of the bundle it calls latest.

    ``dashboard.json`` prints the latest index and the latest B1, B8 and prefill
    TTFT, and ``versions/index.json`` names the bundle those readings come from.
    The arms that read the board compare it with the page above it and with the
    round's comparison artifact; none compares the headline with the snapshot the
    board itself names as latest, so a board could carry one release's index over
    another release's throughputs.  Measured: the board names v011, and all four of
    its headline numbers are that bundle's own index and case candidates, equal to
    the last bit.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    board = Path(root) / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    if not versions.is_dir() or not board.is_file():
        return bad
    try:
        summary = (load(board) or {}).get("summary") or {}
    except (OSError, ValueError):
        return bad
    if not isinstance(summary, dict) or not summary:
        return bad
    try:
        index = load(versions / "index.json")
    except (OSError, ValueError):
        return bad
    if not isinstance(index, dict) or not index:
        return bad
    label = index.get("latest")
    if not isinstance(label, str) or not label:
        return bad
    try:
        manifest = load(versions / label / "manifest.json")
    except (OSError, ValueError):
        return bad
    if not isinstance(manifest, dict) or not manifest:
        return bad
    cases = manifest.get("cases")
    if not isinstance(cases, dict) or not cases:
        return bad

    def number(value):
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    pairs = (("b1", "decode_b1"), ("b8", "decode_b8"), ("prefill_ms", "prefill_512"))
    for field, case in pairs:
        printed = number(summary.get(field))
        held = cases.get(case)
        if printed is None or not isinstance(held, dict):
            continue
        real = number(held.get("candidate"))
        if real is None:
            continue
        if not math.isclose(float(printed), float(real), rel_tol=1e-12, abs_tol=1e-12):
            bad.append(
                f"dashboard.json prints {field}={printed!r} but versions/{label}, the "
                f"bundle it names latest, measured {real!r} for {case}"
            )
    printed_index = number(summary.get("latest_perf_index"))
    held_index = number(manifest.get("perf_index"))
    if printed_index is not None and held_index is not None:
        if not math.isclose(float(printed_index), float(held_index),
                            rel_tol=1e-12, abs_tol=1e-12):
            bad.append(
                f"dashboard.json prints latest_perf_index={printed_index!r} but "
                f"versions/{label} records {held_index!r}"
            )
    return bad


def _version_bundle_reason_is_the_reason_its_row_filed_unbound(root) -> list[str]:
    """A snapshot's reason line must be the reason its own ledger row filed.

    ``versions/vNNN/manifest.json`` prints a ``reason`` beside the row it was cut
    from, and the row keeps the prose its cycle actually wrote.  The arms that
    read a bundle read its factor, its bar, its accuracy, its table and its
    contract; none reads this prose, so a snapshot could argue for a release on a
    sentence its round never filed -- the reader quoting the bundle and the
    reader quoting the row would explain the same cycle two ways.  The snapshot
    may shorten the sentence, so a prefix counts; it may not invent one or drop
    one.  Measured: 11 bundles, 10 quoting the row's reason word for word and
    v010 quoting its first 600 characters of 634.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    for path in sorted(versions.glob("v*/manifest.json")):
        try:
            manifest = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict) or not manifest:
            continue
        bundle = path.parent.name
        cited = manifest.get("ledger_entry")
        if not isinstance(cited, str) or not cited:
            continue
        row_path = Path(root) / cited
        if not row_path.is_file():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict) or not row:
            continue
        stated = manifest.get("reason")
        recorded = row.get("reason")
        if not isinstance(stated, str) or not isinstance(recorded, str):
            continue
        if stated == recorded:
            continue
        if not recorded:
            bad.append(
                f"versions/{bundle}/manifest.json states the reason {stated!r} but "
                f"its row filed none"
            )
            continue
        if not stated:
            bad.append(
                f"versions/{bundle}/manifest.json states no reason but its row filed "
                f"{len(recorded)} characters"
            )
            continue
        if not recorded.startswith(stated):
            bad.append(
                f"versions/{bundle}/manifest.json states a reason its row never filed: "
                f"{stated!r} is not how {cited} begins"
            )
    return bad


def _version_bundle_proposal_is_the_one_its_round_filed_unbound(root) -> list[str]:
    """A snapshot must name the proposal its own round filed.

    ``versions/vNNN/manifest.json`` names the ``proposal_id`` a release was built
    from, and the ledger row the bundle cites records the proposal its cycle
    actually filed.  The arms that read a bundle read its factor, its bar, its
    accuracy, its table, its contract and its reason; none reads this id, so a
    snapshot could credit a release to a proposal no round ever filed -- the
    bundle and the row would attribute the same change to two different arms, and
    the approval trail behind the release would stop at a name that never existed.
    A row that filed no proposal makes no claim to check against, so it is out of
    scope; a row that filed one must be echoed exactly, not shortened or reworded.
    Measured: 11 bundles, every one naming the same proposal id its row filed.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    for path in sorted(versions.glob("v*/manifest.json")):
        try:
            manifest = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict) or not manifest:
            continue
        bundle = path.parent.name
        cited = manifest.get("ledger_entry")
        if not isinstance(cited, str) or not cited:
            continue
        row_path = Path(root) / cited
        if not row_path.is_file():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict) or not row:
            continue
        recorded = row.get("proposal_id")
        if not isinstance(recorded, str) or not recorded:
            continue
        stated = manifest.get("proposal_id")
        if not isinstance(stated, str) or not stated:
            bad.append(
                f"versions/{bundle}/manifest.json names no proposal but its row filed "
                f"{recorded!r}"
            )
            continue
        if stated != recorded:
            bad.append(
                f"versions/{bundle}/manifest.json names the proposal {stated!r} but "
                f"{cited} filed {recorded!r}"
            )
    return bad


#: Which reading of a gate's comparison block a bundle's case number is drawn from.
#: The decode cases publish throughput, so their number is the candidate's
#: ``primary_tok_s``; ``prefill_512`` publishes the prefill TTFT in milliseconds.
CASE_READING_FIELD = {
    "decode_b1": "primary_tok_s",
    "decode_b8": "primary_tok_s",
    "prefill_512": "ttft_p50_ms",
}


#: Which ratio of a gate's comparison block a bundle's case quotient is drawn from.
#: The decode cases publish ``candidate/baseline`` throughput; ``prefill_512``
#: publishes ``baseline/candidate`` TTFT, which reads higher when prefill is faster.
CASE_RATIO_FIELD = {
    "decode_b1": "ratio_tok_s",
    "decode_b8": "ratio_tok_s",
    "prefill_512": "ratio_ttft_base_over_candidate",
}


def _version_bundle_ratios_are_the_gates_own_unbound(root) -> list[str]:
    """A bundle's per-case ratio must be the quotient its own gate recorded.

    ``versions/vNNN/manifest.json`` states a ``ratio`` per case, and the release's
    ``perf_index`` is the geometric mean of exactly those three numbers; the run's
    ``gates/<run>/comparison.json`` holds the quotients it derived from the raw
    samples.  The arms that read a bundle read its readings, its factor, its bar
    and the table it prints; none compares a case ratio with the artifact's, so a
    snapshot could carry a quotient no gate computed -- and because the factor is
    recomputed from the bundle's own ratios, the whole chain would still agree
    with itself.  A round whose comparison artifact is not archived states no
    quotient this archive can check, so it is out of scope.  Measured: 4 bundles,
    12 ratios, every one the artifact's own number to the last bit.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not versions.is_dir() or not gates.is_dir():
        return bad
    for path in sorted(versions.glob("v*/manifest.json")):
        try:
            manifest = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict) or not manifest:
            continue
        bundle = path.parent.name
        cases = manifest.get("cases")
        run = manifest.get("run_id")
        if not isinstance(cases, dict) or not cases:
            continue
        if not isinstance(run, str) or not run:
            continue
        comparison = gates / run / "comparison.json"
        if not comparison.is_file():
            continue
        try:
            record = load(comparison)
        except (OSError, ValueError):
            continue
        measured = record.get("metrics") if isinstance(record, dict) else None
        if not isinstance(measured, dict) or not measured:
            continue
        for case, held in cases.items():
            field = CASE_RATIO_FIELD.get(case)
            if field is None or not isinstance(held, dict):
                continue
            block = measured.get(case)
            if not isinstance(block, dict):
                continue
            value = block.get(field)
            stated = held.get("ratio")
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                continue
            if not isinstance(stated, (int, float)) or isinstance(stated, bool):
                continue
            if not math.isclose(float(stated), float(value),
                                rel_tol=1e-12, abs_tol=1e-12):
                bad.append(
                    f"versions/{bundle}/manifest.json states {case} ratio {stated!r} "
                    f"but its gate recorded {value!r} for {field}"
                )
    return bad


def _version_bundle_factor_is_the_gates_own_unbound(root) -> list[str]:
    """A bundle's factor must be the one its own gate computed.

    ``versions/vNNN/manifest.json`` states the ``perf_index`` the release was
    accepted on, and the round's ``gates/<run>/comparison.json`` holds the factor
    its four rounds of samples produced.  The arms that read a bundle read its
    readings, its ratios, its bar and the table it prints; the factor itself is
    only ever recomputed from the bundle's own ratios, so a snapshot could state
    a factor no gate ever computed and every internal check would still agree
    with it.  A round whose comparison artifact is not archived states no factor
    this archive can check, so it is out of scope.  Measured: 4 bundles, every
    factor the artifact's own number to the last bit.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not versions.is_dir() or not gates.is_dir():
        return bad
    for path in sorted(versions.glob("v*/manifest.json")):
        try:
            manifest = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict) or not manifest:
            continue
        bundle = path.parent.name
        run = manifest.get("run_id")
        if not isinstance(run, str) or not run:
            continue
        comparison = gates / run / "comparison.json"
        if not comparison.is_file():
            continue
        try:
            record = load(comparison)
        except (OSError, ValueError):
            continue
        measured = record.get("perf_index") if isinstance(record, dict) else None
        if not isinstance(measured, (int, float)) or isinstance(measured, bool):
            continue
        stated = manifest.get("perf_index")
        if not isinstance(stated, (int, float)) or isinstance(stated, bool):
            continue
        if not math.isclose(float(stated), float(measured),
                            rel_tol=1e-12, abs_tol=1e-12):
            bad.append(
                f"versions/{bundle}/manifest.json states perf_index {stated!r} "
                f"but its gate computed {measured!r}"
            )
    return bad


def _version_bundle_case_readings_are_the_gates_own_unbound(root) -> list[str]:
    """A bundle's per-case numbers must be the ones its own gate recorded.

    ``versions/vNNN/manifest.json`` states, for each case, the baseline and
    candidate reading the ratio was taken from, and the run's
    ``gates/<run>/comparison.json`` holds those same readings at full precision.
    The arms that read a bundle read its factor, its bar, its accuracy, the table
    it prints and the cases it names; none compares a case number with the
    artifact the number claims to come from, so a snapshot could carry a
    throughput from another round -- or swap the two sides -- and every quotient
    derived from it would still agree with itself.  A round whose comparison
    artifact is not archived states no reading this archive can check, so it is
    out of scope.  Measured: 4 bundles, 24 readings, every one the artifact's own
    number to the last bit.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not versions.is_dir() or not gates.is_dir():
        return bad
    for path in sorted(versions.glob("v*/manifest.json")):
        try:
            manifest = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict) or not manifest:
            continue
        bundle = path.parent.name
        cases = manifest.get("cases")
        run = manifest.get("run_id")
        if not isinstance(cases, dict) or not cases:
            continue
        if not isinstance(run, str) or not run:
            continue
        comparison = gates / run / "comparison.json"
        if not comparison.is_file():
            continue
        try:
            record = load(comparison)
        except (OSError, ValueError):
            continue
        measured = record.get("metrics") if isinstance(record, dict) else None
        if not isinstance(measured, dict) or not measured:
            continue
        for case, held in cases.items():
            field = CASE_READING_FIELD.get(case)
            if field is None or not isinstance(held, dict):
                continue
            block = measured.get(case)
            if not isinstance(block, dict):
                continue
            for side in ("baseline", "candidate"):
                real = block.get(side)
                stated = held.get(side)
                if not isinstance(real, dict):
                    continue
                value = real.get(field)
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    continue
                if not isinstance(stated, (int, float)) or isinstance(stated, bool):
                    continue
                if not math.isclose(float(stated), float(value),
                                    rel_tol=1e-12, abs_tol=1e-12):
                    bad.append(
                        f"versions/{bundle}/manifest.json states {case} {side} "
                        f"{stated!r} but its gate recorded {value!r} for {field}"
                    )
    return bad


def _version_bundle_cases_are_the_cases_its_round_measured_unbound(root) -> list[str]:
    """A bundle must report only the cases its own round's gate measured.

    ``versions/vNNN/manifest.json`` states a baseline, a candidate and a ratio
    for each case it lists, and the run's ``gates/<run>/comparison.json`` records
    which cases the harness actually ran: ``config.cases`` and one ``metrics``
    block per case.  The arms that read a bundle read its numbers, its table and
    its bar, never the set of cases those numbers are about, so a snapshot could
    carry a fourth case from another round -- or quietly drop one it measured --
    and the release's factor would be defended by a measurement the round never
    took.  The order the harness lists cases in is not a claim, so only the sets
    are compared; a round whose comparison artifact is not archived is out of
    scope.  Measured: 4 bundles carry a comparison, and each one lists exactly the
    three cases its gate measured.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not versions.is_dir() or not gates.is_dir():
        return bad
    for path in sorted(versions.glob("v*/manifest.json")):
        try:
            manifest = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict) or not manifest:
            continue
        bundle = path.parent.name
        cases = manifest.get("cases")
        run = manifest.get("run_id")
        if not isinstance(cases, dict) or not cases:
            continue
        if not isinstance(run, str) or not run:
            continue
        comparison = gates / run / "comparison.json"
        if not comparison.is_file():
            continue
        try:
            record = load(comparison)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict) or not record:
            continue
        measured = record.get("metrics")
        if not isinstance(measured, dict) or not measured:
            continue
        claimed = set(cases)
        real = set(measured)
        extra = sorted(claimed - real)
        missing = sorted(real - claimed)
        if extra:
            bad.append(
                f"versions/{bundle}/manifest.json reports {', '.join(extra)}, which its "
                f"round's gate never measured"
            )
        if missing:
            bad.append(
                f"versions/{bundle}/manifest.json drops {', '.join(missing)}, which its "
                f"round's gate did measure"
            )
    return bad


def _version_baseline_is_a_commit_its_candidate_builds_on_unbound(root) -> list[str]:
    """A release's baseline must be a commit its own candidate builds on.

    ``versions/vNNN/manifest.json`` names the ``baseline_sha`` the round measured
    "before" and the ``candidate_sha`` it measured "after", and the whole ratio --
    case by case, factor, chain -- is the quotient of those two trees.  The arms
    that read these commits read them as text: the index must quote the manifest,
    and the manifest's short sha must be a prefix of the row's full sha.  None asks
    git whether one is reachable from the other, so a release could divide a
    candidate by a baseline from a branch it never contained, and the "before"
    side of every case would be a tree the release did not replace.  A sha git
    cannot resolve makes no claim this archive can check, so it is out of scope.
    Measured: 11 bundles, every baseline_sha an ancestor of its candidate_sha.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    for path in sorted(versions.glob("v*/manifest.json")):
        try:
            manifest = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict) or not manifest:
            continue
        bundle = path.parent.name
        base = manifest.get("baseline_sha")
        cand = manifest.get("candidate_sha")
        if not isinstance(base, str) or not base:
            continue
        if not isinstance(cand, str) or not cand:
            continue
        resolved: dict[str, str] = {}
        for label, sha in (("baseline", base), ("candidate", cand)):
            code, out = git(Path(root), "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}")
            if code != 0 or not out:
                break
            resolved[label] = out.strip()
        if len(resolved) != 2:
            continue
        code, _ = git(Path(root), "merge-base", "--is-ancestor",
                      resolved["baseline"], resolved["candidate"])
        if code == 0:
            continue
        if code != 1:
            continue
        bad.append(
            f"versions/{bundle}/manifest.json divides a candidate by a baseline it "
            f"does not build on: {base!r} is not an ancestor of {cand!r}"
        )
    return bad


def _version_bundle_contract_is_the_one_its_round_ran_unbound(root) -> list[str]:
    """A snapshot must measure under the contract its own round recorded.

    ``versions/vNNN/manifest.json`` carries the ``contract`` a release was
    measured under -- model, dtype, device, threads -- and the ledger row of that
    round carries a ``config`` naming the threads it ran and the bar it had to
    clear.  The arms that read a bundle read its factor, its bar, its accuracy
    and its table; none reads the contract, so a snapshot could claim a
    measurement made on another model or another thread count than the round it
    files, and the chain could drift from one contract to another between
    bundles.  Measured: 11 bundles under one identical contract, and the 4 rows
    that still carry a config agree on both threads and bar.

    Not judged: a manifest that states no contract at all -- the field is newer
    than the oldest snapshot, and absence is not a claim.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    fields = ("model", "dtype", "device", "threads")
    seen: tuple | None = None
    seen_bundle = ""
    for path in sorted(versions.glob("v*/manifest.json")):
        try:
            manifest = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict) or not manifest:
            continue
        bundle = path.parent.name
        contract = manifest.get("contract")
        if contract is None:
            continue
        if not isinstance(contract, dict) or not contract:
            bad.append(
                f"versions/{bundle}/manifest.json states a measurement contract that "
                f"is not a mapping ({contract!r})"
            )
            continue
        missing = [name for name in fields if name not in contract or contract[name] in (None, "")]
        if missing:
            bad.append(
                f"versions/{bundle}/manifest.json's contract omits {', '.join(missing)}"
            )
            continue
        shape = tuple((name, repr(contract[name])) for name in fields)
        if seen is None:
            seen, seen_bundle = shape, bundle
        elif shape != seen:
            bad.append(
                f"versions/{bundle}/manifest.json measures under {shape!r} but "
                f"{seen_bundle} measured under {seen!r}"
            )
            continue
        cited = manifest.get("ledger_entry")
        if not isinstance(cited, str) or not cited:
            continue
        row_path = Path(root) / cited
        if not row_path.is_file():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict) or not row:
            continue
        config = row.get("config")
        if not isinstance(config, dict):
            continue
        threads = config.get("threads")
        if isinstance(threads, int) and not isinstance(threads, bool):
            claimed = contract.get("threads")
            if isinstance(claimed, int) and not isinstance(claimed, bool) and claimed != threads:
                bad.append(
                    f"versions/{bundle}/manifest.json claims {claimed} threads but its "
                    f"round ran {threads}"
                )
        bar = config.get("min_perf_index")
        gate = manifest.get("gate")
        if isinstance(bar, (int, float)) and not isinstance(bar, bool):
            if isinstance(gate, (int, float)) and not isinstance(gate, bool):
                if not math.isclose(float(gate), float(bar), rel_tol=1e-12, abs_tol=1e-12):
                    bad.append(
                        f"versions/{bundle}/manifest.json states the bar at {gate!r} but "
                        f"its round was run against {bar!r}"
                    )
    return bad


def _version_bundle_metrics_table_repeats_its_manifest_numbers_unbound(root) -> list[str]:
    """A bundle's table must print the numbers its own manifest holds.

    ``versions/vNNN/metrics.csv`` is the table a reader opens to see what the
    release measured, and ``manifest.json`` holds the same three figures per
    case at full precision.  The arm that reads this table checks which cases it
    names and which columns it carries, never whether the numbers agree, so a
    snapshot could print a table whose baseline belongs to another round while
    the manifest beside it kept the real one.  Measured: 11 bundles, 33 rows, and
    every figure is its manifest's own number rounded to the four decimals the
    table prints.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    pairs = (("baseline", "baseline"), ("candidate", "candidate"),
             ("ratio_vs_baseline", "ratio"))
    for path in sorted(versions.glob("v*/metrics.csv")):
        try:
            manifest = load(path.parent / "manifest.json")
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict) or not manifest:
            continue
        declared = manifest.get("cases")
        if not isinstance(declared, dict):
            continue
        bundle = path.parent.name
        try:
            with path.open(encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
        except (OSError, csv.Error):
            continue
        for row in rows:
            case = row.get("case")
            if not isinstance(case, str) or case not in declared:
                continue
            held = declared.get(case)
            if not isinstance(held, dict):
                continue
            for column, key in pairs:
                printed = row.get(column)
                if printed is None:
                    continue
                try:
                    shown = float(str(printed).strip())
                except (TypeError, ValueError):
                    continue
                real = held.get(key)
                if not isinstance(real, (int, float)) or isinstance(real, bool):
                    continue
                expected = round(float(real), 4)
                if not math.isclose(shown, expected, rel_tol=1e-12, abs_tol=1e-12):
                    bad.append(
                        f"versions/{bundle}/metrics.csv prints {case} {column}="
                        f"{printed!r} but its manifest holds {real!r}, which rounds "
                        f"to {expected!r}"
                    )
    return bad


def _version_bundle_metrics_table_names_its_cases_unbound(root) -> list[str]:
    """A bundle's metrics table must hold a row for each case its manifest names.

    ``versions/vNNN/metrics.csv`` is the table a reader opens to see what the
    release measured.  The arms that read a bundle read its manifest, its ledger
    echo and its trend page; none reads this table, so a snapshot could ship a
    table that drops a case the manifest still claims -- and the reader sees a
    release built on a measurement the table never showed.  Measured: 11 bundles,
    every table carrying exactly its manifest's cases, one row each, with the
    seven columns a reader expects.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    required = ("case", "label", "unit", "baseline", "candidate", "ratio_vs_baseline")
    for path in sorted(versions.glob("v*/metrics.csv")):
        try:
            manifest = load(path.parent / "manifest.json")
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict):
            continue
        declared = manifest.get("cases")
        if not isinstance(declared, dict):
            continue
        bundle = path.parent.name
        try:
            with path.open(encoding="utf-8", newline="") as handle:
                reader = csv.DictReader(handle)
                header = reader.fieldnames or []
                rows = list(reader)
        except (OSError, csv.Error):
            continue
        missing = [name for name in required if name not in header]
        if missing:
            bad.append(
                f"versions/{bundle}/metrics.csv lacks the column(s) {', '.join(missing)}"
            )
            continue
        seen = [row.get("case") for row in rows]
        if len(seen) != len(set(seen)):
            bad.append(f"versions/{bundle}/metrics.csv names a case twice")
        unnamed = [name for name in declared if name not in seen]
        stranger = [name for name in seen if name not in declared]
        if unnamed:
            bad.append(
                f"versions/{bundle}/metrics.csv has no row for "
                f"{', '.join(sorted(unnamed))}, which its manifest measures"
            )
        if stranger:
            bad.append(
                f"versions/{bundle}/metrics.csv carries "
                f"{', '.join(str(name) for name in stranger)}, which its manifest does not name"
            )
    return bad


def _version_trend_page_ends_at_the_release_it_records_unbound(root) -> list[str]:
    """A bundle's trend page must end at the release the bundle records.

    ``versions/vNNN/trend.json`` carries the chain as ``points``, each with a
    number ``n`` and the run it was taken from.  The arms that read a bundle read
    its manifest, its ledger echo and the figures the top-level page draws; none
    reads this list, so a snapshot could embed a chain that stops one release
    short -- and the page would show a trend that never reaches the version the
    reader just opened.  Measured: 11 bundles, every one numbered 1..k and ending
    at the run, time, index and product its manifest records.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    for path in sorted(versions.glob("v*/trend.json")):
        try:
            trend = load(path)
            manifest = load(path.parent / "manifest.json")
        except (OSError, ValueError):
            continue
        if not isinstance(trend, dict) or not isinstance(manifest, dict):
            continue
        points = trend.get("points")
        if not isinstance(points, list) or not points:
            continue
        bundle = path.parent.name
        numbers = [point.get("n") for point in points if isinstance(point, dict)]
        if numbers != list(range(1, len(points) + 1)):
            bad.append(
                f"versions/{bundle}/trend.json numbers its points {numbers[:4]}..."
                f" but holds {len(points)} of them"
            )
        last = points[-1]
        if not isinstance(last, dict):
            continue
        for field in ("run_id", "created_at", "perf_index", "cumulative"):
            if field not in last or field not in manifest:
                continue
            if last[field] != manifest[field]:
                bad.append(
                    f"versions/{bundle}/trend.json ends at {field}={last[field]!r} but "
                    f"its manifest records {manifest[field]!r}"
                )
        if "this_version_perf_index" in trend and "perf_index" in manifest:
            if trend["this_version_perf_index"] != manifest["perf_index"]:
                bad.append(
                    f"versions/{bundle}/trend.json states this_version_perf_index="
                    f"{trend['this_version_perf_index']!r} but its manifest records "
                    f"perf_index={manifest['perf_index']!r}"
                )
    return bad


def _round_restates_the_suite_its_artifact_records_unbound(root) -> list[str]:
    """A round must restate the suite counts its own artifact records.

    Every ledger row carries ``test_suite`` with ``artifact``: the pytest report
    the round filed.  The arms that read a row read its arithmetic (the counts it
    adds up) and that the artifact exists; none compares the row's numbers with
    the numbers inside the artifact, so a row could state 2582 passed while the
    report beside it says 2493 -- and the suite totals the next reader sums would
    be built on a figure no run produced.  Measured: 147 rows name a readable
    report, all four counts agree in every one.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        try:
            row = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        suite = row.get("test_suite")
        if not isinstance(suite, dict):
            continue
        artifact = suite.get("artifact")
        if not isinstance(artifact, str) or not artifact:
            continue
        report_path = Path(root) / artifact
        if not report_path.is_file():
            continue
        try:
            report = load(report_path)
        except (OSError, ValueError):
            continue
        if not isinstance(report, dict) or not isinstance(report.get("passed"), int):
            continue
        for field in ("passed", "failed", "errors", "skipped"):
            stated = suite.get(field)
            recorded = report.get(field)
            if not isinstance(stated, int) or not isinstance(recorded, int):
                continue
            if stated != recorded:
                bad.append(
                    f"benchmarks/ledger/{path.stem}.json states {field}={stated} but "
                    f"{artifact} records {field}={recorded}"
                )
    return bad


def _runbook_sections_name_a_filed_cycle_unbound(root) -> list[str]:
    """A runbook section that names its cycle must have that cycle's ledger row.

    ``docs/CYCLE_RUNBOOK.md`` opens each section with ``## 7.NNN 第 <id> 轮：...``.
    The arms that read this document read the heading numbers and their order;
    none reads the cycle id in the prose, so a section could be written for a
    round that never filed a row -- and a reader who follows the section back to
    the ledger finds nothing to open.  Measured: 172 sections name an id, and
    every one of them has ``benchmarks/ledger/<id>.json``.
    """
    bad: list[str] = []
    doc = Path(root) / "docs" / "CYCLE_RUNBOOK.md"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not doc.is_file() or not ledger.is_dir():
        return bad
    try:
        lines = doc.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return bad
    seen: list[str] = []
    for line in lines:
        if not line.startswith("## "):
            continue
        heading = line[3:].strip()
        match = re.search(r"第\s*(\d{6})\s*轮", heading)
        if not match:
            continue
        run_id = match.group(1)
        if run_id in seen:
            continue
        seen.append(run_id)
        if not (ledger / f"{run_id}.json").is_file():
            bad.append(
                f"docs/CYCLE_RUNBOOK.md files a section for cycle {run_id} but "
                f"benchmarks/ledger/{run_id}.json is not in the archive"
            )
    return bad


def _version_bundle_lists_only_files_it_holds_unbound(root) -> list[str]:
    """A bundle's manifest must list files the bundle actually holds.

    ``versions/vNNN/manifest.json`` states ``files``: what the snapshot contains.
    Each entry is relative to the bundle directory.  The arms that read a bundle
    read its name, numbers, dates and ledger echo; none read this list, so a
    manifest could promise a ``metrics.csv`` or ``trend.json`` the directory never
    got -- and a reader who trusts the manifest would open a file that is not there.
    Measured: 11 bundles, 66 listed paths, all present in their directory.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    for path in sorted(versions.glob("v*/manifest.json")):
        try:
            manifest = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict):
            continue
        listed = manifest.get("files")
        if not isinstance(listed, list):
            continue
        bundle = path.parent
        name = manifest.get("version")
        if not isinstance(name, str) or not name:
            name = bundle.name
        for entry in listed:
            if not isinstance(entry, str) or not entry.strip():
                continue
            target = bundle / entry
            if not target.exists():
                bad.append(
                    f"versions/{name}/manifest.json lists {entry!r}, which the bundle "
                    f"does not hold"
                )
    return bad


def _version_baseline_ref_is_the_prerelease_unbound(root) -> list[str]:
    """Every accepted bundle must have been measured against ``prerelease``.

    ``versions/vNNN/manifest.json`` records ``baseline_ref``: the ref the accepted
    round's gate compared against.  The archive's rule is that a round measures the
    candidate against ``prerelease`` and never against ``main`` -- ``main`` is not
    touched by any cycle.  No arm read ``baseline_ref`` at all, so a bundle could
    declare a baseline on another ref and every reader of that bundle would still
    see a clean accepted release.  Measured: 11 bundles, all state ``prerelease``.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    for path in sorted(versions.glob("v*/manifest.json")):
        try:
            manifest = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict):
            continue
        stated = manifest.get("baseline_ref")
        if not isinstance(stated, str) or not stated.strip():
            continue
        if stated.strip() != "prerelease":
            name = manifest.get("version")
            if not isinstance(name, str) or not name:
                name = path.parent.name
            bad.append(
                f"versions/{name}/manifest.json states baseline_ref {stated!r}: every "
                f"accepted round is measured against prerelease"
            )
    return bad


def _version_snapshot_follows_the_release_it_records_unbound(root) -> list[str]:
    """A bundle's snapshot stamp must not precede the release it records.

    Each ``versions/vNNN/manifest.json`` carries two stamps: ``created_at``, the
    release's own time, and ``snapshot_at``, the moment the bundle was written.
    The arms that read a bundle read its name, its numbers and its ledger echo;
    nothing read ``snapshot_at`` at all, so a bundle whose snapshot stamp is older
    than the release it records claims it was cut before that release existed --
    which is what a snapshot assembled from a restored or hand-written directory
    looks like.  Measured: 11 bundles, every ``snapshot_at`` at or after its
    ``created_at``.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    for path in sorted(versions.glob("v*/manifest.json")):
        try:
            manifest = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict):
            continue

        def instant(value):
            if not isinstance(value, str):
                return None
            text = value.strip()
            if not text:
                return None
            try:
                stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
            except ValueError:
                return None
            if stamp.tzinfo is None:
                return None
            return stamp

        created = instant(manifest.get("created_at"))
        snapshot = instant(manifest.get("snapshot_at"))
        if created is None or snapshot is None:
            continue
        if snapshot < created:
            name = manifest.get("version")
            if not isinstance(name, str) or not name:
                name = path.parent.name
            bad.append(
                f"versions/{name}/manifest.json is snapshotted at "
                f"{manifest.get('snapshot_at')}, before the release it records "
                f"({manifest.get('created_at')})"
            )
    return bad


def _landed_files_are_declared_by_the_round_unbound(root) -> list[str]:
    """A decision's landed files must be the ones the round declares it shipped.

    ``proposals_decision.json`` records what the approval landed: ``approved.landed.files``.
    The round's own artifact record -- ``no_gate.json`` or ``gate.json`` -- carries
    ``changed_files``, the list the cycle contract reads to prove what the round changed.
    No arm read ``landed.files`` at all, so a decision could land a file the round never
    declares, and the record would contain a change no reader of the round can see.
    Measured: 238 rounds state both sides and in all 238 every landed path is declared.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals_decision.json")):
        run_id = path.parent.name
        try:
            decision = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(decision, dict):
            continue
        approved = decision.get("approved")
        if not isinstance(approved, dict):
            continue
        landed = approved.get("landed")
        if not isinstance(landed, dict):
            continue
        files = landed.get("files")
        if not isinstance(files, list):
            continue
        declared = None
        for name in ("no_gate.json", "gate.json"):
            other = path.parent / name
            if not other.is_file():
                continue
            try:
                doc = load(other)
            except (OSError, ValueError):
                continue
            if isinstance(doc, dict) and isinstance(doc.get("changed_files"), list):
                declared = doc["changed_files"]
                break
        if declared is None:
            continue
        for name in files:
            if not isinstance(name, str) or not name:
                continue
            if name not in declared:
                bad.append(
                    f"gates/{run_id}/proposals_decision.json lands {name!r}, a path the "
                    f"round's own changed_files does not declare"
                )
    return bad


def _version_index_is_stamped_after_its_entries_unbound(root) -> list[str]:
    """The version index must be stamped no earlier than the entries it lists.

    ``versions/index.json`` carries ``updated_at`` beside the chain it indexes: the
    file is rewritten when a release is added, so its stamp is the moment the newest
    entry became part of the chain.  The label arm reads where each entry sits, the
    date arm reads the entries against each other, and the board arm reads the three
    regenerated boards -- none of them reads this stamp, so an index whose
    ``updated_at`` predates its own newest entry claims it was written before it
    already listed a release, which is what a hand-merged or restored index looks
    like.  Measured: ``updated_at`` 2026-12-03T03:37:08+0800, newest entry
    2026-12-03T03:37:06+0800.
    """
    bad: list[str] = []
    path = Path(root) / "benchmarks" / "results" / "versions" / "index.json"
    if not path.is_file():
        return bad
    try:
        doc = load(path)
    except (OSError, ValueError):
        return bad
    if not isinstance(doc, dict):
        return bad

    def instant(value):
        if not isinstance(value, str):
            return None
        text = value.strip()
        if not text:
            return None
        try:
            stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        if stamp.tzinfo is None:
            return None
        return stamp

    stamp = instant(doc.get("updated_at"))
    if stamp is None:
        return bad
    entries = doc.get("versions")
    if not isinstance(entries, list):
        return bad
    newest = None
    newest_label = None
    for rank, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            continue
        entry_stamp = instant(entry.get("created_at"))
        if entry_stamp is None:
            continue
        if newest is None or entry_stamp > newest:
            newest = entry_stamp
            label = entry.get("version")
            newest_label = label if isinstance(label, str) else f"entry {rank}"
    if newest is None:
        return bad
    if stamp < newest:
        bad.append(
            f"benchmarks/results/versions/index.json is stamped {doc.get('updated_at')} "
            f"but lists {newest_label}, a release created later"
        )
    return bad


def _version_index_chain_is_dated_in_rank_order_unbound(root) -> list[str]:
    """The chain's dates must rise with its ranks.

    ``versions/index.json`` is the release chain: entry N is release N, built on
    entry N-1.  The label arm reads where each entry sits and the row arm reads
    each entry's date against its ledger row, but nothing reads the dates against
    each other -- an entry inserted under an older version, or a chain rebuilt
    from bundles whose stamps were re-taken, could carry a date earlier than the
    release it lands after and still satisfy every per-entry reader.  Measured:
    11 entries, each stamp at or after the one before it.
    """
    bad: list[str] = []
    path = Path(root) / "benchmarks" / "results" / "versions" / "index.json"
    if not path.is_file():
        return bad
    try:
        doc = load(path)
    except (OSError, ValueError):
        return bad
    entries = doc.get("versions") if isinstance(doc, dict) else None
    if not isinstance(entries, list):
        return bad

    def instant(value):
        if not isinstance(value, str):
            return None
        text = value.strip()
        if not text:
            return None
        try:
            stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        return stamp

    def placed(stamp):
        if stamp is None or stamp.tzinfo is None:
            return None
        return stamp

    previous = None
    previous_label = None
    for rank, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            continue
        stamp = placed(instant(entry.get("created_at")))
        if stamp is None:
            continue
        label = entry.get("version")
        if not isinstance(label, str):
            label = f"entry {rank}"
        if previous is not None and stamp < previous:
            bad.append(
                f"benchmarks/results/versions/index.json {label} is dated "
                f"{entry.get('created_at')} before the {previous_label} it lands after"
            )
        previous = stamp
        previous_label = label
    return bad


def _version_index_label_is_its_rank_unbound(root) -> list[str]:
    """A version's label must be its rank in the release chain.

    ``versions/index.json`` is read two ways: by label (``versions/v011``) and by
    position (the eleventh release).  The chain digest is the accepted releases in
    order, so an entry whose label disagrees with where it sits makes the two readings
    name different releases -- a hand-edited or back-dated index keeps every other arm
    green while ``v010`` points at the tenth directory label and the eleventh release.
    Measured: 11 entries, each ``vNNN`` equal to its 1-based rank, ``latest`` = last.
    """
    bad: list[str] = []
    path = Path(root) / "benchmarks" / "results" / "versions" / "index.json"
    if not path.is_file():
        return bad
    try:
        doc = load(path)
    except (OSError, ValueError):
        return bad
    entries = doc.get("versions") if isinstance(doc, dict) else None
    if not isinstance(entries, list):
        return bad
    for rank, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            continue
        label = entry.get("version")
        if not isinstance(label, str):
            continue
        expected = f"v{rank:03d}"
        if label != expected:
            bad.append(
                f"benchmarks/results/versions/index.json entry {rank} is labelled "
                f"{label}, not {expected} for its rank in the chain"
            )
    return bad


def _runbook_headings_are_distinct_and_in_order_unbound(root) -> list[str]:
    """The runbook's numbered sections must each appear once, in rising order.

    ``docs/CYCLE_RUNBOOK.md`` is append-only and its ``## 7.N`` headings are the only
    map of it: every cycle cites its own number and the reader who follows one lands on
    the section by that number.  Two sections with the same number make that landing
    ambiguous, and a section whose number is lower than the one above it makes the
    file's own order claim two things at once -- exactly what a cherry-picked heading
    collision produces.  Measured: 218 headings, all distinct, strictly rising.
    """
    bad: list[str] = []
    path = Path(root) / "docs" / "CYCLE_RUNBOOK.md"
    if not path.is_file():
        return bad
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return bad
    seen: dict[int, int] = {}
    previous = None
    line_no = 0
    for line_no, line in enumerate(text.splitlines(), 1):
        stripped = line.lstrip()
        if not stripped.startswith("## 7."):
            continue
        rest = stripped[5:]
        digits = ""
        for char in rest:
            if not char.isdigit():
                break
            digits += char
        if not digits:
            continue
        number = int(digits)
        if number in seen:
            bad.append(
                f"docs/CYCLE_RUNBOOK.md numbers two sections 7.{number} "
                f"(lines {seen[number]} and {line_no})"
            )
        else:
            seen[number] = line_no
        if previous is not None and number <= previous:
            bad.append(
                f"docs/CYCLE_RUNBOOK.md section 7.{number} at line {line_no} does not "
                f"rise above the 7.{previous} above it"
            )
        previous = number
    return bad


def _publish_stamps_declare_their_contract_and_refs_unbound(root) -> list[str]:
    """A publish stamp must say which contract it is and where it landed.

    ``pytest.json`` grows a ``published`` block once the round is pushed.  Two of its
    fields are never read by any arm: ``contract`` -- the name of the rule that says
    ``final_tree`` identifies the run -- and ``refs_containing``, the refs the push
    left that tree on.  A stamp could carry a contract nobody implements, or a ref
    that is not a full ref name, and every other check would stay green while the
    pointer it publishes is unreadable.  Measured: 338 stamps declare the contract,
    all say ``run-tree-sha/1``, and each names at least one ``refs/...`` entry.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/pytest.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        stamp = doc.get("published")
        if not isinstance(stamp, dict):
            continue
        where = f"gates/{path.parent.name}/pytest.json"
        contract = stamp.get("contract")
        if isinstance(contract, str) and contract != "run-tree-sha/1":
            bad.append(
                f"{where} publishes under contract {contract!r}, which no reader implements"
            )
        refs = stamp.get("refs_containing")
        if refs is not None:
            if not isinstance(refs, list) or not refs:
                bad.append(f"{where} publishes no ref its tree was left on")
            else:
                for ref in refs:
                    if not isinstance(ref, str) or not ref.startswith("refs/"):
                        bad.append(
                            f"{where} names {ref!r} as a ref containing its tree, but a "
                            f"ref must be a full refs/... name"
                        )
    return bad


def _regenerated_boards_are_stamped_after_the_rows_they_summarize_unbound(root) -> list[str]:
    """A board rebuilt at publish must be stamped after the row it summarizes.

    Every published dashboard carries ``generated_at``: the moment the publish step
    rebuilt it from the ledger.  That stamp is the only way a reader can tell whether a
    board knows about the newest cycle, and nothing compared it with the rows it
    summarizes -- a board could be stamped before the cycle it plots existed, so its
    numbers would describe an archive that had not yet received the row beside it.
    Measured: the three regenerated boards are all stamped after the newest row.
    """
    bad: list[str] = []

    def instant(text):
        if not isinstance(text, str) or not text.strip():
            return None
        value = text.strip()
        if len(value) > 5 and value[-5] in "+-" and value[-4:].isdigit():
            value = f"{value[:-2]}:{value[-2:]}"
        try:
            return datetime.fromisoformat(value)
        except (TypeError, ValueError):
            return None

    def placed(text):
        value = instant(text)
        if value is None or value.tzinfo is None:
            return None  # no offset => cannot be ordered against an offset-bearing stamp
        return value

    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    newest = None
    for row_path in sorted(ledger.glob("*.json")):
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        stamp = row.get("created_at") if isinstance(row, dict) else None
        if not isinstance(stamp, str):
            continue
        parsed = placed(stamp)
        if parsed is None:
            continue
        if newest is None or parsed > newest[0]:
            newest = (parsed, stamp)
    if newest is None:
        return bad
    boards = (
        "benchmarks/results/dashboard/dashboard.json",
        "benchmarks/results/dashboard/ledger-index.json",
        "benchmarks/results/gate_registry.json",
    )
    for name in boards:
        path = Path(root) / name
        if not path.is_file():
            continue
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        stamp = doc.get("generated_at") if isinstance(doc, dict) else None
        if not isinstance(stamp, str):
            continue
        parsed = placed(stamp)
        if parsed is None:
            continue
        if parsed < newest[0]:
            bad.append(
                f"{name} is stamped {stamp!r}, before the newest ledger row it "
                f"summarizes ({newest[1]!r})"
            )
    return bad


def _dashboard_point_sequence_is_numbered_and_unique_unbound(root) -> list[str]:
    """The trend board's points must be one numbered pass over distinct cycles.

    ``dashboard.json`` plots its points in order and stamps each with ``n``, and the
    summary repeats how many cycles and how many acceptances that sequence holds.  A
    board could list one cycle twice -- the curve then shows a run that never happened,
    and its tallies count it -- or lose a point's number so two points claim the same
    place.  Nothing checked the sequence against itself.  Measured: 1514 points, ``n``
    runs 1..1514 in order, every ``run_id`` distinct, and the summary's cycle and
    acceptance tallies are the ones those points give.
    """
    bad: list[str] = []
    path = Path(root) / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    if not path.is_file():
        return bad
    try:
        doc = load(path)
    except (OSError, ValueError):
        return bad
    if not isinstance(doc, dict):
        return bad
    points = doc.get("cycles")
    if not isinstance(points, list):
        return bad
    seen: dict[str, int] = {}
    accepted = 0
    for index, point in enumerate(points, 1):
        if not isinstance(point, dict):
            continue
        run = point.get("run_id")
        if isinstance(run, str) and run:
            if run in seen:
                bad.append(
                    f"dashboard.json lists cycle {run!r} twice, at points "
                    f"{seen[run]} and {index}"
                )
            else:
                seen[run] = index
        ordinal = point.get("n")
        if ordinal != index:
            bad.append(
                f"dashboard.json point {index} carries n={ordinal!r}"
            )
        if point.get("decision") == "accepted":
            accepted += 1
    summary = doc.get("summary")
    if isinstance(summary, dict):
        stated = summary.get("cycles")
        if isinstance(stated, int) and stated != len(points):
            bad.append(
                f"dashboard.json summary counts {stated} cycles, but the board plots "
                f"{len(points)} points"
            )
        stated = summary.get("accepted")
        if isinstance(stated, int) and stated != accepted:
            bad.append(
                f"dashboard.json summary counts {stated} accepted rounds, but "
                f"{accepted} of its points are accepted"
            )
    return bad


def _dashboard_cumulative_is_the_product_of_its_chain_unbound(root) -> list[str]:
    """The trend board's running product must be the product of its own points.

    ``dashboard.json`` prints ``cumulative`` beside every one of its points: the
    multiplier the trend page plots and the headline the summary repeats.  Each point
    also carries its own ``perf_index`` and ``decision``, so the chain is checkable
    from the board alone -- nothing compared the printed product against the accepted
    ratios that precede it, so a board could plot a curve whose last point claims a
    multiplier its own points do not multiply to, and the summary would repeat it.
    Measured: 1513 points, every point's ``cumulative`` is the running product of the
    accepted ``perf_index`` values up to it, and the summary's figure is the last one.
    """
    bad: list[str] = []
    path = Path(root) / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    if not path.is_file():
        return bad
    try:
        doc = load(path)
    except (OSError, ValueError):
        return bad
    if not isinstance(doc, dict):
        return bad
    points = doc.get("cycles")
    if not isinstance(points, list):
        return bad
    running = 1.0
    for point in points:
        if not isinstance(point, dict):
            continue
        if point.get("decision") == "accepted":
            ratio = point.get("perf_index")
            if isinstance(ratio, (int, float)):
                running *= float(ratio)
        stated = point.get("cumulative")
        if not isinstance(stated, (int, float)):
            bad.append(
                f"dashboard.json point {point.get('run_id')!r} carries no numeric cumulative"
            )
            continue
        if abs(float(stated) - running) > 1e-9:
            bad.append(
                f"dashboard.json point {point.get('run_id')!r} plots cumulative "
                f"{float(stated)!r}, but the accepted ratios up to it multiply to {running!r}"
            )
    summary = doc.get("summary")
    if isinstance(summary, dict):
        stated = summary.get("cumulative")
        if isinstance(stated, (int, float)) and abs(float(stated) - running) > 1e-9:
            bad.append(
                f"dashboard.json summary states cumulative {float(stated)!r}, but the "
                f"board's own points multiply to {running!r}"
            )
    return bad


def _version_candidate_sha_is_the_measured_commit_unbound(root) -> list[str]:
    """A version's published commit must be the commit its round actually measured.

    Each index entry names a short ``candidate_sha``; the snapshot's ``manifest.json``
    repeats it; the ledger row records the full ``candidate.sha`` that the gate ran
    against.  Those three are the only link between "v011 exists" and "this code was
    measured", and nothing chained them: a bundle could be published for a commit the
    round never built, or the index and the manifest could name two different commits
    of the same version.  Measured: 11 versions, the index equals the manifest and the
    manifest's short sha is a prefix of the ledger's full sha.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    ledger = Path(root) / "benchmarks" / "ledger"
    index = versions / "index.json"
    if not index.is_file() or not ledger.is_dir():
        return bad
    try:
        doc = load(index)
    except (OSError, ValueError):
        return bad
    if not isinstance(doc, dict):
        return bad
    entries = doc.get("versions")
    if not isinstance(entries, list):
        return bad
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = entry.get("version")
        run = entry.get("run_id")
        short = entry.get("candidate_sha")
        if not isinstance(short, str) or not short:
            continue
        if isinstance(name, str):
            manifest_path = versions / name / "manifest.json"
            if manifest_path.is_file():
                try:
                    manifest = load(manifest_path)
                except (OSError, ValueError):
                    manifest = None
                if isinstance(manifest, dict):
                    stated = manifest.get("candidate_sha")
                    if isinstance(stated, str) and stated != short:
                        bad.append(
                            f"versions/index.json names commit {short!r} for {name!r}, but "
                            f"{name}/manifest.json names {stated!r}"
                        )
        if not isinstance(run, str):
            continue
        row_path = ledger / f"{run}.json"
        if not row_path.is_file():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        candidate = row.get("candidate") if isinstance(row, dict) else None
        full = candidate.get("sha") if isinstance(candidate, dict) else None
        if isinstance(full, str) and full and not full.startswith(short):
            bad.append(
                f"versions/index.json names commit {short!r} for {name!r}, but its ledger row "
                f"measured {full!r}"
            )
    return bad


def _version_index_echoes_the_row_timestamp_unbound(root) -> list[str]:
    """A snapshot's timestamp in the index must be the ledger row's own timestamp.

    ``versions/index.json`` publishes, per version, the moment its bundle was cut; that
    date is what the release notes and the trend page print as "released on", and it is
    the only clock a reader can tie a version to.  The ledger row states when the round
    was recorded.  Nothing compared the two, so a snapshot could be dated to a day the
    round never existed -- sorting the release history by a time its own record denies.
    Measured: 11 versions, each ``created_at`` equals the row's to the second.
    """
    bad: list[str] = []
    index = Path(root) / "benchmarks" / "results" / "versions" / "index.json"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not index.is_file() or not ledger.is_dir():
        return bad
    try:
        doc = load(index)
    except (OSError, ValueError):
        return bad
    if not isinstance(doc, dict):
        return bad
    entries = doc.get("versions")
    if not isinstance(entries, list):
        return bad
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        run = entry.get("run_id")
        stamped = entry.get("created_at")
        if not isinstance(run, str) or not isinstance(stamped, str):
            continue
        row_path = ledger / f"{run}.json"
        if not row_path.is_file():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        held = row.get("created_at")
        if isinstance(held, str) and held != stamped:
            bad.append(
                f"versions/index.json dates {entry.get('version')!r} at {stamped!r}, but its "
                f"ledger row {run} was recorded at {held!r}"
            )
    return bad


def _gate_registry_summary_matches_its_status_table_unbound(root) -> list[str]:
    """The registry's summary must repeat its own status table, and add up to its rows.

    ``gate_registry.json`` states the archive twice: ``by_status`` counts the rounds by
    verdict, and ``summary`` restates the same verdicts under the names the dashboard and
    the runbook quote (``gates_assessed_clean``, ``measured_unstable``, ``not_assessed``,
    ``recorded_true_unmeasured``).  Two spellings of one count drift apart silently --
    the table would say 32 unstable rounds while the sentence beside it said 30 -- and
    the per-decision cross-tab could still total correctly.  Measured: the four shared
    figures agree, and the status table sums to ``summary.entries``.
    """
    bad: list[str] = []
    path = Path(root) / "benchmarks" / "results" / "gate_registry.json"
    if not path.is_file():
        return bad
    try:
        doc = load(path)
    except (OSError, ValueError):
        return bad
    if not isinstance(doc, dict):
        return bad
    by_status = doc.get("by_status")
    summary = doc.get("summary")
    if not isinstance(by_status, dict) or not isinstance(summary, dict):
        return bad

    def number(value):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return float(value)

    pairs = (
        ("measured_clean", "gates_assessed_clean"),
        ("measured_unstable", "measured_unstable"),
        ("not_assessed", "not_assessed"),
        ("recorded_true_unmeasured", "recorded_true_unmeasured"),
    )
    for status, key in pairs:
        counted, stated = number(by_status.get(status)), number(summary.get(key))
        if counted is None or stated is None:
            continue
        if counted != stated:
            bad.append(
                f"gate_registry.json summarises {key} as {int(stated)}, but its status table "
                f"counts {int(counted)} {status} rounds"
            )
    total = 0.0
    complete = True
    for value in by_status.values():
        counted = number(value)
        if counted is None:
            complete = False
            break
        total += counted
    entries = number(summary.get("entries"))
    if complete and entries is not None and total != entries:
        bad.append(
            f"gate_registry.json summarises {int(entries)} entries, but its status table "
            f"sums to {int(total)}"
        )
    return bad


def _dashboard_cycles_echo_the_ledger_unbound(root) -> list[str]:
    """Every point on the dashboard's trend series must match the ledger row it names.

    ``dashboard.json``'s ``cycles`` array is the series behind the trend page: one
    point per ledger row, carrying that row's run id, its timestamp and its decision.
    Nothing compared a point with the row it points at, so the published curve could
    attribute a timestamp or a verdict to a round that its own record does not state --
    and a reader tracing a jump back to the cycle would land on a row that disagrees.
    Measured: 1509 points, every named row exists and states the same ``created_at``
    and ``decision``.
    """
    bad: list[str] = []
    dash = Path(root) / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not dash.is_file() or not ledger.is_dir():
        return bad
    try:
        page = load(dash)
    except (OSError, ValueError):
        return bad
    if not isinstance(page, dict):
        return bad
    series = page.get("cycles")
    if not isinstance(series, list):
        return bad
    for point in series:
        if not isinstance(point, dict):
            continue
        name = point.get("run_id")
        if not isinstance(name, str):
            continue
        row_path = ledger / f"{name}.json"
        if not row_path.is_file():
            bad.append(f"dashboard.json plots cycle {name!r}, but the ledger holds no such row")
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        for key in ("created_at", "decision"):
            stated = point.get(key)
            held = row.get(key)
            if isinstance(stated, str) and isinstance(held, str) and stated != held:
                bad.append(
                    f"dashboard.json states {key} {stated!r} for cycle {name}, but its ledger "
                    f"row states {held!r}"
                )
    return bad


def _ledger_index_covers_the_ledger_unbound(root) -> list[str]:
    """The dashboard's cycle index must list exactly the ledger rows on disk.

    ``dashboard/ledger-index.json`` is the list behind the dashboard's "every cycle"
    table and its filters: each name is a round the page offers to open.  The ledger
    directory is the record.  Nothing compared the two, so the page could offer a round
    whose row was never written, or quietly omit a round that exists -- the table would
    look complete while its own record said otherwise.  Measured: 1508 names, 1508
    ledger rows, no name without a row and no row left unlisted.
    """
    bad: list[str] = []
    path = Path(root) / "benchmarks" / "results" / "dashboard" / "ledger-index.json"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not path.is_file() or not ledger.is_dir():
        return bad
    try:
        doc = load(path)
    except (OSError, ValueError):
        return bad
    if not isinstance(doc, dict):
        return bad
    runs = doc.get("runs")
    if not isinstance(runs, list):
        return bad
    listed = {name for name in runs if isinstance(name, str)}
    held = {item.stem for item in ledger.glob("*.json") if item.is_file()}
    for name in sorted(listed - held):
        bad.append(f"ledger-index.json lists cycle {name!r}, but the ledger holds no such row")
    for name in sorted(held - listed):
        bad.append(f"the ledger holds cycle {name!r}, but ledger-index.json does not list it")
    return bad


def _gate_registry_totals_its_entries_unbound(root) -> list[str]:
    """The gate registry's cross-tab must total the entries it lists.

    ``gate_registry.json`` publishes ``entries`` (one row per ledger record) and, beside
    them, a ``by_decision`` cross-tab of decision x status that the dashboard prints as
    the project's shape, plus ``summary.entries``.  Nothing related the aggregates to the
    rows they aggregate, so a registry could count a round once in the table and twice in
    the totals -- the numbers readers use to judge how much of the history was actually
    measured -- while every entry stayed individually true.  Measured: 1507 entries, the
    four decision totals and all 24 cells agree with the rows, and the summary count is
    the length of the list.
    """
    bad: list[str] = []
    path = Path(root) / "benchmarks" / "results" / "gate_registry.json"
    if not path.is_file():
        return bad
    try:
        doc = load(path)
    except (OSError, ValueError):
        return bad
    if not isinstance(doc, dict):
        return bad
    entries = doc.get("entries")
    if not isinstance(entries, list):
        return bad
    cells: dict[tuple[str, str], int] = {}
    for row in entries:
        if not isinstance(row, dict):
            continue
        decision, status = row.get("decision"), row.get("status")
        if not isinstance(decision, str) or not isinstance(status, str):
            continue
        cells[(decision, status)] = cells.get((decision, status), 0) + 1
    table = doc.get("by_decision")
    if isinstance(table, dict):
        for decision, row in table.items():
            if not isinstance(decision, str) or not isinstance(row, dict):
                continue
            for status, stated in row.items():
                if isinstance(stated, bool) or not isinstance(stated, (int, float)):
                    continue
                counted = cells.get((decision, str(status)), 0)
                if float(stated) != float(counted):
                    bad.append(
                        f"gate_registry.json counts {stated} entries for {decision}/{status}, "
                        f"but its own entries list holds {counted}"
                    )
    summary = doc.get("summary")
    if isinstance(summary, dict):
        stated = summary.get("entries")
        if isinstance(stated, (int, float)) and not isinstance(stated, bool):
            if float(stated) != float(len(entries)):
                bad.append(
                    f"gate_registry.json summarises {stated} entries, but lists {len(entries)}"
                )
    return bad


def _dashboard_summary_names_the_latest_release_unbound(root) -> list[str]:
    """The dashboard headline must describe the newest release the index lists.

    ``dashboard.json``'s ``summary`` block is the top of the published page: the
    accepted count, the cumulative multiple and the cycle id of "the current
    release".  ``versions/index.json`` knows which version that is.  Both are rebuilt
    by the same publish, but nothing tied the headline to the newest snapshot, so the
    page could crown a cumulative multiple that the newest bundle never states -- the
    one figure every reader quotes -- and still look self-consistent.  Measured: 11
    accepted versions, the summary's count, cumulative and latest cycle all name the
    newest one.
    """
    bad: list[str] = []
    dash = Path(root) / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    index = Path(root) / "benchmarks" / "results" / "versions" / "index.json"
    if not dash.is_file() or not index.is_file():
        return bad
    try:
        page = load(dash)
        doc = load(index)
    except (OSError, ValueError):
        return bad
    if not isinstance(page, dict) or not isinstance(doc, dict):
        return bad
    summary = page.get("summary")
    listed = doc.get("versions")
    if not isinstance(summary, dict) or not isinstance(listed, list) or not listed:
        return bad
    newest = listed[-1]
    if not isinstance(newest, dict):
        return bad
    name = doc.get("latest")

    mine, theirs = summary.get("cumulative"), newest.get("cumulative")
    if not isinstance(mine, bool) and isinstance(mine, (int, float)):
        if not isinstance(theirs, bool) and isinstance(theirs, (int, float)):
            if abs(float(mine) - float(theirs)) > 1e-12:
                bad.append(
                    f"dashboard.json headlines cumulative {mine}, but the newest version "
                    f"{name!r} states {theirs}"
                )

    cycle, run = summary.get("latest_cycle"), newest.get("run_id")
    if isinstance(cycle, str) and isinstance(run, str) and cycle != run:
        bad.append(
            f"dashboard.json headlines latest_cycle {cycle!r}, but the newest version "
            f"{name!r} was run {run!r}"
        )

    accepted = summary.get("accepted")
    total = doc.get("count")
    if not isinstance(total, (int, float)) or isinstance(total, bool):
        total = len(listed)
    if not isinstance(accepted, bool) and isinstance(accepted, (int, float)):
        if float(accepted) != float(total):
            bad.append(
                f"dashboard.json headlines {accepted} accepted versions, but the index "
                f"lists {total}"
            )
    return bad


def _dashboard_versions_echo_the_index_unbound(root) -> list[str]:
    """The dashboard's version table must say what the version index says.

    ``dashboard.json`` carries a ``versions`` array that the published page renders
    as the release table: per version its run, its factor and its cumulative
    multiple.  ``index.json`` is the authoritative list.  Both files are rebuilt by
    the same publish, but nothing compared them, so the page a reader lands on could
    print a different factor or cumulative multiple for a version than the index --
    and than the release note -- while each file stayed valid on its own.  Measured:
    11 versions, the two arrays agree on version, run_id, perf_index and cumulative.
    """
    bad: list[str] = []
    dash = Path(root) / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    index = Path(root) / "benchmarks" / "results" / "versions" / "index.json"
    if not dash.is_file() or not index.is_file():
        return bad
    try:
        rows = load(dash)
        doc = load(index)
    except (OSError, ValueError):
        return bad
    if not isinstance(rows, dict) or not isinstance(doc, dict):
        return bad
    shard = rows.get("versions")
    listed = doc.get("versions")
    if not isinstance(shard, list) or not isinstance(listed, list):
        return bad
    truth = {e["version"]: e for e in listed if isinstance(e, dict) and isinstance(e.get("version"), str)}
    for row in shard:
        if not isinstance(row, dict):
            continue
        name = row.get("version")
        if not isinstance(name, str) or name not in truth:
            continue
        other = truth[name]
        for key in ("run_id", "perf_index", "cumulative"):
            mine, theirs = row.get(key), other.get(key)
            if isinstance(mine, bool) or isinstance(theirs, bool):
                continue
            if isinstance(mine, (int, float)) and isinstance(theirs, (int, float)):
                if abs(float(mine) - float(theirs)) > 1e-12:
                    bad.append(
                        f"dashboard.json states {key} {mine} for {name}, but "
                        f"versions/index.json states {theirs}"
                    )
            elif isinstance(mine, str) and isinstance(theirs, str):
                if mine != theirs:
                    bad.append(
                        f"dashboard.json states {key} {mine!r} for {name}, but "
                        f"versions/index.json states {theirs!r}"
                    )
    return bad


def _version_index_cumulative_is_the_product_unbound(root) -> list[str]:
    """Each version's cumulative factor must be the running product of its own.

    ``index.json`` states, per version, a ``perf_index`` (what that round gained)
    and a ``cumulative`` (what the project has gained by then).  The cumulative
    number is the headline of every release note -- "2.837x" -- and nothing
    recomputed it from the factors beside it, so a release could be advertised at a
    product its own rows do not multiply to, and the trend page's curve and the
    note's sentence would disagree while every row stayed internally fine.
    Measured: 11 versions, and every ``cumulative`` equals the product of the
    ``perf_index`` values up to and including that row, to within 1e-9.

    Not judged: a row missing either number, or one that states a value that is not
    a number -- the schema arms report the shape, and a product needs the factors.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    index = versions / "index.json"
    if not index.is_file():
        return bad
    try:
        doc = load(index)
    except (OSError, ValueError):
        return bad
    if not isinstance(doc, dict):
        return bad
    entries = doc.get("versions")
    if not isinstance(entries, list):
        return bad
    product = 1.0
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        factor = entry.get("perf_index")
        if isinstance(factor, bool) or not isinstance(factor, (int, float)):
            continue
        product *= float(factor)
        cumulative = entry.get("cumulative")
        if isinstance(cumulative, bool) or not isinstance(cumulative, (int, float)):
            continue
        if abs(product - float(cumulative)) > 1e-9:
            name = entry.get("version")
            bad.append(
                f"versions/index.json states cumulative {cumulative} for {name!r}, but the "
                f"perf_index values up to that row multiply to {product!r}"
            )
    return bad


def _version_index_latest_is_the_newest_unbound(root) -> list[str]:
    """The version index's ``latest`` must be the newest version it lists.

    ``index.json`` states ``latest`` beside the ordered ``versions`` list, and the
    dashboard's headline, the trend page's "current" row and the release notes all
    print ``latest`` as the newest release.  Nothing compared it with the list, so
    an index could keep advertising ``v010`` after ``v011`` was cut -- or order the
    rows so the newest version sits below an older one -- and the page would be
    right about every row and wrong about which one is current.  Measured: 11
    versions are listed in ascending order and ``latest`` names the last of them.

    Not judged: what the version numbers mean beyond their order -- the factor and
    run-id arms read the numbers themselves -- and an index without a list, a
    ``latest`` or fewer than two rows, where "newest" has nothing to compare with.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    index = versions / "index.json"
    if not index.is_file():
        return bad
    try:
        doc = load(index)
    except (OSError, ValueError):
        return bad
    if not isinstance(doc, dict):
        return bad
    entries = doc.get("versions")
    if not isinstance(entries, list):
        return bad
    listed: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        version = entry.get("version")
        if isinstance(version, str) and version.strip():
            listed.append(version.strip())
    if len(listed) < 2:
        return bad
    if listed != sorted(listed):
        bad.append(
            "versions/index.json lists its versions out of order: " + ", ".join(listed)
        )
    latest = doc.get("latest")
    if isinstance(latest, str) and latest.strip() and latest.strip() != listed[-1]:
        bad.append(
            f"versions/index.json names latest {latest.strip()!r}, but the newest version "
            f"it lists is {listed[-1]!r}"
        )
    return bad


def _version_index_echoes_manifest_factor_unbound(root) -> list[str]:
    """The version index must quote the factor its bundle's manifest measured.

    ``index.json`` states each ``vNNN``'s ``perf_index`` and the bundle's own
    ``manifest.json`` states it again; the trend page multiplies the indexed
    factors into the cumulative curve while ``PERF_TREND.md`` and the version
    README quote the manifest.  Nothing compared the two, so a release could be
    drawn at one factor and described at another, and the cumulative product --
    the number every release note carries -- would be assembled from numbers the
    snapshot never measured.  Measured: 11 versions are indexed and in all 11 the
    factor the index states is the factor the bundle's manifest states.

    Not judged: a factor that is missing or not a number on either side, and
    whether the factor itself follows from the gate -- the ledger row arms read
    the published index against the artifact metrics, and this arm reads only the
    two statements of the release's own number.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    index = versions / "index.json"
    if not index.is_file():
        return bad
    try:
        doc = load(index)
    except (OSError, ValueError):
        return bad
    if not isinstance(doc, dict):
        return bad
    entries = doc.get("versions")
    if not isinstance(entries, list):
        return bad
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        version = entry.get("version")
        if not isinstance(version, str) or not version.strip():
            continue
        manifest = versions / version.strip() / "manifest.json"
        if not manifest.is_file():
            continue
        try:
            bundle = load(manifest)
        except (OSError, ValueError):
            continue
        if not isinstance(bundle, dict):
            continue
        indexed = entry.get("perf_index")
        stated = bundle.get("perf_index")
        if isinstance(indexed, bool) or isinstance(stated, bool):
            continue
        if not isinstance(indexed, (int, float)) or not isinstance(stated, (int, float)):
            continue
        if abs(float(indexed) - float(stated)) > 1e-12:
            bad.append(
                f"versions/index.json quotes {version.strip()} at perf_index "
                f"{indexed}, but its manifest states {stated}"
            )
    return bad


def _version_bundle_is_an_accepted_round_unbound(root) -> list[str]:
    """A version snapshot exists only for a round the ledger accepted.

    ``benchmarks/results/versions/vNNN/`` is cut from an accepted cycle: the
    version number in ``PERF_TREND.md``, the cumulative factor and the dashboard's
    release list all rest on that.  The bundle's manifest states ``decision`` and
    the ledger row it names states the same field, and nothing compared either of
    them with ``accepted`` -- so a snapshot could be cut from a round that was
    rejected (or from a round whose row was later found to be), and the release
    history would carry a version no gate ever blessed.  Measured: 11 bundles
    exist, all 11 manifests state ``accepted``, and all 11 ledger rows they name
    are accepted.

    Not judged: a bundle without a manifest, a manifest without a ``decision`` or
    without a ``run_id``, and a bundle whose row is missing -- the bundle-shape
    arms report the first, and a row the archive does not have is not a decision
    this arm can read.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    ledger = Path(root) / "benchmarks" / "ledger"
    for path in sorted(versions.glob("v*")):
        if not path.is_dir():
            continue
        manifest = path / "manifest.json"
        if not manifest.is_file():
            continue
        try:
            bundle = load(manifest)
        except (OSError, ValueError):
            continue
        if not isinstance(bundle, dict):
            continue
        stated = bundle.get("decision")
        if isinstance(stated, str) and stated.strip() and stated.strip() != "accepted":
            bad.append(
                f"versions/{path.name}/manifest.json records decision {stated.strip()!r}: "
                f"a version snapshot is cut from an accepted round"
            )
        run = bundle.get("run_id")
        if not isinstance(run, str) or not run.strip():
            continue
        row_path = ledger / f"{run.strip()}.json"
        if not row_path.is_file():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        decision = row.get("decision")
        if decision == "accepted":
            continue
        if decision is None:
            continue
        bad.append(
            f"versions/{path.name} is cut from {run.strip()}, but the ledger row for "
            f"that round records decision {decision!r}, not 'accepted'"
        )
    return bad


def _version_index_echoes_manifest_run_unbound(root) -> list[str]:
    """The version index must name the same round its bundle's manifest names.

    ``index.json`` states each ``vNNN``'s ``run_id``; the bundle's own
    ``manifest.json`` states it again.  The index is what the trend page and the
    dashboard read to place a release on the timeline, and the manifest is what a
    reader who opens the snapshot reads -- nothing compared the two, so an entry
    could credit a version to one cycle while the bundle beside it describes
    another, and the timeline would place the release on the wrong round while
    both files read as well formed.  Measured: 11 versions are indexed, and in all
    11 the run id the index states is the run id the bundle's manifest states.

    Not judged: the numbers each side states about the measurement -- the version
    row arms read the perf index and the cumulative factor against the ledger --
    and an entry or manifest without a ``run_id``.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    index = versions / "index.json"
    if not index.is_file():
        return bad
    try:
        doc = load(index)
    except (OSError, ValueError):
        return bad
    if not isinstance(doc, dict):
        return bad
    entries = doc.get("versions")
    if not isinstance(entries, list):
        return bad
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        version = entry.get("version")
        if not isinstance(version, str) or not version.strip():
            continue
        manifest = versions / version.strip() / "manifest.json"
        if not manifest.is_file():
            continue
        try:
            bundle = load(manifest)
        except (OSError, ValueError):
            continue
        if not isinstance(bundle, dict):
            continue
        indexed = entry.get("run_id")
        stated = bundle.get("run_id")
        if not isinstance(indexed, str) or not isinstance(stated, str):
            continue
        if not indexed.strip() or not stated.strip():
            continue
        if indexed.strip() != stated.strip():
            bad.append(
                f"versions/index.json credits {version.strip()} to run "
                f"{indexed.strip()!r}, but its manifest states run {stated.strip()!r}"
            )
    return bad


def _version_index_names_live_bundles_unbound(root) -> list[str]:
    """Every version the index lists must name a bundle that is there.

    ``benchmarks/results/versions/index.json`` is the release ledger's own table of
    contents: it lists each ``vNNN`` with its run id, its cumulative factor and the
    count of bundles, and the trend page, the dashboard and the compare tool build
    their version list from it.  Nothing compared the table with the directory it
    describes, so an index could list a bundle that was never written, or carry a
    ``latest`` naming a version it does not list, and every reader would advertise
    a release the archive cannot show.  Measured: 11 versions are listed, all 11
    name an existing bundle, the count matches the list and ``latest`` names a
    listed version.

    Not judged: the numbers each entry states -- the version row arms read the run
    id and the cumulative factor against the ledger, and this arm reads only
    whether the bundle the index points at exists.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    index = versions / "index.json"
    if not index.is_file():
        return bad
    try:
        doc = load(index)
    except (OSError, ValueError):
        return bad
    if not isinstance(doc, dict):
        return bad
    entries = doc.get("versions")
    if not isinstance(entries, list):
        return bad
    listed: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        version = entry.get("version")
        if not isinstance(version, str) or not version.strip():
            continue
        named = version.strip()
        listed.append(named)
        if not (versions / named).is_dir():
            bad.append(
                f"versions/index.json lists {named}, but versions/{named}/ is not there"
            )
    latest = doc.get("latest")
    if isinstance(latest, str) and latest.strip() and listed and latest.strip() not in listed:
        bad.append(
            f"versions/index.json names latest {latest.strip()!r}, which is not one of "
            f"the versions it lists"
        )
    count = doc.get("count")
    if isinstance(count, int) and listed and count != len(listed):
        bad.append(
            f"versions/index.json states count {count} but lists {len(listed)} versions"
        )
    return bad


def _no_empty_round_directory_unbound(root) -> list[str]:
    """A directory the archive names as a round must hold something.

    ``benchmarks/results/gates/`` is addressed by directory name: the ledger's
    ``gate_artifact``, the dashboard links and the runbook all point at
    ``gates/<run>/``.  A directory that holds no file still enumerates as a round
    -- the dashboards walk the directory listing -- but says nothing about what
    happened in it, so a cycle can appear in the archive with no record at all and
    no arm that reads records ever sees it.  Measured: 1462 round directories
    exist and every one holds at least one file.

    Not judged: what the files are -- the verdict, kind and stamp arms read their
    contents, and this arm asks only whether the round left anything behind.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.iterdir()):
        if not path.is_dir():
            continue
        try:
            names = list(path.iterdir())
        except OSError:
            continue
        if not names:
            bad.append(
                f"gates/{path.name}: the archive names this round but the directory "
                f"holds no record at all"
            )
    return bad


def _version_baseline_is_the_sha_its_gate_measured_unbound(root) -> list[str]:
    """A bundle's baseline must be the commit the round's gate measured against.

    ``versions/vNNN/manifest.json`` states ``baseline_sha`` -- the tree every
    "before" reading in the bundle was taken on -- and the round's
    ``gates/<run>/comparison.json`` names the baseline worktree it actually
    measured.  The arms that read the bundle's baseline check that git can reach
    it from the candidate and that the index quotes it; the arm that reads the
    gate's baseline checks the candidate contains it.  None ties the two records
    together, so a snapshot could state a baseline commit other than the one its
    own gate divided by, and the bundle's quotients would describe a pair of
    trees the round never compared.  A round whose comparison artifact is not
    archived states no measured baseline this archive can read, so it is out of
    scope.  Measured: 4 bundles whose round archived a comparison, every
    baseline the sha its gate names.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not versions.is_dir() or not gates.is_dir():
        return bad
    for path in sorted(versions.glob("v*/manifest.json")):
        try:
            manifest = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict) or not manifest:
            continue
        bundle = path.parent.name
        run = manifest.get("run_id")
        stated = manifest.get("baseline_sha")
        if not isinstance(run, str) or not run:
            continue
        if not isinstance(stated, str) or not stated:
            continue
        comparison = gates / run / "comparison.json"
        if not comparison.is_file():
            continue
        try:
            record = load(comparison)
        except (OSError, ValueError):
            continue
        baseline = record.get("baseline") if isinstance(record, dict) else None
        measured = baseline.get("sha") if isinstance(baseline, dict) else None
        if not isinstance(measured, str) or not measured:
            continue
        if measured.startswith(stated) or stated.startswith(measured):
            continue
        bad.append(
            f"versions/{bundle}/manifest.json divides by baseline {stated!r}, but "
            f"its gate measured against {measured!r}"
        )
    return bad


def _gate_round_count_is_its_own_round_records_unbound(root) -> list[str]:
    """A gate that says it ran four rounds must archive four numbered rounds.

    ``comparison.json`` states the schedule it planned in ``config.rounds`` and
    separately archives one record per round actually run in ``rounds``.  The
    arms that read round records read the count they find, their case ratios and
    their design; nothing compared that count with the number the run declared,
    so a gate could plan four rounds, archive two, and still be summarized as a
    four-round sample -- the median would then stand on half the evidence the
    artifact claims, and the four-round MDE it is quoted against would not hold.
    The round numbers are read the same way: records numbered 1, 2, 4 name a
    missing round rather than a shorter run.

    Measured: 74 archived gates declare a numeric ``config.rounds`` and archive
    the same number of records, numbered 1..n without a gap.

    Not judged: a gate without a numeric declared count, without round records,
    with a non-integer round number, or with a record that is not a mapping.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        config = doc.get("config")
        declared = config.get("rounds") if isinstance(config, dict) else None
        if isinstance(declared, bool) or not isinstance(declared, int):
            continue
        rounds = doc.get("rounds")
        if not isinstance(rounds, list) or not rounds:
            continue
        if not all(isinstance(round_, dict) for round_ in rounds):
            continue
        numbers = [round_.get("round") for round_ in rounds]
        if not all(isinstance(n, int) and not isinstance(n, bool) for n in numbers):
            continue
        name = path.parent.name
        if len(rounds) != declared:
            bad.append(
                f"gates/{name}/comparison.json declares {declared} rounds but "
                f"archives {len(rounds)} round records"
            )
            continue
        if numbers != list(range(1, len(numbers) + 1)):
            bad.append(
                f"gates/{name}/comparison.json archives rounds numbered "
                f"{numbers}, not 1..{len(numbers)}"
            )
    return bad


def _gate_accuracy_verdict_is_recomputable_from_its_own_tokens_unbound(root) -> list[str]:
    """An accuracy artifact's verdict must be what its own token lists produce.

    ``accuracy.json`` publishes a verdict -- per-case ``exact`` and
    ``first_mismatch``, then the aggregate ``total``/``exact``/
    ``token_agreement``/``passed`` -- beside the two token lists each case was
    decided from.  Every arm that reads accuracy reads the published numbers: the
    ledger copy, the bundle's ``"12/12"`` string, the gate's embedded block.  None
    recomputes them from the tokens in the same file, so an artifact could report
    twelve matching cases while carrying a mismatch, or a ``token_agreement`` of
    1.0 over lists that differ, and all twelve downstream copies would agree with
    each other and with nothing measured.

    Measured: 132 archived accuracy artifacts (all ``mode: exact``) and their
    cases all recompute -- ``total`` is the case count, ``exact`` the number of
    matching cases, each case's flag is list equality, each ``first_mismatch``
    the first differing index, ``token_agreement`` the same-position matches over
    the expected token total, and ``passed`` is full agreement.

    Not judged: an artifact that is not a mapping, has no cases, a non-exact
    mode, a case that is not a mapping, token lists that are not lists of
    integers, or aggregate fields that are absent or not numeric.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/accuracy.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        if doc.get("mode") != "exact":
            continue
        cases = doc.get("cases")
        if not isinstance(cases, list) or not cases:
            continue
        name = f"gates/{path.parent.name}/accuracy.json"
        scoped = True
        matches = 0
        expected_total = 0
        agreed = 0
        rows: list[str] = []
        for case in cases:
            if not isinstance(case, dict):
                scoped = False
                break
            expected = case.get("expected_token_ids")
            actual = case.get("actual_token_ids")
            if not isinstance(expected, list) or not isinstance(actual, list):
                scoped = False
                break
            if not all(isinstance(t, int) and not isinstance(t, bool) for t in expected + actual):
                scoped = False
                break
            equal = expected == actual
            if equal:
                matches += 1
            expected_total += len(expected)
            agreed += sum(1 for a, b in zip(expected, actual) if a == b)
            first: int | None = None
            for index in range(min(len(expected), len(actual))):
                if expected[index] != actual[index]:
                    first = index
                    break
            if first is None and len(expected) != len(actual):
                first = min(len(expected), len(actual))
            if case.get("exact") is not equal:
                rows.append(
                    f"case {case.get('id')!r} is marked exact={case.get('exact')!r} "
                    f"but its token lists {'agree' if equal else 'differ'}"
                )
            if case.get("first_mismatch") != first:
                rows.append(
                    f"case {case.get('id')!r} states first_mismatch="
                    f"{case.get('first_mismatch')!r} but its tokens first differ at {first!r}"
                )
        if not scoped:
            continue
        total = doc.get("total")
        exact = doc.get("exact")
        agreement = doc.get("token_agreement")
        passed = doc.get("passed")
        if isinstance(total, int) and not isinstance(total, bool) and total != len(cases):
            rows.append(f"total is {total} for {len(cases)} cases")
        if isinstance(exact, int) and not isinstance(exact, bool) and exact != matches:
            rows.append(f"exact is {exact} for {matches} matching cases")
        if isinstance(agreement, (int, float)) and not isinstance(agreement, bool):
            computed = agreed / expected_total if expected_total else None
            if computed is None or abs(float(agreement) - computed) > 1e-9:
                rows.append(
                    f"token_agreement is {float(agreement):.6f} for {agreed}/"
                    f"{expected_total} agreeing tokens"
                )
        if isinstance(passed, bool):
            full = matches == len(cases)
            if passed is not full:
                rows.append(
                    f"passed is {passed} for {matches} of {len(cases)} matching cases"
                )
        if rows:
            bad.append(f"{name}: " + "; ".join(rows))
    return bad


def _gate_accuracy_cases_are_the_golden_sets_own_unbound(root) -> list[str]:
    """An accuracy run must score the questions the golden set holds.

    ``accuracy.json`` carries, per case, the prompt and the ``expected_token_ids``
    it was scored against.  Now that the verdict is recomputed from those token
    lists, the token lists themselves are the ground truth -- and nothing ties
    them to ``benchmarks/golden/golden.json``, the archived set every release is
    supposed to measure.  An artifact could rewrite a case's expected tokens to
    the ones its engine actually produced, and every recompute would still pass:
    twelve of twelve, over answers it wrote itself.

    Measured: 132 archived accuracy artifacts carry twelve cases each, in the
    golden file's order, and every id, prompt and expected token list is the
    golden set's own.  The ``prompt_token_ids`` the runs carry are not compared:
    every one of the 132 differs from the file's, so that list is something the
    run derives, not something the golden set states.

    Not judged: an artifact that is not a mapping, has no cases, a case that is
    not a mapping, or a case naming an id the golden set does not hold.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    golden = Path(root) / "benchmarks" / "golden" / "golden.json"
    if not gates.is_dir() or not golden.is_file():
        return bad
    try:
        archive = load(golden)
    except (OSError, ValueError):
        return bad
    wanted = archive.get("accuracy_cases") if isinstance(archive, dict) else None
    if not isinstance(wanted, list) or not wanted:
        return bad
    by_id = {}
    for entry in wanted:
        if isinstance(entry, dict) and isinstance(entry.get("id"), str):
            by_id[entry["id"]] = entry
    if not by_id:
        return bad
    for path in sorted(gates.glob("*/accuracy.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        cases = doc.get("cases")
        if not isinstance(cases, list) or not cases:
            continue
        rows: list[str] = []
        for case in cases:
            if not isinstance(case, dict):
                rows = []
                break
            cid = case.get("id")
            entry = by_id.get(cid) if isinstance(cid, str) else None
            if not isinstance(entry, dict):
                rows = []
                break
            for field in ("prompt", "expected_token_ids"):
                if field not in entry:
                    continue
                if case.get(field) != entry[field]:
                    rows.append(f"case {cid!r} carries a {field} the golden set does not hold")
        if rows:
            bad.append(f"gates/{path.parent.name}/accuracy.json: " + "; ".join(rows))
    return bad


def _gate_embedded_accuracy_cases_are_the_archived_ones_unbound(root) -> list[str]:
    """The case list a gate embeds must be the one the run archived.

    ``comparison.json`` embeds the accuracy block it judged from, including the
    per-case prompts and token lists, and the same run writes the full artifact to
    ``accuracy.json`` beside it.  The arm that ties those two files compares the
    eight scalar verdict fields -- mode, counts, agreement, pass, model and golden
    digests -- and never reads the case list, so the block can carry a case list
    the archived run does not hold while every scalar still agrees: the release
    quotes the embedded copy, and the copy is not what was measured.

    Measured: 72 archived gates embed a case list and archive the same run's
    ``accuracy.json``, and the two lists are equal case for case (the two gates
    with no standalone artifact are out of scope).

    Not judged: a gate whose accuracy block is not an object or embeds no cases,
    a run with no ``accuracy.json``, no archived cases, or an artifact that is not
    a mapping.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        block = doc.get("accuracy")
        embedded = block.get("cases") if isinstance(block, dict) else None
        if not isinstance(embedded, list) or not embedded:
            continue
        sibling = path.parent / "accuracy.json"
        if not sibling.is_file():
            continue
        try:
            archived = load(sibling)
        except (OSError, ValueError):
            continue
        cases = archived.get("cases") if isinstance(archived, dict) else None
        if not isinstance(cases, list) or not cases:
            continue
        if embedded == cases:
            continue
        name = path.parent.name
        if len(embedded) != len(cases):
            bad.append(
                f"gates/{name}/comparison.json embeds {len(embedded)} accuracy "
                f"cases, but accuracy.json archives {len(cases)}"
            )
            continue
        differing = []
        for left, right in zip(embedded, cases):
            if not isinstance(left, dict) or not isinstance(right, dict):
                continue
            fields = sorted(
                key
                for key in set(left) | set(right)
                if left.get(key) != right.get(key)
            )
            if fields:
                differing.append(f"{left.get('id')!r} ({', '.join(fields)})")
        if differing:
            bad.append(
                f"gates/{name}/comparison.json embeds accuracy cases that differ "
                f"from accuracy.json: " + "; ".join(differing)
            )
    return bad


GATE_CASE_RATIOS = (
    ("ratio_tok_s", "primary_tok_s", False),
    ("ratio_ttft_base_over_candidate", "ttft_p50_ms", True),
)


def _gate_case_ratio_is_the_quotient_beside_it_unbound(root) -> list[str]:
    """A case ratio must be the quotient of the two numbers it sits between.

    ``comparison.json``'s ``metrics`` block keeps, per case, a ``baseline``
    reading, a ``candidate`` reading and the ratio between them: throughput
    divides candidate by baseline, the prefill ratio divides baseline TTFT by
    candidate TTFT.  The arms that read these ratios feed them to the geometric
    mean and to the bundle's table; nothing divided the two numbers beside a ratio
    to see whether that is what it is, so a case could publish a ratio its own two
    readings do not produce -- and a single inflated ratio lifts the round factor
    and the headline index with it, while the readings that were supposed to
    defend it sit right there, unread and unchanged.

    Measured: 74 archived gates keep 222 (case, ratio) pairs with both readings
    numeric, and every ratio is the quotient beside it to floating-point exactness.

    Not judged: a ratio that is absent or not a real number, and either reading
    that is absent, not a real number, or zero -- a quotient with no denominator
    states nothing.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        metrics = doc.get("metrics")
        if not isinstance(metrics, dict):
            continue
        rows: list[str] = []
        for case, block in sorted(metrics.items()):
            if not isinstance(block, dict):
                continue
            baseline = block.get("baseline")
            candidate = block.get("candidate")
            if not isinstance(baseline, dict) or not isinstance(candidate, dict):
                continue
            for ratio_field, reading, inverted in GATE_CASE_RATIOS:
                ratio = block.get(ratio_field)
                if isinstance(ratio, bool) or not isinstance(ratio, (int, float)):
                    continue
                before = baseline.get(reading)
                after = candidate.get(reading)
                if isinstance(before, bool) or not isinstance(before, (int, float)):
                    continue
                if isinstance(after, bool) or not isinstance(after, (int, float)):
                    continue
                if not before or not after:
                    continue
                want = (float(before) / float(after)) if inverted else (
                    float(after) / float(before)
                )
                if math.isclose(float(ratio), want, rel_tol=1e-9, abs_tol=1e-12):
                    continue
                rows.append(
                    f"{case}.{ratio_field} is {float(ratio):.9f} for "
                    f"{float(before):.6f}/{float(after):.6f} = {want:.9f}"
                )
        if rows:
            bad.append(f"gates/{path.parent.name}/comparison.json: " + "; ".join(rows))
    return bad


def _gate_accuracy_sidecar_names_its_own_candidate_unbound(root) -> list[str]:
    """The archived accuracy run must be the one the gate's perf block timed.

    Every gate writes two files: ``comparison.json``, whose ``candidate`` block
    names the tree that was timed, and a standalone ``accuracy.json`` recording
    the run that certified the output.  ``_gate_commit_identity_unbound`` compares
    the copy embedded in ``comparison.json``; the standalone file -- the one the
    accuracy archive is rebuilt from -- was never read against the gate, so it can
    name a different repo, branch, or checkpoint and every arm stays green while
    the gate's 12/12 describes another tree's output.

    Read four pairs: ``repo``, ``git_branch``, the checkpoint ``model`` and its
    ``model_sha256``.  The commit is read only when the sidecar claims a clean
    tree (``git_dirty is False``); a dirty run's HEAD is not the tree that was
    measured, and 35 archived sidecars honestly record that state.

    Measured: 72 gates carry both files, all 72 agree on the four pairs, and 37
    of them claim a clean tree with a commit equal to ``candidate.sha``.

    Not judged: a gate without a sidecar, a sidecar that is not an object, a
    missing or non-string value on either side, and a dirty sidecar's commit --
    silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    pairs = (
        ("repo", "repo", "the repo it ran in"),
        ("git_branch", "branch", "the branch it ran on"),
    )
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        candidate = doc.get("candidate")
        if not isinstance(candidate, dict):
            continue
        sidecar = path.parent / "accuracy.json"
        if not sidecar.is_file():
            continue
        accuracy = load(sidecar)
        if not isinstance(accuracy, dict):
            continue
        name = f"gates/{path.parent.name}/accuracy.json"
        for field, cand_field, label in pairs:
            mine = accuracy.get(field)
            theirs = candidate.get(cand_field)
            if isinstance(mine, str) and isinstance(theirs, str) and mine != theirs:
                bad.append(
                    f"{name}: it names {label} as {mine}, but the gate timed "
                    f"{theirs}"
                )
        if accuracy.get("git_dirty") is False:
            mine = accuracy.get("git_commit")
            theirs = candidate.get("sha")
            if isinstance(mine, str) and isinstance(theirs, str) and mine != theirs:
                bad.append(
                    f"{name}: it claims a clean tree at commit {mine}, but the "
                    f"gate timed commit {theirs}"
                )
        for field, gate_field, label in (
            ("model", "model", "the checkpoint"),
            ("model_sha256", "model_sha256", "the checkpoint digest"),
        ):
            mine = accuracy.get(field)
            theirs = doc.get(gate_field)
            if isinstance(mine, str) and isinstance(theirs, str) and mine != theirs:
                bad.append(
                    f"{name}: it names {label} as {mine}, but the gate records "
                    f"{theirs}"
                )
    return bad


#: The outcome words pytest prints on its summary line, folded to the field name
#: the records use.  ``error``/``errors`` are one outcome; pytest prints
#: ``N errors`` for a collection failure and nothing for zero.
PYTEST_RAW_OUTCOMES = {
    "passed": "passed",
    "failed": "failed",
    "error": "errors",
    "errors": "errors",
    "skipped": "skipped",
    "xfailed": "xfailed",
    "xpassed": "xpassed",
    "deselected": "deselected",
}


def _pytest_raw_summary_is_the_counts_it_records_unbound(root) -> list[str]:
    """A pytest record's quoted summary must be the counts it files beside it.

    Nearly every gate archive keeps its pytest evidence as a ``pytest.json`` that
    states the counts twice: once as the trailing line pytest printed (``raw``,
    ``"4489 passed, 2 failed, 1 warning in 380.69s"``) and once as the ``passed`` /
    ``failed`` / ``errors`` / ``skipped`` fields the gate clauses read.  The arms
    that judge those fields read only the numbers; nothing read the sentence the
    numbers are supposed to summarize, so a record can quote a green run above a
    ``failed: 0`` field and both halves keep passing every arm -- the quote is what
    a reader checks first.

    Read both directions over the outcomes pytest names: an outcome the record
    states must appear in the quote at the same count (absent from the quote means
    zero), and a quote that reports failures or errors must be stated by the
    record, so a run cannot hide one behind a silent field.

    Measured: 1049 archived records quote a run summary; every stated outcome
    agrees with its quote (1049 passed, 1027 failed, 529 errors, 577 skipped, 74
    xfailed, 1 xpassed), and no quote reports a failure the record does not state.

    Not judged: a record with no ``raw``, a quote with no outcome words at all (the
    collection-only line ``"4489 tests collected"`` is not a run), an outcome the
    record leaves non-numeric, and the warning tail, which no field records.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    #: A quote that names a failure must be filed, not absorbed.  Everything else
    #: is judged only when the record states it.
    must_state = ("failed", "errors")
    for path in sorted(gates.glob("*/pytest.json")):
        record = load(path)
        if not isinstance(record, dict):
            continue
        raw = record.get("raw")
        if not isinstance(raw, str):
            continue
        quoted: dict[str, int] = {}
        for count, word in re.findall(
                r"(\d+)\s+(passed|failed|errors?|skipped|xfailed|xpassed|deselected)\b",
                raw):
            field = PYTEST_RAW_OUTCOMES.get(word)
            if field is None:
                continue
            quoted[field] = max(quoted.get(field, 0), int(count))
        if not quoted:
            continue
        name = f"gates/{path.parent.name}/pytest.json"
        for field in sorted(set(quoted) | set(PYTEST_RAW_OUTCOMES.values())):
            stated = record.get(field)
            if isinstance(stated, bool) or not isinstance(stated, (int, float)):
                stated = None
            counted = quoted.get(field)
            if stated is not None:
                if counted is None and int(stated) != 0:
                    bad.append(
                        f"{name}: it files {field}={int(stated)} but the summary it "
                        f"quotes never names one"
                    )
                elif counted is not None and int(stated) != counted:
                    bad.append(
                        f"{name}: it files {field}={int(stated)} but the summary it "
                        f"quotes says {counted}"
                    )
            elif field in must_state and counted:
                bad.append(
                    f"{name}: the summary it quotes reports {counted} {field}, "
                    f"which the record does not state"
                )
    return bad


def _timing_proof_is_filed_under_the_round_it_names_unbound(root) -> list[str]:
    """A timing proof must name the round whose directory holds it.

    ``timed_path_proof.json`` is the document a reader opens to learn whether a
    round moved the timed path, and it stamps the round it speaks for as
    ``run_id`` or ``cycle``.  The only arm that reads the file looks at its
    ``b8_tok_s``; nothing compared the stamp with the directory the file sits in,
    so a proof can be filed under one round while its note, its claims and its B8
    provenance describe another -- and the gate archive is the only place that
    provenance lives.

    Read one fact: whichever of the two spellings the proof states must be the
    directory name.  Measured: 95 archived proofs state one of them and all 95
    name their own directory (no proof states both).

    Not judged: a proof that states neither spelling, a stamp that is empty or
    not a string, and a file that is not an object -- silence is not a claim.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/timed_path_proof.json")):
        proof = load(path)
        if not isinstance(proof, dict):
            continue
        filed_as = path.parent.name
        for field in ("run_id", "cycle"):
            stated = proof.get(field)
            if not isinstance(stated, str) or not stated.strip():
                continue
            if stated.strip() != filed_as:
                bad.append(
                    f"gates/{filed_as}/timed_path_proof.json: it states "
                    f"{field}={stated.strip()}, but it is filed under {filed_as}"
                )
    return bad


def _verdict_pytest_pointer_is_the_record_beside_it_unbound(root) -> list[str]:
    """The pytest evidence a verdict points at must be the record beside it.

    ``no_gate.json`` and ``gate.json`` both carry a ``test_suite`` block whose
    ``artifact`` field is the pointer a reader follows to the pytest evidence --
    the counts, the slice and the publish stamp all live behind it.  Nothing
    resolved that pointer: the arms that read the suite read the sibling
    ``pytest.json`` because it happens to sit there, so a verdict could point at
    another round's record (or at a file it does not hold) and still be judged
    against the right one.

    Resolve the named path against the repo root, accepting the three forms the
    archive actually writes (the full repo-relative path, ``gates/<run>/pytest.json``,
    and the bare ``pytest.json`` beside the verdict) and requiring the file to
    exist.  Measured: 1191 verdicts state a pointer, every one resolves to its own
    directory's ``pytest.json``, and every one of those files is held.

    Not judged: a verdict with no ``test_suite`` block, no ``artifact`` string, an
    empty pointer, or a document that is not an object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(list(gates.glob("*/no_gate.json"))
                       + list(gates.glob("*/gate.json"))):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        suite = doc.get("test_suite")
        if not isinstance(suite, dict):
            continue
        stated = suite.get("artifact")
        if not isinstance(stated, str) or not stated.strip():
            continue
        filed_as = path.parent.name
        want = f"benchmarks/results/gates/{filed_as}/pytest.json"
        parts = [part for part in stated.strip().replace("\\", "/").split("/")
                 if part not in ("", ".")]
        resolved = "/".join(parts)
        accepted = (resolved == want
                    or resolved == f"gates/{filed_as}/pytest.json"
                    or resolved == "pytest.json")
        if not accepted:
            bad.append(
                f"gates/{filed_as}/{path.name}: its test_suite points at "
                f"{stated.strip()}, which is not the record beside it"
            )
        elif not (path.parent / "pytest.json").is_file():
            bad.append(
                f"gates/{filed_as}/{path.name}: it points at its pytest record, "
                f"which the archive does not hold"
            )
    return bad


def _raw_sample_throughput_is_its_own_tokens_over_wall_unbound(root) -> list[str]:
    """A raw sample's throughput must be its own tokens over its own wall time.

    ``gates/<run>/raw.json`` is the per-sample record the gate writes before any
    median: for each side and case it keeps one object per repetition, carrying
    ``out_tokens``, ``wall_s``, ``out_tok_s`` and the end-to-end latency.  The
    arms that read this archive start from the medians in ``comparison.json``; no
    arm divided a sample's own tokens by its own wall time, so a sample can state
    a throughput its two other fields do not produce and every median built on it
    still reads as measured.

    Read two identities per sample: ``out_tok_s`` is exactly
    ``out_tokens / wall_s``, and ``e2e_p50_ms`` is ``wall_s * 1000`` to within one
    part in a thousand (the observed spread is 2.9e-5, the latency fields being
    carried through a millisecond rounding).

    Measured: 3360 samples across 70 archived ``raw.json`` files state all four
    fields; every throughput divides exactly and every latency matches.

    Not judged: a file or side that is not an object, a case whose samples are not
    a list, a sample that is not an object, and a sample missing any of the fields
    or stating one as a non-number -- silence is not arithmetic.  A zero wall time
    is not judged either: it has no quotient.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/raw.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        for side in ("baseline", "candidate"):
            cases = doc.get(side)
            if not isinstance(cases, dict):
                continue
            for case in sorted(cases):
                samples = cases[case]
                if not isinstance(samples, list):
                    continue
                for index, sample in enumerate(samples):
                    if not isinstance(sample, dict):
                        continue
                    tokens = sample.get("out_tokens")
                    wall = sample.get("wall_s")
                    rate = sample.get("out_tok_s")
                    e2e = sample.get("e2e_p50_ms")
                    where = (f"gates/{path.parent.name}/raw.json: {side}.{case}"
                             f"[{index}]")
                    if (isinstance(tokens, (int, float))
                            and not isinstance(tokens, bool)
                            and isinstance(wall, (int, float))
                            and not isinstance(wall, bool) and wall > 0
                            and isinstance(rate, (int, float))
                            and not isinstance(rate, bool)):
                        want = tokens / wall
                        if not math.isclose(rate, want, rel_tol=1e-9, abs_tol=0.0):
                            bad.append(f"{where} states out_tok_s={rate!r} for "
                                       f"{tokens}/{wall} = {want!r}")
                    if (isinstance(wall, (int, float)) and not isinstance(wall, bool)
                            and wall > 0 and isinstance(e2e, (int, float))
                            and not isinstance(e2e, bool) and e2e > 0):
                        want = wall * 1000.0
                        if not math.isclose(e2e, want, rel_tol=1e-3, abs_tol=0.0):
                            bad.append(f"{where} states e2e_p50_ms={e2e!r} for a "
                                       f"wall time of {wall!r}s = {want!r}")
    return bad


def _gate_ttft_is_the_middle_of_the_archived_samples_unbound(root) -> list[str]:
    """A gate's published ttft must be the middle of the samples it archived.

    ``comparison.json`` publishes one ``ttft_p50_ms`` and one ``ttft_cv`` per
    case and side, and the same round archives the per-repetition record beside
    it as ``raw.json``, one object per repetition carrying that repetition's own
    ``ttft_p50_ms``.  ``_ttft_summary_unbound`` re-derives the pair from the value
    list a *ledger* row carries, and no arm puts the gate's published pair
    against the samples the gate itself filed: the archive can name a median of
    12 ms over repetitions whose middle is 30 ms, or a spread of 0.01 over a
    list that scatters by 10%, and every field reads fine alone.

    The median is the middle value of the sorted list (the mean of the two
    middle values for an even count) and the CV is the population standard
    deviation over the mean, which is how the harness defines it -- both read
    against the numbers the gate already printed, not against a definition
    chosen here.

    Measured: 70 archived gates carry both files, and all 420 case-side pairs
    (3360 repetitions, 3 cases) state a median equal to the middle of their own
    samples and a CV equal to their own spread, deviation exactly zero.

    Not judged: a gate without ``raw.json``, a side or case the raw record does
    not hold, an empty sample list, a sample that is not an object, a value that
    is not a number, a missing published summary, and a mean of zero (no CV).
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        metrics = doc.get("metrics")
        if not isinstance(metrics, dict):
            continue
        raw_path = path.parent / "raw.json"
        if not raw_path.is_file():
            continue
        raw = load(raw_path)
        if not isinstance(raw, dict):
            continue
        name = f"gates/{path.parent.name}"
        for case in sorted(metrics):
            block = metrics[case]
            if not isinstance(block, dict):
                continue
            for side in ("baseline", "candidate"):
                stat = block.get(side)
                samples = raw.get(side)
                samples = samples.get(case) if isinstance(samples, dict) else None
                if not isinstance(stat, dict) or not isinstance(samples, list) or not samples:
                    continue
                values = [
                    sample.get("ttft_p50_ms")
                    for sample in samples
                    if isinstance(sample, dict)
                ]
                if len(values) != len(samples) or not all(
                    isinstance(value, (int, float)) and not isinstance(value, bool)
                    for value in values
                ):
                    continue
                ordered = sorted(float(value) for value in values)
                middle = len(ordered) // 2
                if len(ordered) % 2:
                    median = ordered[middle]
                else:
                    median = (ordered[middle - 1] + ordered[middle]) / 2.0
                p50 = stat.get("ttft_p50_ms")
                if isinstance(p50, (int, float)) and not isinstance(p50, bool):
                    if abs(median - p50) > 1e-9 * max(1.0, abs(p50)):
                        bad.append(
                            f"{name} {case}.{side}: it publishes ttft_p50_ms {p50} "
                            f"over {len(ordered)} samples whose middle is {median}"
                        )
                cv = stat.get("ttft_cv")
                if not isinstance(cv, (int, float)) or isinstance(cv, bool):
                    continue
                mean = sum(ordered) / len(ordered)
                if mean == 0:
                    continue
                spread = math.sqrt(
                    sum((value - mean) ** 2 for value in ordered) / len(ordered)
                )
                recomputed = spread / mean
                if abs(recomputed - cv) > 1e-9 * max(1.0, abs(cv)):
                    bad.append(
                        f"{name} {case}.{side}: it publishes ttft_cv {cv} over "
                        f"{len(ordered)} samples that spread {recomputed}"
                    )
    return bad


def _gate_out_tok_s_is_the_middle_of_the_archived_samples_unbound(root) -> list[str]:
    """A gate's published sample throughput must be the middle of its samples.

    ``comparison.json`` publishes three throughput numbers per case and side:
    ``primary_tok_s`` (the headline the gate ratio is built from),
    ``primary_tok_s_values`` (the series behind it) and ``out_tok_s``, the
    per-repetition rate summarized over the ``samples`` it names.  The same round
    files ``raw.json`` with one object per repetition carrying that repetition's
    own ``out_tok_s``.  ``_gate_ttft_is_the_middle_of_the_archived_samples_unbound``
    reads the latency pair against those samples and no arm reads the throughput
    pair at all: a gate can publish ``out_tok_s`` 34.6 over repetitions whose
    middle is 30, or name ``samples: 8`` over six filed repetitions, and every
    field reads fine alone.

    The median is the middle value of the sorted list (the mean of the two middle
    values for an even count).  Read exactly, because both sides are written by
    the same summarizer -- a tolerance here would only hide a re-typed number.

    Measured: 70 archived gates carry both files, and all 420 case-side pairs
    state a median equal to the middle of their own samples (deviation exactly
    zero) and a ``samples`` count equal to the list length (8 each).

    Not judged: a gate without ``raw.json``, a side or case the raw record does
    not hold, an empty sample list, a sample that is not an object, a value that
    is not a number, and a missing or non-numeric published field.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        metrics = doc.get("metrics")
        if not isinstance(metrics, dict):
            continue
        raw_path = path.parent / "raw.json"
        if not raw_path.is_file():
            continue
        raw = load(raw_path)
        if not isinstance(raw, dict):
            continue
        name = f"gates/{path.parent.name}"
        for case in sorted(metrics):
            block = metrics[case]
            if not isinstance(block, dict):
                continue
            for side in ("baseline", "candidate"):
                stat = block.get(side)
                held = raw.get(side)
                samples = held.get(case) if isinstance(held, dict) else None
                if not isinstance(stat, dict) or not isinstance(samples, list) or not samples:
                    continue
                values = []
                for sample in samples:
                    if not isinstance(sample, dict):
                        values = []
                        break
                    rate = sample.get("out_tok_s")
                    if not isinstance(rate, (int, float)) or isinstance(rate, bool):
                        values = []
                        break
                    values.append(float(rate))
                if not values:
                    continue
                recorded = stat.get("samples")
                if isinstance(recorded, int) and not isinstance(recorded, bool):
                    if recorded != len(values):
                        bad.append(
                            f"{name} {case}.{side}: it publishes samples={recorded} "
                            f"over {len(values)} archived repetitions"
                        )
                published = stat.get("out_tok_s")
                if not isinstance(published, (int, float)) or isinstance(published, bool):
                    continue
                ordered = sorted(values)
                middle = len(ordered) // 2
                if len(ordered) % 2:
                    median = ordered[middle]
                else:
                    median = (ordered[middle - 1] + ordered[middle]) / 2.0
                if abs(median - published) > 1e-9 * max(1.0, abs(published)):
                    bad.append(
                        f"{name} {case}.{side}: it publishes out_tok_s {published} "
                        f"over {len(ordered)} samples whose middle is {median}"
                    )
    return bad


def _gate_primary_tok_s_is_the_middle_of_its_own_series_unbound(root) -> list[str]:
    """A gate's headline throughput must be the middle of the series it prints.

    Each ``comparison.json`` case block publishes ``primary_tok_s`` -- the number
    the three case ratios and the round factor are built from -- beside
    ``primary_tok_s_values``, the per-repetition series it summarizes, its
    ``samples`` count and its ``primary_tok_s_cv``.  ``_metric_spread_unbound``
    recomputes the count and the CV from a *ledger* row's copy and says outright
    that it does not compare the primary value ("read off the run set, not
    averaged"); no arm reads the gate's own block at all.  The archive the release
    quotes can therefore print a headline 79.2 over repetitions whose middle is
    30, or a CV of 0.01 over a series that scatters by 10%, and every field reads
    fine alone.

    The median is the middle value of the sorted list (the mean of the two middle
    values for an even count); the CV is population standard deviation over the
    mean, which is how the harness defines it.  Both are read against the numbers
    the gate already printed, not against a definition chosen here.

    Measured: 74 archived gates publish a series with all four fields, and all
    444 case-side pairs state a headline equal to their own series' middle
    (deviation exactly zero) and a CV equal to its own spread (largest relative
    difference 4.7e-16).

    Not judged: a gate without a series, a series holding anything but numbers, a
    missing or non-numeric published field, and a mean of zero (no CV).
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        metrics = doc.get("metrics")
        if not isinstance(metrics, dict):
            continue
        name = f"gates/{path.parent.name}"
        for case in sorted(metrics):
            block = metrics[case]
            if not isinstance(block, dict):
                continue
            for side in ("baseline", "candidate"):
                stat = block.get(side)
                if not isinstance(stat, dict):
                    continue
                values = stat.get("primary_tok_s_values")
                if (
                    not isinstance(values, list)
                    or not values
                    or not all(
                        isinstance(value, (int, float))
                        and not isinstance(value, bool)
                        for value in values
                    )
                ):
                    continue
                ordered = sorted(float(value) for value in values)
                middle = len(ordered) // 2
                if len(ordered) % 2:
                    median = ordered[middle]
                else:
                    median = (ordered[middle - 1] + ordered[middle]) / 2.0
                published = stat.get("primary_tok_s")
                if isinstance(published, (int, float)) and not isinstance(published, bool):
                    if abs(median - published) > 1e-9 * max(1.0, abs(published)):
                        bad.append(
                            f"{name} {case}.{side}: it publishes primary_tok_s "
                            f"{published} over {len(ordered)} values whose middle "
                            f"is {median}"
                        )
                samples = stat.get("samples")
                if isinstance(samples, int) and not isinstance(samples, bool):
                    if samples != len(ordered):
                        bad.append(
                            f"{name} {case}.{side}: it counts {samples} samples "
                            f"beside {len(ordered)} values"
                        )
                cv = stat.get("primary_tok_s_cv")
                if not isinstance(cv, (int, float)) or isinstance(cv, bool):
                    continue
                mean = sum(ordered) / len(ordered)
                if mean == 0:
                    continue
                spread = math.sqrt(
                    sum((value - mean) ** 2 for value in ordered) / len(ordered)
                )
                recomputed = spread / mean
                if abs(recomputed - cv) > 1e-9 * max(1.0, abs(cv)):
                    bad.append(
                        f"{name} {case}.{side}: it publishes primary_tok_s_cv {cv} "
                        f"over values that spread {recomputed}"
                    )
    return bad


def _gate_config_is_the_rows_config_unbound(root) -> list[str]:
    """A gate's config must be the config its ledger row files.

    ``benchmarks/results/gates/<run>/comparison.json`` states the contract it
    measured under in ``config``, and ``benchmarks/ledger/<run>.json`` states the
    same contract for the same round.  Every arm that reads either copy judges it
    against the engine's own constants -- four rounds, eight threads, prefix
    cache off, the 1.03 bar, the 0.08 spread, the three floors -- and one arm
    reads the gate's config against the command line that produced it.  None
    compared the two copies with each other, so a round could be filed in the
    ledger under a contract its own gate artifact never ran, and both copies
    would pass every constant check.

    Measured: 74 archived gates carry a config and every one has its ledger row;
    65 of those rows carry a config too (the nine that do not are the older
    schema, the same nine that predate ``min_perf_index``), and all 65 pairs are
    the same mapping -- key for key and value for value, no difference.

    Not judged: a comparison file whose config is absent or not a mapping, a
    missing or unreadable ledger row, and a row whose config is absent or not a
    mapping -- a missing copy is silence, not a disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        config = doc.get("config")
        if not isinstance(config, dict):
            continue
        row_path = ledger / f"{path.parent.name}.json"
        if not row_path.is_file():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        filed = row.get("config")
        if not isinstance(filed, dict):
            continue
        keys = sorted(set(config) | set(filed))
        drift = [key for key in keys if config.get(key) != filed.get(key)]
        if drift:
            detail = "; ".join(
                f"{key}: gate {json.dumps(config.get(key), sort_keys=True)} "
                f"over row {json.dumps(filed.get(key), sort_keys=True)}"
                for key in drift
            )
            bad.append(
                f"gates/{path.parent.name}/comparison.json records a config its "
                f"ledger row does not ({detail})"
            )
    return bad


def _gate_ttft_values_are_the_archived_series_unbound(root) -> list[str]:
    """A gate's printed ttft series must be the repetitions it archived.

    ``comparison.json`` prints ``ttft_values`` -- the time to first token of each
    repetition, in the order the repetitions ran -- beside the two summaries of
    it, and ``raw.json`` archives one object per repetition carrying that
    repetition's own ``ttft_p50_ms``.  The arm that reads the published median
    and spread against those samples reads only the two summary numbers; the arm
    that reads a ledger row's series checks that series against its own two
    summaries.  No arm compared the printed series with the archived one, so a
    gate could print a plausible sequence, a median that is its middle and a
    spread that is its scatter, while the repetitions it actually archived told
    a different story.

    Measured: 70 gates print 420 case-side series and archive all 420; every
    printed series is the archived one element for element, in order, no
    difference.  The other 24 printed series sit on sides or cases whose gate
    archives no per-repetition record, and are not judged.

    Not judged: a gate with no ``raw.json``, a side or case the raw record does
    not hold, an empty archived list, a sample that is not an object or lacks a
    numeric ``ttft_p50_ms``, and a printed value that is not a number -- silence
    is not disagreement.  A length difference is reported as such.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        metrics = doc.get("metrics")
        if not isinstance(metrics, dict):
            continue
        raw_path = path.parent / "raw.json"
        if not raw_path.is_file():
            continue
        try:
            raw = load(raw_path)
        except (OSError, ValueError):
            continue
        if not isinstance(raw, dict):
            continue
        name = f"gates/{path.parent.name}/comparison.json"
        for case in sorted(metrics):
            block = metrics[case]
            if not isinstance(block, dict):
                continue
            for side in ("baseline", "candidate"):
                stat = block.get(side)
                if not isinstance(stat, dict):
                    continue
                printed = stat.get("ttft_values")
                if (not isinstance(printed, list) or not printed
                        or not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                   for v in printed)):
                    continue
                side_raw = raw.get(side)
                if not isinstance(side_raw, dict):
                    continue
                samples = side_raw.get(case)
                if not isinstance(samples, list) or not samples:
                    continue
                archived: list[float] = []
                complete = True
                for sample in samples:
                    if not isinstance(sample, dict):
                        complete = False
                        break
                    value = sample.get("ttft_p50_ms")
                    if not isinstance(value, (int, float)) or isinstance(value, bool):
                        complete = False
                        break
                    archived.append(float(value))
                if not complete:
                    continue
                if len(printed) != len(archived):
                    bad.append(
                        f"{name} {case}.{side}: it prints {len(printed)} ttft value(s) "
                        f"over {len(archived)} archived repetition(s)"
                    )
                    continue
                drift = [
                    index for index, (left, right) in enumerate(zip(printed, archived))
                    if abs(float(left) - right) > 1e-9 * max(1.0, abs(right))
                ]
                if drift:
                    index = drift[0]
                    bad.append(
                        f"{name} {case}.{side}: repetition {index + 1} prints ttft "
                        f"{float(printed[index])} over the archived {archived[index]}"
                    )
    return bad


def _raw_sample_percentiles_are_ordered_unbound(root) -> list[str]:
    """A sample's 99th percentile may not sit below its own median.

    ``gates/<run>/raw.json`` keeps one object per repetition carrying a median
    and a 99th percentile for both the time to first token and the inter-token
    latency.  The arms that read this archive divide the sample's tokens by its
    wall time, match its end-to-end latency to that wall time, and take the
    middles of these series; none of them reads the two percentiles of a field
    against each other, so a sample can state a p99 below its own p50 -- a
    distribution that cannot exist -- and every number built on it still reads as
    measured.

    Read two orderings per sample: ``ttft_p99_ms`` at least ``ttft_p50_ms`` and
    ``itl_p99_ms`` at least ``itl_p50_ms``.  Equality is allowed: a constant
    series has one value for both.

    Measured: 3360 samples across 70 archived ``raw.json`` files state both
    pairs, and every pair is ordered -- no p99 below its median.

    Not judged: a file or side that is not an object, a case whose samples are not
    a list, a sample that is not an object, and any pair where a value is absent
    or not a number -- silence is not a contradiction.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    fields = ("ttft", "itl")
    for path in sorted(gates.glob("*/raw.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        for side in ("baseline", "candidate"):
            cases = doc.get(side)
            if not isinstance(cases, dict):
                continue
            for case in sorted(cases):
                samples = cases[case]
                if not isinstance(samples, list):
                    continue
                for index, sample in enumerate(samples):
                    if not isinstance(sample, dict):
                        continue
                    where = (f"gates/{path.parent.name}/raw.json: {side}.{case}"
                             f"[{index}]")
                    for field in fields:
                        middle = sample.get(f"{field}_p50_ms")
                        tail = sample.get(f"{field}_p99_ms")
                        if (isinstance(middle, (int, float))
                                and not isinstance(middle, bool)
                                and isinstance(tail, (int, float))
                                and not isinstance(tail, bool)
                                and tail < middle):
                            bad.append(
                                f"{where} states {field}_p99_ms={tail!r} below its "
                                f"own {field}_p50_ms={middle!r}"
                            )
    return bad


def _raw_sample_decode_rate_clears_its_end_to_end_rate_unbound(root) -> list[str]:
    """A sample's decode-only rate must not sit below its end-to-end rate.

    ``gates/<run>/raw.json`` keeps one object per repetition with two rates:
    ``out_tok_s``, the output tokens over the whole wall time the request took,
    and ``decode_tok_s``, the same tokens over the decode phase alone.  The
    decode phase is the wall time minus the time to the first token, so the
    second rate can be shorter but never shorter-of-work: a decode rate at or
    below the end-to-end rate claims that taking the prefill out of a request
    cost it throughput, which nothing else in the sample supports.  The arms
    that read this archive divide the tokens by the wall time and order the
    percentiles; none reads these two rates against each other.

    Read one ordering per sample: ``decode_tok_s`` at least ``out_tok_s``.
    Equality is allowed -- a sample too short for the prefill to matter can hold
    the same two numbers -- so only a decode rate strictly below the
    end-to-end rate is reported.

    Measured: 2240 samples across 70 archived ``raw.json`` files state both
    rates, and every one clears its own end-to-end rate; the narrowest margin is
    2.29 tok/s and the widest 56.2 tok/s.  The other 1120 samples state no
    decode rate at all -- a single-token case has no decode phase to divide --
    and are not judged.

    Not judged: a file or side that is not an object, a case whose samples are
    not a list, a sample that is not an object, and any sample where either rate
    is absent or not a number -- silence is not a contradiction.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/raw.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        for side in ("baseline", "candidate"):
            cases = doc.get(side)
            if not isinstance(cases, dict):
                continue
            for case in sorted(cases):
                samples = cases[case]
                if not isinstance(samples, list):
                    continue
                for index, sample in enumerate(samples):
                    if not isinstance(sample, dict):
                        continue
                    whole = sample.get("out_tok_s")
                    decode = sample.get("decode_tok_s")
                    if (isinstance(whole, (int, float))
                            and not isinstance(whole, bool)
                            and isinstance(decode, (int, float))
                            and not isinstance(decode, bool)
                            and decode < whole):
                        bad.append(
                            f"gates/{path.parent.name}/raw.json: {side}.{case}"
                            f"[{index}] states decode_tok_s={decode!r} below its "
                            f"own out_tok_s={whole!r}"
                        )
    return bad


def _gate_ttft_values_are_the_rows_series_unbound(root) -> list[str]:
    """The ttft series a ledger row files must be the one its gate printed.

    ``gates/<run>/comparison.json`` prints ``ttft_values`` per case and side --
    the time to first token of each repetition -- and ``ledger/<run>.json`` files
    the same series for the same round in ``metrics``.  The arm that reads the
    gate's series checks it against the repetitions the gate archived, and the
    arm that reads a row's series checks it against the row's own two summaries;
    neither compares the two copies with each other.  The row is what the boards
    and the trend page plot, the gate is what the round was certified on, so a
    round can be plotted from a series its own artifact never printed and both
    copies still pass every check that starts from one of them.

    Read one identity per case and side: the row's list is the gate's list,
    element for element and in order.  A length difference is reported as such.

    Measured: 74 archived gates file 444 case-side series and every row files
    the same numbers the gate printed -- no difference, and no row files a
    series its gate does not carry.

    Not judged: a gate or row with no ``metrics`` mapping, a case one side does
    not hold, a side that is not a mapping, and a series that is absent, empty,
    not a list, or holding anything but numbers -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        filed = doc.get("metrics")
        if not isinstance(filed, dict):
            continue
        row_path = ledger / f"{path.parent.name}.json"
        if not row_path.is_file():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        metrics = row.get("metrics")
        if not isinstance(metrics, dict):
            continue
        name = f"gates/{path.parent.name}/comparison.json"
        for case in sorted(filed):
            block = filed[case]
            row_block = metrics.get(case)
            if not isinstance(block, dict) or not isinstance(row_block, dict):
                continue
            for side in ("baseline", "candidate"):
                stat = block.get(side)
                filed_stat = row_block.get(side)
                if not isinstance(stat, dict) or not isinstance(filed_stat, dict):
                    continue
                printed = stat.get("ttft_values")
                archived = filed_stat.get("ttft_values")
                if (not isinstance(printed, list) or not printed
                        or not isinstance(archived, list) or not archived
                        or not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                   for v in printed + archived)):
                    continue
                if len(printed) != len(archived):
                    bad.append(
                        f"{name} {case}.{side}: it prints {len(printed)} ttft "
                        f"value(s) over the {len(archived)} its ledger row files"
                    )
                    continue
                drift = [
                    index for index, (left, right) in enumerate(zip(printed, archived))
                    if abs(float(left) - float(right)) > 1e-9 * max(1.0, abs(float(right)))
                ]
                if drift:
                    index = drift[0]
                    bad.append(
                        f"{name} {case}.{side}: repetition {index + 1} prints ttft "
                        f"{float(printed[index])} over the {float(archived[index])} "
                        f"its ledger row files"
                    )
    return bad


def _raw_sample_resource_readings_are_in_their_domain_unbound(root) -> list[str]:
    """A sample's resource readings must lie in the range they are measured in.

    ``gates/<run>/raw.json`` records two resource figures beside the timings:
    ``peak_rss_mb``, the resident memory the request peaked at in megabytes, and
    ``cpu_util``, the share of the machine's processor time the request used.
    No arm reads either of them.  Memory is a quantity the harness samples
    itself, so it is never zero for a process that has loaded a checkpoint; and
    utilization is a share of one machine, so it lies inside ``(0, 1]`` -- a
    sample claiming no resident memory, or a share above the whole machine,
    states a reading its own units cannot produce while every timing beside it
    still reads as measured.

    Measured: 3360 samples across 70 archived ``raw.json`` files state both
    figures; every peak is positive (the smallest is 4250.4 MB) and every share
    lies inside ``(0, 1]`` (the observed range is 0.246 to 0.751).

    Not judged: a file or side that is not an object, a case whose samples are
    not a list, a sample that is not an object, and any figure that is absent or
    not a number -- silence is not a reading.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/raw.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        for side in ("baseline", "candidate"):
            cases = doc.get(side)
            if not isinstance(cases, dict):
                continue
            for case in sorted(cases):
                samples = cases[case]
                if not isinstance(samples, list):
                    continue
                for index, sample in enumerate(samples):
                    if not isinstance(sample, dict):
                        continue
                    where = (f"gates/{path.parent.name}/raw.json: {side}.{case}"
                             f"[{index}]")
                    memory = sample.get("peak_rss_mb")
                    if (isinstance(memory, (int, float))
                            and not isinstance(memory, bool) and memory <= 0):
                        bad.append(f"{where} states peak_rss_mb={memory!r}")
                    share = sample.get("cpu_util")
                    if (isinstance(share, (int, float))
                            and not isinstance(share, bool)
                            and not 0.0 < share <= 1.0):
                        bad.append(f"{where} states cpu_util={share!r} outside (0, 1]")
    return bad


def _gate_metrics_cover_the_cases_it_was_configured_for_unbound(root) -> list[str]:
    """A gate must measure exactly the cases it says it was configured to run.

    ``gates/<run>/comparison.json`` records the gate it ran in ``config`` --
    including the ``cases`` it asked the harness for -- and then files one block
    per measured case in ``metrics``.  The arm that reads ``config`` checks the
    case list against the engine's own three cases and the arms that read
    ``metrics`` start from the blocks that are there, so nothing ties the two
    halves together: a gate that measured a case outside its configuration, or
    that configured a case and published no numbers for it, still reads clean,
    and the factor it publishes would be defended by whatever blocks it happened
    to leave behind.

    Read one identity per gate: the set of cases under ``metrics`` is the set of
    cases in ``config.cases``.  Both directions are reported, with the missing
    and the extra names.

    Measured: 74 archived gates configure three cases and file exactly those
    three blocks -- no gate measures a case it did not configure and none drops
    one it did.

    Not judged: a gate with no ``metrics`` mapping or no ``config``, a
    ``config.cases`` that is not a non-empty list, and a ``metrics`` key that is
    not a case name -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        config = doc.get("config")
        filed = doc.get("metrics")
        if not isinstance(config, dict) or not isinstance(filed, dict):
            continue
        configured = config.get("cases")
        if (not isinstance(configured, list) or not configured
                or not all(isinstance(name, str) and name for name in configured)):
            continue
        name = f"gates/{path.parent.name}/comparison.json"
        wanted = set(configured)
        measured = set(str(case) for case in filed)
        missing = sorted(wanted - measured)
        extra = sorted(measured - wanted)
        if missing or extra:
            bad.append(
                f"{name} measured {len(measured)} case(s) but configured "
                f"{len(wanted)}"
                + (f"; no numbers for {','.join(missing)}" if missing else "")
                + (f"; numbers for {','.join(extra)}" if extra else "")
            )
    return bad


def _raw_sample_end_to_end_clears_its_first_token_unbound(root) -> list[str]:
    """A request cannot finish before it has produced its first token.

    ``gates/<run>/raw.json`` archives one record per repetition, and two of its
    timings are on the same clock: ``ttft_p50_ms``, the wait until the first
    token, and ``e2e_p50_ms``, the wait until the last.  The arm that reads
    ``e2e_p50_ms`` checks it against ``wall_s`` and the arm that reads
    ``ttft_p50_ms`` checks the sample's own percentiles are ordered, but nothing
    puts the two clocks against each other: a sample can claim it finished
    before it started answering and every reader of either field still passes.

    Read one relation per sample: the end-to-end time is at least the time to
    first token.  A shortfall is reported with both readings -- a negative gap
    is a sample whose last token arrived before its first.

    Measured: 70 archived ``raw.json`` files hold 3360 samples, and no sample
    finishes before its first token; the smallest gap is 0.0 ms, on the
    single-token repetitions where the two timings are the same request.

    Not judged: a sample whose two timings are absent, not numbers, or booleans
    -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/raw.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        name = f"gates/{path.parent.name}/raw.json"
        for side in sorted(doc):
            block = doc[side]
            if not isinstance(block, dict):
                continue
            for case in sorted(block):
                samples = block[case]
                if not isinstance(samples, list):
                    continue
                for index, sample in enumerate(samples):
                    if not isinstance(sample, dict):
                        continue
                    first = sample.get("ttft_p50_ms")
                    whole = sample.get("e2e_p50_ms")
                    if (not isinstance(first, (int, float)) or isinstance(first, bool)
                            or not isinstance(whole, (int, float)) or isinstance(whole, bool)):
                        continue
                    if float(whole) + 1e-9 < float(first):
                        bad.append(
                            f"{name} {side}.{case}[{index}]: it finishes in "
                            f"{float(whole)} ms but its first token takes "
                            f"{float(first)} ms"
                        )
    return bad


def _raw_sample_interval_is_recorded_exactly_when_it_has_one_unbound(root) -> list[str]:
    """A per-token interval belongs to the samples that produced more than one token.

    ``gates/<run>/raw.json`` archives, per repetition, how many tokens the
    request produced (``out_tokens``) and the interval between consecutive
    tokens it measured (``itl_p50_ms``).  The arms that read the interval check
    that its percentiles are ordered and that it is not slower than the sample's
    own decode rate, but both start from samples that already carry it: nothing
    says when the field should be there at all.  So a request that emitted forty
    tokens can file no interval (and drop out of every arm that would have read
    it), and a single-token request can file an interval between tokens that do
    not exist, with every reader still green.

    Read one presence identity per sample: ``itl_p50_ms`` is a number exactly
    when ``out_tokens`` is greater than one.  Both directions are reported --
    a sample with more than one token and no interval, and a sample with an
    interval and at most one token.

    Measured: 70 archived ``raw.json`` files hold 3360 samples -- 2240 that
    produced more than one token, every one of them filing an interval, and
    1120 that produced one, not one of them filing one.

    Not judged: a sample whose ``out_tokens`` is absent or not an integer, or
    whose ``itl_p50_ms`` is neither a number nor absent -- silence is not
    disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/raw.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        name = f"gates/{path.parent.name}/raw.json"
        for side in sorted(doc):
            block = doc[side]
            if not isinstance(block, dict):
                continue
            for case in sorted(block):
                samples = block[case]
                if not isinstance(samples, list):
                    continue
                for index, sample in enumerate(samples):
                    if not isinstance(sample, dict):
                        continue
                    produced = sample.get("out_tokens")
                    if not isinstance(produced, int) or isinstance(produced, bool):
                        continue
                    interval = sample.get("itl_p50_ms")
                    filed = (isinstance(interval, (int, float))
                             and not isinstance(interval, bool))
                    if produced > 1 and not filed:
                        bad.append(
                            f"{name} {side}.{case}[{index}]: it produced "
                            f"{produced} tokens but files no itl_p50_ms"
                        )
                    elif produced <= 1 and "itl_p50_ms" in sample and filed:
                        bad.append(
                            f"{name} {side}.{case}[{index}]: it produced "
                            f"{produced} token(s) but files itl_p50_ms="
                            f"{interval!r}"
                        )
    return bad


def _gate_case_measures_both_sides_the_same_number_of_times_unbound(root) -> list[str]:
    """The two sides of a case must be summarized over the same repetitions.

    ``gates/<run>/comparison.json`` files, per case, the ``samples`` it
    summarized for the baseline and for the candidate.  Every arm that reads a
    case reads one side at a time -- the middle of that side's archived rate, the
    spread of its own series, the series' agreement with its ledger row -- so the
    two counts are never put against each other.  A candidate summarized over
    fewer repetitions than its baseline (a crashed or dropped repetition) is
    then compared as if the two ratios described the same measurement, and the
    factor the round is judged on is taken over unequal populations.

    Read one identity per case: the baseline's ``samples`` equals the
    candidate's.  Both counts are reported with the shortfall.

    Measured: 74 archived gates file 222 cases, and every case summarizes the
    same number of repetitions on both sides -- no case compares populations of
    different size.

    Not judged: a case missing either side, a side that is not a mapping, and a
    ``samples`` that is absent or not an integer -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        filed = doc.get("metrics")
        if not isinstance(filed, dict):
            continue
        name = f"gates/{path.parent.name}/comparison.json"
        for case in sorted(filed):
            block = filed[case]
            if not isinstance(block, dict):
                continue
            counts = {}
            for side in ("baseline", "candidate"):
                stat = block.get(side)
                value = stat.get("samples") if isinstance(stat, dict) else None
                if not isinstance(value, int) or isinstance(value, bool):
                    break
                counts[side] = value
            if len(counts) != 2:
                continue
            if counts["baseline"] != counts["candidate"]:
                bad.append(
                    f"{name} {case}: it summarizes {counts['baseline']} "
                    f"baseline repetition(s) but {counts['candidate']} candidate "
                    "repetition(s)"
                )
    return bad


def _gate_measures_every_case_the_same_number_of_times_unbound(root) -> list[str]:
    """A gate must summarize each of its cases over the same repetitions.

    ``gates/<run>/comparison.json`` states, per case and side, how many
    repetitions the round summarized in ``samples``; the arm that reads the two
    sides of a case puts those counts against each other, and every other arm
    starts from one case at a time.  Nothing compares the cases with each other,
    so a round that measured ``prefill_512`` once and the two decode cases eight
    times still reads clean -- and its ``perf_index`` is the geometric mean of
    three ratios of different precision, where one noisy case carries the same
    weight as eight quiet ones.

    Read one identity per gate: the number of repetitions is the same for every
    case and both sides.  A gate that disagrees with itself reports the
    population it used for each case.

    Measured: 74 archived gates file three cases on two sides each and every one
    of the 444 counts is 8 -- no gate summarizes its cases over different
    populations.

    Not judged: a gate with no ``metrics`` mapping, a case missing a side, a
    side that is not a mapping, and a ``samples`` that is absent or not an
    integer -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        filed = doc.get("metrics")
        if not isinstance(filed, dict):
            continue
        name = f"gates/{path.parent.name}/comparison.json"
        counts: dict[str, int] = {}
        for case in sorted(filed):
            block = filed[case]
            if not isinstance(block, dict):
                continue
            for side in ("baseline", "candidate"):
                stat = block.get(side)
                value = stat.get("samples") if isinstance(stat, dict) else None
                if not isinstance(value, int) or isinstance(value, bool):
                    continue
                counts[f"{case}.{side}"] = value
        if len(counts) < 2:
            continue
        populations = set(counts.values())
        if len(populations) > 1:
            bad.append(
                f"{name} summarizes its cases over unequal populations: "
                + ", ".join(f"{where}={count}" for where, count in counts.items())
            )
    return bad


def _gate_throughput_is_the_rows_throughput_unbound(root) -> list[str]:
    """The throughput a ledger row files must be the one its gate measured.

    ``gates/<run>/comparison.json`` publishes ``out_tok_s`` per case and side --
    tokens per second, the number the round is about -- and ``ledger/<run>.json``
    files the same statistic for the same round in ``metrics``.  The arm that
    reads a gate's rate checks it against the repetitions the gate archived, and
    the row's own series arm reads the row's summaries; nothing compares the two
    copies.  The row is what the boards and the trend page plot, so a row can
    publish a rate its own artifact never measured and the cycle's record still
    reads clean.

    Read one identity per case and side: the row's ``out_tok_s`` is the gate's,
    compared numerically with a 1e-9 relative tolerance.

    Measured: 74 archived gates file 444 case-side rates and every row files the
    same number its gate published -- no row publishes a rate its gate does not
    carry.

    Not judged: a gate without a ``metrics`` mapping, a row without one, a case
    one side does not hold, a side that is not a mapping, and a rate that is
    absent or not a number -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        filed = doc.get("metrics")
        if not isinstance(filed, dict):
            continue
        row_path = ledger / f"{path.parent.name}.json"
        if not row_path.is_file():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        metrics = row.get("metrics")
        if not isinstance(metrics, dict):
            continue
        name = f"gates/{path.parent.name}/comparison.json"
        for case in sorted(filed):
            block = filed[case]
            row_block = metrics.get(case)
            if not isinstance(block, dict) or not isinstance(row_block, dict):
                continue
            for side in ("baseline", "candidate"):
                stat = block.get(side)
                filed_stat = row_block.get(side)
                if not isinstance(stat, dict) or not isinstance(filed_stat, dict):
                    continue
                measured = stat.get("out_tok_s")
                published = filed_stat.get("out_tok_s")
                if (not isinstance(measured, (int, float)) or isinstance(measured, bool)
                        or not isinstance(published, (int, float))
                        or isinstance(published, bool)):
                    continue
                if abs(float(measured) - float(published)) > 1e-9 * max(1.0, abs(float(measured))):
                    bad.append(
                        f"{name} {case}.{side}: it measured out_tok_s "
                        f"{float(measured)} but its ledger row publishes "
                        f"{float(published)}"
                    )
    return bad


def _gate_duration_is_the_rows_duration_unbound(root) -> list[str]:
    """How long a gate ran is filed twice, and the two copies must agree.

    ``gates/<run>/comparison.json`` states ``duration_s`` for the round it
    measured, and ``ledger/<run>.json`` files ``gate_duration_s`` for the same
    round.  The ledger is what the cycle's accounting and the boards read, and
    the artifact is the gate's own record; no arm compares the two.  A row can
    therefore report a duration its gate never claimed -- a round that took four
    minutes filed as two -- and every reader of either copy stays green.

    Read one identity per archived gate: the row's ``gate_duration_s`` is the
    gate's ``duration_s``, numeric with a 1e-6 relative tolerance for rounding.

    Measured: 74 archived gates file a duration and every one of their rows
    files the same number -- no row reports a duration its artifact does not
    carry.

    Not judged: a gate or row without the field, a value that is not a number,
    and a run with no ledger row -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        measured = doc.get("duration_s")
        if not isinstance(measured, (int, float)) or isinstance(measured, bool):
            continue
        row_path = ledger / f"{path.parent.name}.json"
        if not row_path.is_file():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        filed = row.get("gate_duration_s")
        if not isinstance(filed, (int, float)) or isinstance(filed, bool):
            continue
        if abs(float(filed) - float(measured)) > 1e-6 * max(1.0, abs(float(measured))):
            bad.append(
                f"gates/{path.parent.name}/comparison.json ran for "
                f"{float(measured)} s but its ledger row files "
                f"{float(filed)} s"
            )
    return bad


def _gate_accuracy_files_one_case_record_per_case_it_counts_unbound(root) -> list[str]:
    """The cases an accuracy block counts must be the case records it files.

    ``comparison.json``'s ``accuracy`` block states ``total`` -- how many cases
    the round checked -- and then files one record per case under ``cases``, each
    with the tokens it produced and the tokens the golden set expects.  The arm
    that reads the verdict reads ``exact``/``total`` and the arm that reads the
    embedded cases compares them with the archived ones; neither counts the
    records.  So a block can certify "12 of 12 exact" while filing eleven case
    records -- the missing case is simply absent from the evidence, and every
    reader of the summary stays green.

    Read one identity per gate: ``total`` is the number of records under
    ``cases``.  The shortfall or excess is reported with both numbers.

    Measured: 72 archived gates file an accuracy block, 12 case records each,
    and every block counts 12 -- no block certifies a case it does not file.

    Not judged: a gate with no ``accuracy`` block, a block whose ``cases`` is
    not a list, and a ``total`` that is absent or not an integer -- silence is
    not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        accuracy = doc.get("accuracy")
        if not isinstance(accuracy, dict):
            continue
        cases = accuracy.get("cases")
        total = accuracy.get("total")
        if not isinstance(cases, list) or not isinstance(total, int) or isinstance(total, bool):
            continue
        if len(cases) != total:
            bad.append(
                f"gates/{path.parent.name}/comparison.json counts {total} "
                f"accuracy case(s) but files {len(cases)} record(s)"
            )
    return bad


def _gate_ttft_median_is_the_rows_median_unbound(root) -> list[str]:
    """The median first-token wait a ledger row files must be the gate's.

    ``gates/<run>/comparison.json`` prints ``ttft_p50_ms`` per case and side --
    the middle time to first token of the repetitions -- and ``ledger/<run>.json``
    files the same summary for the same round in ``metrics``.  The arms that read
    a published median check it against the repetitions the gate archived, and
    the arm that reads the row's series checks the two copies element by element;
    neither compares the two published summaries with each other.  So a row can
    summarize its gate's repetitions with a median the gate did not publish --
    the series still matches, the gate's median still matches the samples, and
    the boards plot a wait the round never certified.

    Read one identity per case and side: the row's ``ttft_p50_ms`` is the gate's,
    compared with a 1e-9 relative tolerance.

    Measured: 74 archived gates file 444 case-side medians and every row files
    the same number the gate printed -- no difference.

    Not judged: a gate or row with no ``metrics`` mapping, a case one side does
    not hold, a side that is not a mapping, and a median that is absent or not a
    number -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        published = doc.get("metrics")
        if not isinstance(published, dict):
            continue
        row_path = ledger / f"{path.parent.name}.json"
        if not row_path.is_file():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        filed = row.get("metrics")
        if not isinstance(filed, dict):
            continue
        for case, sides in published.items():
            if not isinstance(sides, dict):
                continue
            row_sides = filed.get(case)
            if not isinstance(row_sides, dict):
                continue
            for side, stat in sides.items():
                if not isinstance(stat, dict):
                    continue
                row_stat = row_sides.get(side)
                if not isinstance(row_stat, dict):
                    continue
                printed = stat.get("ttft_p50_ms")
                recorded = row_stat.get("ttft_p50_ms")
                if not isinstance(printed, (int, float)) or isinstance(printed, bool):
                    continue
                if not isinstance(recorded, (int, float)) or isinstance(recorded, bool):
                    continue
                tolerance = 1e-9 * max(1.0, abs(printed))
                if abs(printed - recorded) > tolerance:
                    bad.append(
                        f"gates/{path.parent.name}/comparison.json prints "
                        f"{case}.{side} ttft_p50_ms {printed} but its ledger row "
                        f"files {recorded}"
                    )
    return bad


def _gate_primary_rate_is_the_rows_primary_rate_unbound(root) -> list[str]:
    """The primary throughput a ledger row files must be the gate's own.

    ``primary_tok_s`` is the number each case's ratio is built from: the arm that
    recomputes the headline ``perf_index`` takes the baseline and candidate rates
    out of the row's ``metrics``, and the arm that reads the gate's rate checks it
    is the middle of the series the gate archived.  Neither compares the two
    published copies with each other, so a row can file a rate its own gate never
    printed -- the series still matches, the headline still follows from the row's
    own numbers, and the round is certified on a figure the artifact does not
    contain.

    Read one identity per case and side: the row's ``primary_tok_s`` is the
    gate's, compared with a 1e-9 relative tolerance.

    Measured: 74 archived gates file 444 case-side rates and every row files the
    same number the gate printed -- no difference.

    Not judged: a gate or row with no ``metrics`` mapping, a case one side does
    not hold, a side that is not a mapping, and a rate that is absent or not a
    number -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        published = doc.get("metrics")
        if not isinstance(published, dict):
            continue
        row_path = ledger / f"{path.parent.name}.json"
        if not row_path.is_file():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        filed = row.get("metrics")
        if not isinstance(filed, dict):
            continue
        for case, sides in published.items():
            if not isinstance(sides, dict):
                continue
            row_sides = filed.get(case)
            if not isinstance(row_sides, dict):
                continue
            for side, stat in sides.items():
                if not isinstance(stat, dict):
                    continue
                row_stat = row_sides.get(side)
                if not isinstance(row_stat, dict):
                    continue
                printed = stat.get("primary_tok_s")
                recorded = row_stat.get("primary_tok_s")
                if not isinstance(printed, (int, float)) or isinstance(printed, bool):
                    continue
                if not isinstance(recorded, (int, float)) or isinstance(recorded, bool):
                    continue
                tolerance = 1e-9 * max(1.0, abs(printed))
                if abs(printed - recorded) > tolerance:
                    bad.append(
                        f"gates/{path.parent.name}/comparison.json prints "
                        f"{case}.{side} primary_tok_s {printed} but its ledger row "
                        f"files {recorded}"
                    )
    return bad


def _gate_repetition_count_is_the_rows_repetition_count_unbound(root) -> list[str]:
    """The repetitions a ledger row files must be the count its gate measured.

    ``samples`` states how many repetitions stand behind a case and side.  The
    arm that reads the gate's count checks it against the repetitions the gate
    archived, and the arm that reads a row's series checks the row's list against
    its own summaries; neither compares the two published counts with each other.
    So a row can file a rate it says it averaged over eight repetitions while its
    own gate archived four -- the row's series still matches its own summaries,
    the gate's count still matches the archive, and the headline is recomputed
    from a rate that claims more evidence than the round collected.

    Read one identity per case and side: the row's ``samples`` is the gate's.

    Measured: 74 archived gates file 444 case-side counts and every row files the
    count the gate measured -- no difference.

    Not judged: a gate or row with no ``metrics`` mapping, a case one side does
    not hold, a side that is not a mapping, and a count that is absent or not an
    integer -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        published = doc.get("metrics")
        if not isinstance(published, dict):
            continue
        row_path = ledger / f"{path.parent.name}.json"
        if not row_path.is_file():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        filed = row.get("metrics")
        if not isinstance(filed, dict):
            continue
        for case, sides in published.items():
            if not isinstance(sides, dict):
                continue
            row_sides = filed.get(case)
            if not isinstance(row_sides, dict):
                continue
            for side, stat in sides.items():
                if not isinstance(stat, dict):
                    continue
                row_stat = row_sides.get(side)
                if not isinstance(row_stat, dict):
                    continue
                measured = stat.get("samples")
                recorded = row_stat.get("samples")
                if not isinstance(measured, int) or isinstance(measured, bool):
                    continue
                if not isinstance(recorded, int) or isinstance(recorded, bool):
                    continue
                if measured != recorded:
                    bad.append(
                        f"gates/{path.parent.name}/comparison.json measures "
                        f"{case}.{side} {measured} repetition(s) but its ledger "
                        f"row files {recorded}"
                    )
    return bad


def _gate_decode_rate_is_the_rows_decode_rate_unbound(root) -> list[str]:
    """The decode rate a ledger row files must be the one its gate printed.

    Besides the primary throughput, each case records ``decode_tok_s`` -- the rate
    over the generated tokens alone, the steady-state figure a reader looks at
    when the first token is not the question.  The arm that reads the primary
    rate compares it with the row's copy and the arm that reads the row's series
    checks the numbers behind the primary; neither touches ``decode_tok_s``, so
    the two published copies of the decode rate were never compared with each
    other.  A row can file a decode rate its own gate never printed -- the boards
    show a steady-state speed the round did not certify, and every field that
    reads one copy still agrees with itself.

    Read one identity per case and side: the row's ``decode_tok_s`` is the
    gate's, compared with a 1e-9 relative tolerance.

    Measured: 74 archived gates file 444 case-side decode rates and every row
    files the same number the gate printed -- no difference.

    Not judged: a gate or row with no ``metrics`` mapping, a case one side does
    not hold, a side that is not a mapping, and a rate that is absent or not a
    number -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        published = doc.get("metrics")
        if not isinstance(published, dict):
            continue
        row_path = ledger / f"{path.parent.name}.json"
        if not row_path.is_file():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        filed = row.get("metrics")
        if not isinstance(filed, dict):
            continue
        for case, sides in published.items():
            if not isinstance(sides, dict):
                continue
            row_sides = filed.get(case)
            if not isinstance(row_sides, dict):
                continue
            for side, stat in sides.items():
                if not isinstance(stat, dict):
                    continue
                row_stat = row_sides.get(side)
                if not isinstance(row_stat, dict):
                    continue
                printed = stat.get("decode_tok_s")
                recorded = row_stat.get("decode_tok_s")
                if not isinstance(printed, (int, float)) or isinstance(printed, bool):
                    continue
                if not isinstance(recorded, (int, float)) or isinstance(recorded, bool):
                    continue
                tolerance = 1e-9 * max(1.0, abs(printed))
                if abs(printed - recorded) > tolerance:
                    bad.append(
                        f"gates/{path.parent.name}/comparison.json prints "
                        f"{case}.{side} decode_tok_s {printed} but its ledger row "
                        f"files {recorded}"
                    )
    return bad


def _gate_ttft_spread_is_the_rows_spread_unbound(root) -> list[str]:
    """The first-token spread a gate prints must be the one its ledger row files.

    ``ttft_cv`` is the relative spread of the time to first token -- the figure a
    reader uses to decide whether a round's first-token wait was steady.  The arm
    that reads a row's summary re-derives its ``ttft_p50_ms`` and ``ttft_cv`` from
    the row's own ``ttft_values``, and the arm that reads the gate's median checks
    it against the repetitions the gate archived; the gate's own ``ttft_cv`` has
    no reader at all, and the two published spreads were never compared with each
    other.  A gate can print a spread its own repetitions do not support -- the
    row's copy is derived and correct, the gate's published figure is the one the
    round is certified on, and nothing reads it.

    Read one identity per case and side: the row's ``ttft_cv`` is the gate's,
    compared with a 1e-9 relative tolerance.

    Measured: 74 archived gates file 444 case-side spreads and every row files
    the same number the gate printed -- no difference.

    Not judged: a gate or row with no ``metrics`` mapping, a case one side does
    not hold, a side that is not a mapping, and a spread that is absent or not a
    number -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        published = doc.get("metrics")
        if not isinstance(published, dict):
            continue
        row_path = ledger / f"{path.parent.name}.json"
        if not row_path.is_file():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        filed = row.get("metrics")
        if not isinstance(filed, dict):
            continue
        for case, sides in published.items():
            if not isinstance(sides, dict):
                continue
            row_sides = filed.get(case)
            if not isinstance(row_sides, dict):
                continue
            for side, stat in sides.items():
                if not isinstance(stat, dict):
                    continue
                row_stat = row_sides.get(side)
                if not isinstance(row_stat, dict):
                    continue
                printed = stat.get("ttft_cv")
                recorded = row_stat.get("ttft_cv")
                if not isinstance(printed, (int, float)) or isinstance(printed, bool):
                    continue
                if not isinstance(recorded, (int, float)) or isinstance(recorded, bool):
                    continue
                tolerance = 1e-9 * max(1.0, abs(printed))
                if abs(printed - recorded) > tolerance:
                    bad.append(
                        f"gates/{path.parent.name}/comparison.json prints "
                        f"{case}.{side} ttft_cv {printed} but its ledger row "
                        f"files {recorded}"
                    )
    return bad


def _gate_load_average_is_a_reading_the_machine_can_have_unbound(root) -> list[str]:
    """The load average a gate files must be a reading the machine can produce.

    Every ``comparison.json`` records ``loadavg`` -- the three load averages the
    gate saw: one, five and fifteen minutes.  It is the only field in the artifact
    that says whether the machine was busy while the round ran, and no reader in
    this file touches it at all.  So a gate can file a negative load, a load with
    two windows instead of three, or a string, and every check stays green while
    the record claims a machine state the round cannot have seen.

    Read one domain per gate: when ``loadavg`` is present it is a list of three
    numbers, none of them negative and none of them booleans.  A value that fails
    is reported with the value it holds.

    Measured: 74 archived gates file a three-window load average and all 74 are
    three non-negative numbers -- no round claims a machine state it cannot have
    seen.

    Not judged: a gate with no ``loadavg`` at all, and anything that is not a
    list -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        if "loadavg" not in doc:
            continue
        reading = doc.get("loadavg")
        if not isinstance(reading, list):
            continue
        problem = None
        if len(reading) != 3:
            problem = f"holds {len(reading)} window(s) instead of three"
        else:
            for value in reading:
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    problem = f"holds {value!r}, which is not a number"
                    break
                if value < 0:
                    problem = f"holds {value}, which is below zero"
                    break
        if problem is not None:
            bad.append(
                f"gates/{path.parent.name}/comparison.json loadavg {problem}"
            )
    return bad


def _row_cannot_predate_the_gate_it_files_unbound(root) -> list[str]:
    """A ledger row must have been written after the gate it accounts for.

    ``gates/<run>/comparison.json`` stamps ``created_at`` when the round finished
    and ``ledger/<run>.json`` stamps its own ``created_at`` when the accounting
    row was written.  The arms that read these files bind run ids, evidence and
    numbers; the only arm that looks at a timestamp rejects one without an offset.
    Nothing reads the order of the two stamps, so a row can be filed before the
    gate it describes existed -- the accounting then records a round it could not
    have read, and every field still agrees with itself.

    Read one ordering per gate with a ledger row: the row's stamp is not earlier
    than the gate's.  Both are parsed with the offset they carry, so rows written
    in different zones compare on the same clock.

    Measured: 74 archived gates have a row, and in all 74 the row is stamped at or
    after its gate -- no row was filed before the artifact it accounts for.

    Not judged: a gate without a ledger row, and a stamp that is absent or does
    not parse as ``%Y-%m-%dT%H:%M:%S%z`` -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not gates.is_dir() or not ledger.is_dir():
        return bad

    def stamp(value: object):
        if not isinstance(value, str):
            return None
        try:
            return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S%z")
        except ValueError:
            return None

    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        row_path = ledger / f"{path.parent.name}.json"
        if not row_path.is_file():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        ran = stamp(doc.get("created_at"))
        filed = stamp(row.get("created_at"))
        if ran is None or filed is None:
            continue
        if filed < ran:
            bad.append(
                f"ledger/{path.parent.name}.json was stamped {row.get('created_at')}, "
                f"before the gate it files finished at {doc.get('created_at')}"
            )
    return bad


def _gate_cannot_finish_before_the_round_its_name_names_unbound(root) -> list[str]:
    """A gate must have finished after the round its directory is named for.

    A gate directory is named ``HHMMSS``: the clock time the round started.  Its
    ``comparison.json`` stamps ``created_at`` when the round finished.  The arm
    that reads run identity binds the directory name to the ``run_id`` inside the
    file, and the arm that reads timestamps only refuses ones without an offset;
    neither reads the two against each other, so a gate can be filed as having
    finished before the round it is named after even started -- the record then
    describes a run whose own artifact could not exist yet.

    Read one ordering per gate whose directory parses as ``HHMMSS``: the finish
    stamp, read in the repository's own ``+08:00`` clock, is not earlier than that
    clock time on the stamp's own day.  A stamp
    that comes out more than twelve hours earlier is read as a round that crossed
    midnight and is not judged.

    Measured: 74 archived gate directories parse as ``HHMMSS``, and every finish
    stamp lands between 6 s and 3290 s after its own start time -- none finished
    before it began.

    Not judged: a directory that is not six digits, a stamp that is absent or does
    not parse as ``%Y-%m-%dT%H:%M:%S%z``, and a difference beyond twelve hours
    (midnight rollover) -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        name = path.parent.name
        if len(name) != 6 or not name.isdigit():
            continue
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        stamp = doc.get("created_at")
        if not isinstance(stamp, str):
            continue
        try:
            finished = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S%z")
        except ValueError:
            continue
        local = finished.astimezone(timezone(timedelta(hours=8)))
        started = local.replace(
            hour=int(name[:2]), minute=int(name[2:4]), second=int(name[4:6])
        )
        delta = (local - started).total_seconds()
        if -12 * 3600 < delta < 0:
            bad.append(
                f"gates/{name}/comparison.json finished at {stamp}, "
                f"{-delta:.0f} s before the round its directory names started"
            )
    return bad


GATE_ARTIFACT_RUN_GRANDFATHERED = frozenset({"160133", "162206", "163340"})


def _gate_artifact_names_the_rows_own_round_unbound(root) -> list[str]:
    """A row must cite evidence from its own round's directory.

    ``gate_artifact`` resolution is read -- the pointer must exist inside the
    archive -- but nothing compared the *round* the citation lands in with the
    round the row is filed under.  A row can therefore point at a neighbouring
    round's artifact and every reader stays green: the evidence is real, it just
    belongs to somebody else's run.

    The rule is the directory the citation resolves into: the parent directory's
    name must be the row's own run id.  Measured over the 1490 rows whose
    citation resolves to a file: 1487 name their own round, and three
    (``160133``, ``162206``, ``163340``) cite ``gates/153703`` -- rows re-filed
    against the artifact that first measured the number, grandfathered as
    measured drift rather than rewritten.

    The directory only speaks for itself when it is named like a round: the arm
    judges a parent whose name fits ``HHMMSS`` (optionally with a ``-rN`` retry
    suffix) and says nothing about a folder named after a subject instead.  The
    suite's own fixture cites ``gates/bundle/row.json`` to prove that the
    citation decides which stamp is replayed even when the folder is not named
    after the run, so a directory-shaped rule must not overrule that.

    Not judged: rows older than the field, a citation that does not resolve
    (``_gate_artifact_unbound`` owns that), and citations outside
    ``benchmarks/results/gates`` -- a handful of rounds filed their evidence
    elsewhere and the directory scheme does not describe them.
    """
    bad: list[str] = []
    base = Path(root).resolve()
    gates = base / "benchmarks" / "results" / "gates"
    for path in sorted((base / "benchmarks" / "ledger").glob("*.json")):
        run = path.stem
        if run in GATE_ARTIFACT_RUN_GRANDFATHERED:
            continue
        try:
            row = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        cited = row.get("gate_artifact")
        if not isinstance(cited, str) or not cited.strip():
            continue
        target = Path(cited)
        target = (target if target.is_absolute() else base / target)
        try:
            resolved = target.resolve()
        except (OSError, RuntimeError, ValueError):
            continue
        if not resolved.is_file():
            continue
        parent = resolved.parent
        try:
            parent.relative_to(gates)
        except ValueError:
            continue
        if not re.match(r"^\d{6}(?:-r\d+)?$", parent.name):
            continue
        if parent.name != run:
            bad.append(
                f"{run}: gate_artifact {cited!r} is filed under round "
                f"{parent.name}, not this row's round"
            )
    return bad


def _gate_series_is_one_value_per_repetition_unbound(root) -> list[str]:
    """A printed first-token series must hold one value per repetition it summarizes.

    ``comparison.json`` states ``samples`` -- how many repetitions the side ran --
    and prints ``ttft_values``, the series those repetitions produced.  The arm
    that reads the series against ``raw.json`` notices a short or long series only
    on the gates that archive a per-repetition record (420 of 444 sides), and it
    reports the difference as a disagreement about values, which is not what a
    padded series is.  On the 24 sides with no archive at all the length is
    unread, and a series of three numbers can sit beside ``samples: 5``.

    Read one identity per case and side: when the side states a positive integer
    ``samples`` and prints a ``ttft_values`` list, the list holds exactly that
    many values.  Measured: 444 sides state both and every one matches.

    Not judged: a side that states no repetition count, a count that is not a
    positive integer, and a series that is absent or not a list -- silence is not
    a length.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        metrics = doc.get("metrics")
        if not isinstance(metrics, dict):
            continue
        name = f"gates/{path.parent.name}/comparison.json"
        for case, block in metrics.items():
            if not isinstance(block, dict):
                continue
            for side, stat in block.items():
                if not isinstance(stat, dict):
                    continue
                samples = stat.get("samples")
                series = stat.get("ttft_values")
                if isinstance(samples, bool) or not isinstance(samples, int) or samples <= 0:
                    continue
                if not isinstance(series, list):
                    continue
                if len(series) != samples:
                    bad.append(
                        f"{name} prints {case}.{side} one first-token value per "
                        f"{samples} repetitions but lists {len(series)}"
                    )
    return bad


def _gate_provenance_is_a_reading_the_machine_can_have_unbound(root) -> list[str]:
    """A gate's provenance block must hold readings, not placeholders.

    ``comparison.json`` carries ``provenance`` -- the script hash, the python and
    torch versions, the platform string and the core count of the machine the
    numbers came from.  ``provenance.argv`` has two readers; the other five
    fields have none, so a gate can stamp ``"cpu_count": 0`` or a blank platform
    and every reader stays green.  Nothing here is compared with the machine of
    today -- these are historical readings, and the rule is that each one is a
    reading at all.

    Read five shapes: ``gate_script_sha256`` is 64 lowercase hex characters,
    ``python_version`` and ``torch_version`` open with ``major.minor``,
    ``platform`` is a non-blank string, and ``cpu_count`` is a positive integer
    no larger than 4096 (a count, not a flag and not a battery figure).

    Measured: 65 archived gates carry all five fields and every one satisfies its
    shape -- the script hashes are 65 distinct lowercase digests, the versions are
    3.11.x and 2.15.x, every platform names Linux, and every core count is 32.

    Not judged: a gate that carries no ``provenance`` mapping at all (the field is
    newer than the oldest gates) and a field it does not state -- absence is not a
    malformed reading.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        provenance = doc.get("provenance")
        if not isinstance(provenance, dict):
            continue
        name = f"gates/{path.parent.name}/comparison.json"
        digest = provenance.get("gate_script_sha256")
        if digest is not None:
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                bad.append(f"{name} files a gate_script_sha256 that is not a "
                           f"sha256 digest ({_text(digest)})")
        for field in ("python_version", "torch_version"):
            version = provenance.get(field)
            if version is None:
                continue
            if not isinstance(version, str) or not re.match(r"^\d+\.\d+", version):
                bad.append(f"{name} files {field} {_text(version)}, which is not "
                           f"a version")
        platform = provenance.get("platform")
        if platform is not None and (not isinstance(platform, str) or not platform.strip()):
            bad.append(f"{name} files a platform that is not a reading "
                       f"({_text(platform)})")
        count = provenance.get("cpu_count")
        if count is not None:
            if (isinstance(count, bool) or not isinstance(count, int)
                    or count <= 0 or count > 4096):
                bad.append(f"{name} files cpu_count {_text(count)}, which is not "
                           f"a core count a machine can have")
    return bad


def _gate_pass_cannot_be_measured_on_a_dirty_tree_unbound(root) -> list[str]:
    """A gate that certifies a pass cannot have measured an uncommitted tree.

    ``comparison.json`` records the candidate it measured as ``repo``/``sha``/
    ``branch``/``dirty``; the sha is what a later reader reproduces, and a dirty
    worktree means the numbers came from edits that sha does not contain.  No arm
    reads ``dirty`` at all, so a gate can certify a pass over a tree nobody can
    reconstruct from the commit it names.

    Read two things: ``dirty`` is a boolean when stated (a ``"false"`` string is
    truthy, not a reading), and a gate that declares ``passed: true`` did not
    record ``dirty: true``.  Measured: 74 archived gates state ``dirty`` -- 71
    clean, 3 measured on a dirty tree (``114004``, ``200739``, ``231304``), and all
    three are rejected rounds, so no pass in the archive rests on uncommitted code.

    Not judged: a gate that states no ``dirty`` field, and a gate whose verdict is
    not a boolean -- the verdict arms own those.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        candidate = doc.get("candidate")
        if not isinstance(candidate, dict):
            continue
        dirty = candidate.get("dirty")
        if dirty is None:
            continue
        name = f"gates/{path.parent.name}/comparison.json"
        if not isinstance(dirty, bool):
            bad.append(f"{name} files a candidate.dirty that is not a yes or no "
                       f"({_text(dirty)})")
            continue
        if dirty and doc.get("passed") is True:
            bad.append(f"{name} declares passed=true over a candidate worktree "
                       f"it records as dirty, so no commit reproduces the numbers")
    return bad


def _gate_baseline_worktree_is_not_the_candidate_tree_unbound(root) -> list[str]:
    """A gate's "before" numbers cannot come from the tree it calls "after".

    ``comparison.json`` names the baseline as ``ref``/``sha``/``worktree`` and the
    candidate as ``repo``/``sha``.  The baseline worktree is the throwaway
    checkout the "before" repetitions ran in; if it sits inside the candidate
    repo, the two sides measured the same files and every ratio is 1.0 dressed as
    a measurement.  No arm reads ``baseline.worktree`` at all, so a gate can say
    the baseline is ``<candidate>/benchmarks/tmp`` and stay green.

    Read one containment: the worktree path, normalised, is neither the candidate
    repo nor a path inside it.  Measured: 74 archived gates name a worktree and
    every one is a throwaway checkout under ``/tmp`` -- not one sits in the repo.

    Not judged: a gate that states no worktree or no candidate repo, and a
    non-string on either side -- absence is not containment.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        baseline = doc.get("baseline")
        candidate = doc.get("candidate")
        if not isinstance(baseline, dict) or not isinstance(candidate, dict):
            continue
        worktree = baseline.get("worktree")
        repo = candidate.get("repo")
        if not isinstance(worktree, str) or not worktree.strip():
            continue
        if not isinstance(repo, str) or not repo.strip():
            continue
        tree = os.path.normpath(worktree.strip())
        root_path = os.path.normpath(repo.strip())
        if tree == root_path or tree.startswith(root_path.rstrip("/") + os.sep):
            bad.append(
                f"gates/{path.parent.name}/comparison.json runs the baseline in "
                f"{worktree!r}, which is inside the candidate tree {repo!r}"
            )
    return bad


def _gate_candidate_repo_is_the_archive_it_is_filed_in_unbound(root) -> list[str]:
    """A gate measured the repository it is archived in, not a copy of it.

    ``comparison.json`` states ``candidate.repo`` -- the tree whose repetitions
    produced the "after" numbers, and whose ``branch``/``sha`` the gate names.
    The arms that read the candidate check the branch and the dirty flag; nothing
    checked that the repo is *this* archive, so a gate can name a scratch clone,
    or another agent's checkout, and the sha it certifies need never have been
    this repository's commit.

    Read one identity per gate: the recorded repo, resolved, is the archive root
    it is filed in.  Resolution is deliberate -- ``/home/lucasbai`` is an alias of
    ``/data/home/lucasbai`` on this machine, and a row recorded through the alias
    names the same tree.

    Measured: 74 archived gates name a candidate repo and all 74 resolve to this
    checkout.

    Not judged: a gate that states no candidate repo, a value that is not a
    string, and a path that cannot be resolved (a checkout that no longer exists
    is not a lie about which tree this is).
    """
    bad: list[str] = []
    base = Path(root).resolve()
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        candidate = doc.get("candidate")
        if not isinstance(candidate, dict):
            continue
        repo = candidate.get("repo")
        if not isinstance(repo, str) or not repo.strip():
            continue
        try:
            resolved = Path(repo.strip()).resolve()
        except (OSError, RuntimeError, ValueError):
            continue
        if resolved != base:
            bad.append(
                f"gates/{path.parent.name}/comparison.json names candidate repo "
                f"{repo!r}, which is not this archive"
            )
    return bad


GATE_CANDIDATE_BRANCH_GRANDFATHERED = frozenset({"113627"})


def _gate_candidate_branch_denotes_its_run_unbound(root) -> list[str]:
    """The branch a gate measured must denote the round the gate is filed under.

    ``comparison.json`` records the candidate as ``repo``/``sha``/``branch``/
    ``dirty``.  ``_artifact_branch_unbound`` applies "the branch names its own
    run" to ``no_gate.json``/``gate.json``; the comparison file states the same
    fact about the same round and no arm read it, so a gate can name a branch
    that belongs to no round at all and every reader stays green.

    Read one identity per gate, through the same helper the artifact arm uses
    (which knows the ``-rN`` retry spelling): the recorded branch denotes the
    directory's run id.  Measured: 74 archived gates state a branch, 73 name
    their own round, and one (``113627``) names ``prerelease`` -- the destination
    rather than the working branch -- grandfathered as measured drift.

    Not judged: a gate that states no branch, a value that is not a string, and a
    blank string -- absence is not a claim about which round this was.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        run = path.parent.name
        if run in GATE_CANDIDATE_BRANCH_GRANDFATHERED:
            continue
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        candidate = doc.get("candidate")
        if not isinstance(candidate, dict):
            continue
        branch = candidate.get("branch")
        if branch is None:
            continue
        if not isinstance(branch, str):
            bad.append(f"gates/{run}/comparison.json states a candidate branch "
                       f"that is not a branch name ({_text(branch)})")
            continue
        if not branch.strip():
            continue
        if not _branch_names_own_run(run, branch):
            bad.append(f"gates/{run}/comparison.json measured branch {branch!r}, "
                       f"which does not denote this run")
    return bad


def _gate_samples_meet_the_floor_config_declares_unbound(root) -> list[str]:
    """A gate cannot archive fewer samples than its own config declares a floor for.

    ``config.min_samples`` is read only by ``_gate_warmup_fields_unbound``, which
    asks whether it was declared beside ``burn_in`` and ``cooldown`` -- never
    whether the run honoured it.  The arms that read ``samples`` compare it with
    the series length, with the other side, and with the ledger row; none compares
    it with the floor the config itself names, so a gate can declare that its
    ratios are medians of at least two samples and then archive a single one, and
    every arm stays green while the number it publishes is a single reading
    dressed as a median.

    Measured: 65 archived configs declare ``min_samples``, every one declares 2,
    and not one case-side archives fewer than that.

    Not judged: a comparison file with no config, a config that declares no
    ``min_samples`` (the older schema), a floor that is not a positive integer,
    and a case-side that archives no ``samples`` at all -- silence, not
    disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        config = doc.get("config")
        if not isinstance(config, dict):
            continue
        floor = config.get("min_samples")
        if isinstance(floor, bool) or not isinstance(floor, int) or floor < 1:
            continue
        metrics = doc.get("metrics")
        if not isinstance(metrics, dict):
            continue
        for case, sides in sorted(metrics.items()):
            if not isinstance(sides, dict):
                continue
            for side, block in sorted(sides.items()):
                if not isinstance(block, dict):
                    continue
                samples = block.get("samples")
                if isinstance(samples, bool) or not isinstance(samples, int):
                    continue
                if samples < floor:
                    bad.append(
                        f"gates/{path.parent.name}/comparison.json case {case!r} "
                        f"side {side!r} archives {samples} sample(s), but its own "
                        f"config declares min_samples={floor}"
                    )
    return bad


def _gate_accuracy_reports_no_invalid_tokens_unbound(root) -> list[str]:
    """An accuracy run that archives invalid token ids has not scored the model.

    ``accuracy.invalid_token_ids`` is listed among the fields that state the
    verdict (``GATE_ACCURACY_VERDICT_FIELDS``), and no arm reads it: the field is
    compared between an embedded copy and its sidecar, but never against what it
    means.  A non-empty list says the model emitted ids outside the vocabulary the
    checkpoint describes -- the sampler read past the end of the embedding table,
    so the text scored is not the text the model produces.  A gate can carry such
    a list and still print 12/12, and every arm stays green.

    Measured: 204 archived accuracy blocks (72 embedded, 132 sidecars) carry the
    field, every one is a list, and every one is empty.

    Not judged: a block without the field, and a field that is not a list --
    silence, not a clean reading.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for directory in sorted(p for p in gates.iterdir() if p.is_dir()):
        blocks = []
        embedded = directory / "comparison.json"
        if embedded.is_file():
            doc = load(embedded)
            if isinstance(doc, dict):
                blocks.append((f"gates/{directory.name}/comparison.json",
                               doc.get("accuracy")))
        sidecar = directory / "accuracy.json"
        if sidecar.is_file():
            blocks.append((f"gates/{directory.name}/accuracy.json", load(sidecar)))
        for name, block in blocks:
            if not isinstance(block, dict):
                continue
            listed = block.get("invalid_token_ids")
            if not isinstance(listed, list) or not listed:
                continue
            bad.append(
                f"{name}: it lists {len(listed)} invalid token id(s) "
                f"({', '.join(str(v) for v in listed[:3])}"
                f"{', ...' if len(listed) > 3 else ''}), so the sweep it certifies "
                f"is not the model's own output"
            )
    return bad


def _gate_consistency_rule_is_the_one_its_bar_enforces_unbound(root) -> list[str]:
    """A gate's consistency block must state the rule and floor the archive measures by.

    ``config.consistency`` carries ``{enforced, enabled, rule, threshold}``.  The
    arms that read it ask only whether it is present when the command does not ask
    for ``--no-consistency``; nothing reads what it says.  So a gate can call its
    ratio a median while declaring another rule, declare a consistency floor below
    1.0 (which accepts a candidate slower than the sentinel it is checked against),
    or say it was enforced while saying it was not enabled, and every arm stays
    green.

    Measured: 65 archived configs declare the block.  All 65 name the rule
    ``median``, all 65 declare ``threshold`` 1.0, 64 declare ``enforced`` true and
    one declares it absent; none contradicts itself.

    Not judged: a config with no consistency block (the older schema or a round
    that ran ``--no-consistency``), and a field that is absent or null -- silence
    is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        config = doc.get("config")
        if not isinstance(config, dict):
            continue
        rule = config.get("consistency")
        if not isinstance(rule, dict):
            continue
        name = f"gates/{path.parent.name}/comparison.json"
        stated = rule.get("rule")
        if stated is not None and stated != "median":
            bad.append(
                f"{name}: it states its consistency rule as {stated!r}, but the "
                f"archive's ratio is the median of the samples it archives"
            )
        floor = rule.get("threshold")
        if isinstance(floor, bool) or (floor is not None
                                       and (not isinstance(floor, (int, float))
                                            or floor < 1.0)):
            bad.append(
                f"{name}: it declares a consistency floor of {floor!r}, which "
                f"accepts a candidate slower than its own sentinel"
            )
        if rule.get("enforced") is True and rule.get("enabled") is False:
            bad.append(
                f"{name}: it says consistency was enforced, and in the same block "
                f"that it was not enabled"
            )
    return bad


def _gate_sentinel_bounds_can_still_catch_something_unbound(root) -> list[str]:
    """A gate's sentinel bounds must be able to reject a candidate.

    The sentinel is the series the gate re-times only to catch a candidate that
    is fast for the wrong reason.  ``config`` records the two bounds it is judged
    by -- ``sentinel_min_ratio`` (the slowest the sentinel may get) and
    ``sentinel_max_cv`` (the spread it may show) -- and no arm reads either
    value: only ``sentinel_cases`` is compared with ``--sentinel-cases``.  So a
    gate can declare a ratio of 0 (every sentinel result passes), a ratio above
    1 (no sentinel result can pass), a ratio at or below 0 (the comparison is
    inverted), or a spread of 0 or less (no sample can satisfy it), and every arm
    stays green.

    Measured: 65 archived configs declare both bounds; every one declares 0.9 and
    0.2, so no gate in the archive states a bound that cannot catch anything.

    Not judged: a config that omits either field (older schema), a null value, and
    a bound that is not a number -- silence or a bad type is a different finding.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad

    def numeric(value: object) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        config = doc.get("config")
        if not isinstance(config, dict):
            continue
        name = f"gates/{path.parent.name}/comparison.json"
        ratio = config.get("sentinel_min_ratio")
        if numeric(ratio) and not 0.0 < ratio <= 1.0:
            bad.append(
                f"{name}: it lets the sentinel fall to {ratio!r} of its baseline, "
                f"which is not a bound between 0 (exclusive) and 1 (inclusive)"
            )
        spread = config.get("sentinel_max_cv")
        if numeric(spread) and spread <= 0.0:
            bad.append(
                f"{name}: it allows the sentinel a coefficient of variation of "
                f"{spread!r}, which no measured series can stay inside"
            )
    return bad


def _proposal_id_is_its_own_in_its_file_unbound(root) -> list[str]:
    """No two proposals filed in one record may answer to the same id.

    ``gates/<run>/proposals.json`` lists what the read-only lanes filed, and
    ``proposals_decision.json`` approves one of them *by id*.  The arms that read
    those files bind the approved id to the proposals file, to the round's name
    and to the ledger row, but none reads the ids against each other: a file may
    list two proposals under one id, and an approval of that id then names two
    different pieces of work while every arm stays green.

    Read one relation per file: the ids it lists are distinct.  A repeated id is
    reported with the number of times it appears.

    Measured: 280 archived proposal files list 1506 proposals with an id, and no
    file repeats one; ten older files list their proposals without ids at all and
    are not judged, since silence is not a duplicate.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        proposals = doc.get("proposals")
        if not isinstance(proposals, list):
            continue
        counts: dict[str, int] = {}
        for entry in proposals:
            if not isinstance(entry, dict):
                continue
            name = entry.get("id")
            if not isinstance(name, str) or not name:
                continue
            counts[name] = counts.get(name, 0) + 1
        for name, times in counts.items():
            if times > 1:
                bad.append(
                    f"gates/{path.parent.name}/proposals.json lists {name!r} "
                    f"{times} times, so an approval of it names {times} proposals"
                )
    return bad


def _runbook_numbering_is_append_only_unbound(root) -> list[str]:
    """The runbook's numbered sections must only ever grow at the end.

    ``docs/CYCLE_RUNBOOK.md`` is append-only: each round appends its own
    ``## 7.<n>`` section, so the numbers under one chapter read as a strictly
    increasing sequence with no repeats.  The arms that read the runbook tie its
    sections to runs, commits and suite counts, but none reads the numbers
    themselves -- a section can be renumbered, folded into an earlier number, or
    inserted above the last one, and every arm stays green while the narrative
    silently loses or duplicates a chapter.

    Read both relations over the ``7.<n>`` headings in file order: every number is
    greater than the one before it (the file was only appended to), and no number
    appears twice (one heading per number).

    Measured: 384 numbered sections run from 7.522 to 7.907, none repeats and
    none steps backwards; the single skip (7.524 to 7.527) is a gap the archive
    carries, and a gap is not a rewrite.

    Not judged: a tree with no runbook, a runbook with no numbered section, and
    the chapter headings above them, which carry no number.
    """
    bad: list[str] = []
    runbook = Path(root) / "docs" / "CYCLE_RUNBOOK.md"
    if not runbook.is_file():
        return bad
    try:
        text = runbook.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return bad
    numbers: list[tuple[str, float]] = []
    for match in re.finditer(r"^##\s+(7\.\d+)\b.*$", text, re.MULTILINE):
        try:
            numbers.append((match.group(1), float(match.group(1))))
        except ValueError:
            continue
    seen: dict[str, int] = {}
    for label, _ in numbers:
        seen[label] = seen.get(label, 0) + 1
    for label, times in seen.items():
        if times > 1:
            bad.append(
                f"docs/CYCLE_RUNBOOK.md numbers {times} sections {label}, so the "
                f"chapter has {times} sections where the archive expects one"
            )
    for (before, a), (after, b) in zip(numbers, numbers[1:]):
        if b <= a:
            bad.append(
                f"docs/CYCLE_RUNBOOK.md runs {after} after {before}, so the file "
                f"was not only appended to"
            )
    return bad


def _gate_accuracy_pass_begins_after_the_timing_it_judges_unbound(root) -> list[str]:
    """The accuracy pass must begin after the gate has recorded its timed rounds.

    ``comparison.json`` carries ``created_at`` -- the moment the gate wrote down
    the numbers it timed -- and the embedded ``accuracy`` block carries
    ``started_at``, the moment the scoring pass began.  The arms that read either
    timestamp read them on their own: ``created_at`` against the ledger row, the
    accuracy duration against the gate's duration.  Nothing puts the two on one
    clock, so a gate can claim it began scoring before it had finished timing and
    every arm stays green -- and a scoring pass that shares the machine with the
    rounds it is scoring is exactly what the timed numbers must not contain.

    Read one ordering per archived gate: ``accuracy.started_at`` is not earlier
    than ``created_at``.  A second of slack absorbs the write of the record.

    Measured: 72 gates state both readings and in every one the accuracy pass
    begins after the record was written; the shortest gap is 3m29s.

    Not judged: a gate missing either reading, or a timestamp that does not
    parse -- silence is not a claim about the clock.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad

    def stamp(value: object):
        if not isinstance(value, str):
            return None
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None

    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        accuracy = doc.get("accuracy")
        if not isinstance(accuracy, dict):
            continue
        created = stamp(doc.get("created_at"))
        started = stamp(accuracy.get("started_at"))
        if created is None or started is None:
            continue
        if started < created - timedelta(seconds=1):
            bad.append(
                f"gates/{path.parent.name}/comparison.json began scoring at "
                f"{accuracy.get('started_at')} but recorded its timing at "
                f"{doc.get('created_at')}, so the pass overlapped the rounds it judged"
            )
    return bad


def _gate_rounds_balance_the_position_they_run_in_unbound(root) -> list[str]:
    """A gate's rounds must not let position decide which side wins.

    Each round records the order it interleaved the two sides in (``order``) and
    the side it started with (``start_order``).  The design balances the two so
    that neither the alternating pattern nor the first slot can favour one side.
    The arms that read ``rounds`` check the round count, the per-round ratio and
    the per-round index, but none reads the position fields against each other:
    a gate can run every round baseline-first, or repeat one (order, start) pair
    four times, and the series it publishes is then a reading of the machine's
    warm-up rather than of the candidate.

    Read two relations per archived gate: no (order, start_order) pair is used
    twice, and -- when both sides start at least one round -- the two sides start
    the same number of rounds.

    Measured: 74 gates archive four rounds each and every one uses exactly the
    four pairs once -- ABBA and BAAB, each started baseline-first once and
    candidate-first once.

    Not judged: a gate with no rounds, and a round missing either field -- the
    older schema that predates the design, which states nothing about position.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        rounds = doc.get("rounds")
        if not isinstance(rounds, list):
            continue
        pairs: dict[tuple[str, str], int] = {}
        starts: dict[str, int] = {}
        for entry in rounds:
            if not isinstance(entry, dict):
                continue
            order = entry.get("order")
            start = entry.get("start_order")
            if not isinstance(order, str) or not isinstance(start, str):
                continue
            key = (order, start)
            pairs[key] = pairs.get(key, 0) + 1
            starts[start] = starts.get(start, 0) + 1
        name = f"gates/{path.parent.name}/comparison.json"
        for (order, start), times in pairs.items():
            if times > 1:
                bad.append(
                    f"{name} runs the {order} order starting {start} {times} "
                    f"times, so that slot is measured {times} times and its "
                    f"neighbour not at all"
                )
        if len(starts) > 1 and len(set(starts.values())) > 1:
            bad.append(
                f"{name} starts "
                + ", ".join(f"{start} {times}" for start, times in sorted(starts.items()))
                + ", so the first slot favours one side"
            )
    return bad


def _verdict_proposals_record_is_the_file_beside_it_unbound(root) -> list[str]:
    """A verdict's ``proposals.record`` must be the filing it sits next to.

    ``no_gate.json`` and ``gate.json`` name, under ``proposals``, the record of
    what the lanes filed that round -- ``{"approved": n, "filed": n, "record":
    "benchmarks/results/gates/<run>/proposals.json"}``.  The arms that read
    verdicts bind their approval, their test suite and their evidence pointer,
    but none reads this one: a verdict can point at another round's filing, or at
    a path that does not exist, and the counts it reports beside it are then
    counting a file nobody can open while every arm stays green.

    Read one relation per verdict: the record it names exists, and it is filed
    for the verdict's own round -- the directory holding it is named after the
    same run.  Both halves are reported, since a path that exists under another
    round's name is still somebody else's filing.

    Measured: 685 archived verdicts name a record, every one of them exists and
    every one is filed for its own run; the two shapes in use are the
    ``proposals.json`` beside the verdict and the tooling copy under
    ``.orchestrator/proposals/<run>/``, and both carry the run's name.

    Not judged: a verdict with no ``proposals`` block (the older shape), a block
    that is not a mapping, and a ``record`` that is empty or not a string.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        proposals = doc.get("proposals")
        if not isinstance(proposals, dict):
            continue
        record = proposals.get("record")
        if not isinstance(record, str) or not record.strip():
            continue
        name = f"gates/{path.parent.name}/{path.name}"
        target = Path(root) / record.strip()
        if not target.is_file():
            bad.append(
                f"{name} names its proposal record {record!r}, which does not "
                f"exist, so the counts beside it count a file nobody can open"
            )
            continue
        if target.parent.name != path.parent.name:
            bad.append(
                f"{name} names its proposal record {record!r}, which is filed "
                f"under {target.parent.name!r} rather than the verdict's own round "
                f"{path.parent.name!r}, so the counts beside it count somebody "
                f"else's filing"
            )
    return bad


def _tree_carried_by_commit(root, sha: str):
    """The tree object a commit carries, or None when this clone cannot resolve it."""
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--verify", "--quiet", sha + "^{tree}"],
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    tree = done.stdout.strip()
    return tree or None


def _published_stamp_tree_is_the_tree_its_commit_carries_unbound(root) -> list[str]:
    """A publish stamp's tree must be the tree its own commit carries.

    ``pytest.json``'s ``published`` block names two objects: ``final_head``, the
    commit the round pushed, and ``final_tree``, the tree that identifies the
    run under ``run-tree-sha/1``.  One arm reads the contract and the refs, one
    reads that both ids are full object names -- neither put them together on the
    object graph, so a stamp could pair a real commit with somebody else's tree,
    and the tree it publishes as "the round" would be a state that round never
    held.  Measured: 424 stamps carry both ids, all 424 objects resolve in this
    clone, and every one names the tree its own commit carries.

    Not judged: a stamp without both ids, an id that is not a full object name
    (the full-name arm reports that), and a commit this clone does not hold --
    the object's absence is what A309 reports, not a disagreement about trees.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    full = re.compile(r"[0-9a-f]{40}")
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        stamp = doc.get("published")
        if not isinstance(stamp, dict):
            continue
        head, tree = stamp.get("final_head"), stamp.get("final_tree")
        if not (isinstance(head, str) and isinstance(tree, str)):
            continue
        if not (full.fullmatch(head) and full.fullmatch(tree)):
            continue
        carried = _tree_carried_by_commit(root, head)
        if carried is None:
            continue
        if carried != tree:
            bad.append(
                f"gates/{path.parent.name}/pytest.json publishes final_tree={tree!r} as the tree "
                f"of final_head={head!r}, but that commit carries {carried!r}: a tree is the "
                f"state a commit holds, so a stamp that pairs them from different commits "
                f"describes a run nobody made"
            )
    return bad


def _refs_containing_commit(root, sha: str):
    """The refs this clone says contain a commit, or None when it cannot answer."""
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "for-each-ref", "--contains", sha,
             "--format=%(refname)"],
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return {line.strip() for line in done.stdout.splitlines() if line.strip()}


def _publish_stamp_refs_contain_the_commit_they_publish_unbound(root) -> list[str]:
    """The refs a publish stamp names must be refs that actually contain its head.

    A ``published`` block says where the push left the round: ``final_head``, the
    commit it pushed, and ``refs_containing``, the refs that commit was left on.
    One arm reads that each entry is a full ``refs/...`` name; nothing checked
    that any such ref exists or that it holds the commit -- a stamp could name a
    branch nobody has, or a branch that had since moved past the run, and the
    receipt would still read as a pointer into the archive.  Measured: 425
    stamps name 624 refs between them and every named ref contains the head it
    is filed under.

    Not judged: a stamp without a head or without refs (the shape arm reports
    those), and a head this clone cannot resolve -- the absence of an object is
    what A309 reports, not a disagreement about refs.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    full = re.compile(r"[0-9a-f]{40}")
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        stamp = doc.get("published")
        if not isinstance(stamp, dict):
            continue
        head, refs = stamp.get("final_head"), stamp.get("refs_containing")
        if not isinstance(head, str) or not full.fullmatch(head):
            continue
        if not isinstance(refs, list) or not refs:
            continue
        named = [r for r in refs if isinstance(r, str) and r.startswith("refs/")]
        if not named:
            continue
        holding = _refs_containing_commit(root, head)
        if holding is None:
            continue
        for ref in named:
            if ref in holding:
                continue
            bad.append(
                f"gates/{path.parent.name}/pytest.json publishes final_head={head!r} on "
                f"{ref!r}, but that ref does not contain it: a receipt that names a ref "
                f"the run is not on points the archive at a tree the ref never held"
            )
    return bad


def _commit_object_exists_here(root, sha: str) -> bool:
    """Whether this clone holds a commit object by that name."""
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "cat-file", "-e", sha + "^{commit}"],
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.SubprocessError):
        return True
    return done.returncode == 0


def _decision_landed_commit_is_a_commit_the_archive_holds_unbound(root) -> list[str]:
    """The commit a decision says landed must be one this clone can open.

    ``proposals_decision.json`` records, under ``approved.landed.commit``, the
    construction commit the round actually made.  The arms that read a decision
    read its approved id, its declared files and its one-variable statement;
    none opened that commit, so a decision could name a typo'd sha, or one that
    no ref and no pack still carries, and the pointer its audit trail hangs on
    would lead nowhere while every other reader stayed green.  Measured: 301
    decisions record a hexadecimal landed commit and all 301 open in this clone.

    Not judged: a decision with no ``landed`` block, a missing value, and the
    word markers older rounds wrote instead of a sha (``PENDING``,
    ``PLACEHOLDER``) -- those name no object to look for, and what a marker
    should have said is a question for the round that wrote it.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    try:
        probe = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--git-dir"],
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.SubprocessError):
        return bad
    if probe.returncode != 0:
        return bad
    hexish = re.compile(r"[0-9a-f]{7,40}")
    for path in sorted(gates.glob("*/proposals_decision.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        approved = doc.get("approved")
        if not isinstance(approved, dict):
            continue
        landed = approved.get("landed")
        if not isinstance(landed, dict):
            continue
        commit = landed.get("commit")
        if not isinstance(commit, str) or not hexish.fullmatch(commit.strip()):
            continue
        commit = commit.strip()
        if _commit_object_exists_here(root, commit):
            continue
        bad.append(
            f"gates/{path.parent.name}/proposals_decision.json records landed commit "
            f"{commit!r}, which this clone cannot open: the construction the round says "
            f"it made is not in the archive the record is filed in"
        )
    return bad


def _round_files_one_verdict_not_two_unbound(root) -> list[str]:
    """A round files one verdict, not two.

    ``gates/<run>/`` holds the round's receipt: ``no_gate.json`` when the round
    made no performance claim, ``gate.json`` when it made one.  Every arm that
    reads a verdict opens whichever file it finds; none asked whether a round
    filed both, so a directory could carry a rejection and an acceptance of the
    same run, and each reader would take the half it opened while the archive
    said two opposite things about one round.  Measured: 1531 gate directories
    exist, 1497 hold a ``no_gate.json``, 34 hold a ``gate.json``, and none holds
    both.

    Not judged: the 42 directories with neither file (40 hold only a
    ``comparison.json`` and 2 are empty) -- a missing verdict is what the arms
    that require one report, not two verdicts contradicting each other.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for folder in sorted(p for p in gates.iterdir() if p.is_dir()):
        if (folder / "no_gate.json").is_file() and (folder / "gate.json").is_file():
            bad.append(
                f"gates/{folder.name}/ files both no_gate.json and gate.json: a round "
                f"that made no performance claim and one that made it cannot be the same "
                f"round, and a reader that opens one half cannot see the other"
            )
    return bad


def _no_gate_round_files_no_measurement_unbound(root) -> list[str]:
    """A round that made no performance claim files no measurement.

    ``gates/<run>/no_gate.json`` is a round's own statement that it burned no
    gate: nothing was timed, so there is no ``perf_index`` to read.
    ``comparison.json`` is the other thing entirely -- the measured artifact the
    trend page and the dashboard plot a point from.  One arm reads that a round
    files only one verdict; none asked whether a round that declared no claim
    also filed the measurement it says it never took, so a point could enter the
    curve under a receipt that denies it.  Measured: 1498 rounds carry a
    ``no_gate.json`` and none of them carries a ``comparison.json``.

    Not judged: the 40 directories that hold a ``comparison.json`` and no
    verdict at all -- a measurement without its receipt is the missing-verdict
    question those arms ask, not a round claiming it measured nothing.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for folder in sorted(p for p in gates.iterdir() if p.is_dir()):
        if not (folder / "no_gate.json").is_file():
            continue
        if (folder / "comparison.json").is_file():
            bad.append(
                f"gates/{folder.name}/ files a no_gate.json and a comparison.json: the "
                f"round says it burned no gate and still carries the measurement a gate "
                f"produces, so a point can enter the curve under a receipt that denies it"
            )
    return bad


def _gate_round_files_the_measurement_it_judged_unbound(root) -> list[str]:
    """A round that burned a gate files the measurement that gate produced.

    ``gates/<run>/gate.json`` is a round reporting on a performance claim: it
    names the index the gate reached and whether it cleared the bar.
    ``comparison.json`` is the measurement behind that number -- the per-case
    ratios, the accuracy pass and the rounds the index is recomputed from.  The
    arms that read a verdict read its receipt fields; none asked whether the
    measurement its verdict rests on is filed beside it, so a round could report
    that a gate passed while carrying nothing a reader could recompute the
    number from.  Measured: 34 rounds file a ``gate.json`` and all 34 file the
    ``comparison.json`` their verdict was read off.

    Not judged: the 40 directories that hold a ``comparison.json`` and no verdict
    at all -- a measurement without a receipt is the question the missing-verdict
    arms ask, and a ``no_gate`` round carrying no measurement is what the
    no-claim arm judges.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for folder in sorted(p for p in gates.iterdir() if p.is_dir()):
        if not (folder / "gate.json").is_file():
            continue
        if (folder / "comparison.json").is_file():
            continue
        bad.append(
            f"gates/{folder.name}/ files a gate.json and no comparison.json: the round "
            f"reports the index a gate reached and carries no measurement a reader could "
            f"recompute that number from"
        )
    return bad


def _retries_are_numbered_from_two_without_gaps_unbound(root) -> list[str]:
    """A run's retries are numbered from two, without gaps.

    A round that is abandoned and run again files its second attempt as
    ``gates/<run>-r2/``, its third as ``-r3``.  The number is what tells a
    reader how many times the round was tried and whether an attempt in the
    middle is missing; nothing read the sequence, so a directory could be filed
    ``-r1`` (a first attempt dressed as a rerun, counted twice) or a run could
    jump from ``-r2`` to ``-r4`` (an attempt nobody filed).  Measured: 203 retry
    directories exist, none carries attempt number one, and every run's attempts
    run 2, 3, ... with no gap.

    Not judged: the plain ``<run>/`` directory a retry retries -- two runs in the
    archive have no plain record at all, and whether every round must file its
    first attempt is a question about a round that never filed one, not about
    how the retries that were filed are numbered.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    attempts: dict[str, set] = {}
    retried_attempt = re.compile(r"(\d{6})-r(\d+)")
    for folder in sorted(p for p in gates.iterdir() if p.is_dir()):
        found = retried_attempt.fullmatch(folder.name)
        if not found:
            continue
        run, attempt = found.group(1), int(found.group(2))
        attempts.setdefault(run, set()).add(attempt)
        if attempt < 2:
            bad.append(
                f"gates/{folder.name}/ is filed as attempt {attempt}: a first attempt is "
                f"the plain <run>/ directory, so numbering it as a retry makes a reader "
                f"count one round twice"
            )
    for run, seen in sorted(attempts.items()):
        wanted = set(range(2, max(seen) + 1))
        for missing in sorted(wanted - seen):
            bad.append(
                f"gates/{run}-r{missing}/ is missing: the run's retries are filed "
                f"{sorted(seen)} and a gap is an attempt nobody filed, which a reader "
                f"counting attempts reads as a lower number of tries than were made"
            )
    return bad


def _base_sha_is_a_commit_the_archive_holds_unbound(root) -> list[str]:
    """The base a round branched from must be a commit this clone can open.

    Every ledger row stamps ``base_sha``: the ``prerelease`` tip the round cut its
    branch from.  The landed commit a decision names is opened by its own arm, and
    the publish stamps are opened by theirs -- ``base_sha`` was the one object name
    on a row that no arm ever resolved, so a row could claim it started from a sha
    the archive does not hold (a typo, or a commit from another clone) and the
    comparison it reports would have no reference point at all while every reader
    stayed green.  Measured: 258 rows carry a hexadecimal ``base_sha``, all 258
    open in this clone.

    Not judged: a row with no ``base_sha``, a blank value, the word markers older
    rounds wrote instead of a sha (``PENDING``) -- a missing pointer rather than a
    broken one -- and a ledger file whose shape is not an object at all, which is
    ``ledger_integrity``'s finding.
    """
    bad: list[str] = []
    try:
        probe = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--git-dir"],
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.SubprocessError):
        return bad
    if probe.returncode != 0:
        return bad
    hexish = re.compile(r"[0-9a-f]{7,40}")
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    seen: dict[str, bool] = {}
    for path in sorted(ledger.glob("*.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            # A list-shaped ledger file is refused as a row by ledger_integrity;
            # here it is not a row at all, so there is no base_sha to open.
            continue
        for row in (doc,):
            base = row.get("base_sha")
            if not (isinstance(base, str) and hexish.fullmatch(base.strip())):
                continue
            base = base.strip()
            if base not in seen:
                seen[base] = _commit_object_exists_here(root, base)
            if not seen[base]:
                run = row.get("run_id") or path.stem
                bad.append(
                    f"{run}: ledger base_sha {base!r} is not a commit this clone holds, "
                    "so the round's comparison has no reference point the archive can open"
                )
    return bad


def _changed_files_are_repo_relative_paths_unbound(root) -> list[str]:
    """A row's ``changed_files`` entries must be paths a reader can resolve in the tree.

    ``changed_files`` is the row's own account of what the cycle wrote; the arms
    that read it compare it with the timed path, the gate directory and the
    decision's landed files.  None of them read the entries as *paths*, so a row
    could file ``/data/home/lucasbai/code/mini-vllm/scripts/x.py``, ``./scripts/x.py``,
    ``scripts/../scripts/x.py`` or ``scripts\\x.py`` and every list-to-list
    comparison would still line up while the pointer stopped naming anything a
    reader of the archive can open.  Measured: 276 rows file a non-empty
    ``changed_files``, 2052 entries, all of them repo-relative paths.

    Not judged: a row without ``changed_files``, a blank list, and an entry that
    is not a string -- there is no path there to resolve.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        listed = doc.get("changed_files")
        if not isinstance(listed, list):
            continue
        for entry in listed:
            if not isinstance(entry, str):
                continue
            if not entry.strip():
                bad.append(
                    f"{path.stem}: changed_files carries a blank entry, which names no file"
                )
            elif entry.startswith("/"):
                bad.append(
                    f"{path.stem}: changed_files entry {entry!r} is an absolute path, "
                    "which resolves to nothing inside the archive"
                )
            elif ".." in entry.split("/"):
                bad.append(
                    f"{path.stem}: changed_files entry {entry!r} walks out of the tree "
                    "with a '..' segment"
                )
            elif entry.startswith("./"):
                bad.append(
                    f"{path.stem}: changed_files entry {entry!r} is written relative to "
                    "the current directory, not to the repository root"
                )
            elif "\\" in entry:
                bad.append(
                    f"{path.stem}: changed_files entry {entry!r} uses backslashes, so it "
                    "names no path on this tree"
                )
    return bad


def _gate_flags_name_the_standard_checks_unbound(root) -> list[str]:
    """Every row's ``gates`` must be the standard seven checks, boolean or null.

    ``gates`` is the row's per-check square: G0_scope through G6_merge, each true,
    false or null.  The verifier reads the square of *the row it is asked to
    judge* -- it refuses a missing check name and refuses a true square on an
    accepted row -- but nothing reads the flags of the whole archive, so an
    archived row can carry a renaming (``G2_acc``), a dropped check, or a value
    written as a string and every archive-wide walk stays green while the row's
    own account of which checks ran is not the vocabulary the rest of the file
    is written in.  Measured: 1578 rows carry ``gates``, all 1578 carry exactly
    the seven names, and every value is true, false or null.

    Not judged: a row without a ``gates`` block, a block that is not a mapping,
    and an empty square -- none of them records a flag, so there is no
    vocabulary there to read (the verifier's per-row check owns the row it is
    asked to judge).
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        flags = doc.get("gates")
        if not isinstance(flags, dict) or not flags:
            # An empty square records nothing, which is the same absence as a row
            # written before the field existed; there is no vocabulary to read.
            continue
        run = doc.get("run_id") or path.stem
        extra = sorted(set(flags) - GATES)
        missing = sorted(GATES - set(flags))
        if extra:
            bad.append(
                f"{run}: gates carries {extra} beside the standard seven checks, so "
                "the row names a check no other row names"
            )
        if missing:
            bad.append(
                f"{run}: gates is missing {missing}, so the row does not record "
                "whether those checks ran"
            )
        for name, value in flags.items():
            if value is not None and not isinstance(value, bool):
                bad.append(
                    f"{run}: gates[{name!r}] is {value!r}, which is neither a verdict "
                    "nor an unfilled square"
                )
    return bad


def _gate_round_verdict_is_the_measurement_beside_it_unbound(root) -> list[str]:
    """A gate round's verdict must be the verdict its own measurement produces.

    ``gates/<run>/gate.json`` is the round's word on itself: the ``perf_index``
    it was judged on and whether it ``passed``.  ``comparison.json`` beside it is
    the measurement those two numbers came out of.  The arm that requires the
    measurement to be there checks only that it exists; the arms that read a
    comparison read its own arithmetic.  Nothing put the verdict and the
    measurement side by side, so a round could archive a green square over a
    measurement that says otherwise, and the two files a reader would compare
    would disagree while every arm stayed green.  Measured: 34 gate rounds carry
    both files and both numbers, all 34 agree on ``perf_index`` to six decimals
    and on ``passed``.

    Not judged: a gate round without a comparison (the arm that requires one
    reports it), a comparison whose ``perf_index`` or ``passed`` is absent, and
    a verdict with no numeric ``perf_index`` -- there is no number to compare.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/gate.json")):
        verdict = load(path)
        if not isinstance(verdict, dict):
            continue
        measured = load(path.parent / "comparison.json")
        if not isinstance(measured, dict):
            continue
        name = f"gates/{path.parent.name}/gate.json"
        stated = verdict.get("perf_index")
        computed = measured.get("perf_index")
        if isinstance(stated, (int, float)) and isinstance(computed, (int, float)):
            if abs(float(stated) - float(computed)) > 1e-6:
                bad.append(
                    f"{name} states perf_index={stated!r}, but the comparison beside it "
                    f"measured {computed!r}: the round judged a number it did not measure"
                )
        passed_here = verdict.get("passed")
        passed_there = measured.get("passed")
        if isinstance(passed_here, bool) and isinstance(passed_there, bool):
            if passed_here != passed_there:
                bad.append(
                    f"{name} states passed={passed_here!r}, but the comparison beside it "
                    f"says passed={passed_there!r}: the verdict is not the one the "
                    "measurement produced"
                )
    return bad


def _gate_round_accuracy_is_the_measurement_beside_it_unbound(root) -> list[str]:
    """A gate round's accuracy square must be the accuracy its measurement used.

    ``gates/<run>/gate.json`` repeats the accuracy the round was judged with --
    ``passed``, ``exact``, ``total`` -- beside ``comparison.json``, which is the
    measurement those counts came out of.  The accuracy arms read the comparison's
    own embedded block, its artifact, the ledger's copy and the dashboard's copy;
    none reads the verdict's copy, so a gate round could carry a green accuracy
    square over a measurement that recorded a wrong token, and the two files a
    reader compares for the number would disagree while every arm stayed green.
    Measured: 34 gate rounds carry both blocks, and all 34 agree on ``passed``,
    ``exact`` and ``total``.

    Not judged: a gate round without a comparison, a missing accuracy block on
    either side, and a field the verdict's copy does not state -- there is no
    square there to compare.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/gate.json")):
        verdict = load(path)
        if not isinstance(verdict, dict):
            continue
        measured = load(path.parent / "comparison.json")
        if not isinstance(measured, dict):
            continue
        stated = verdict.get("accuracy")
        computed = measured.get("accuracy")
        if not (isinstance(stated, dict) and isinstance(computed, dict)):
            continue
        name = f"gates/{path.parent.name}/gate.json"
        for field in ("passed", "exact", "total"):
            here = stated.get(field)
            there = computed.get(field)
            if here is None or there is None:
                continue
            if isinstance(here, bool) or isinstance(there, bool):
                if here is not there:
                    bad.append(
                        f"{name} states accuracy.{field}={here!r}, but the comparison "
                        f"beside it recorded {there!r}: the accuracy square is not the "
                        "one the measurement produced"
                    )
                continue
            if isinstance(here, (int, float)) and isinstance(there, (int, float)):
                if here != there:
                    bad.append(
                        f"{name} states accuracy.{field}={here!r}, but the comparison "
                        f"beside it recorded {there!r}: the accuracy square is not the "
                        "one the measurement produced"
                    )
    return bad


def _gate_round_measures_the_base_it_branched_from_unbound(root) -> list[str]:
    """A gate round must measure from the commit it branched from, in this clone.

    ``gates/<run>/gate.json`` stamps ``base_sha`` -- the ``prerelease`` tip the
    round cut its branch from -- and the ``comparison.json`` beside it names the
    ``baseline.sha`` it measured "before" plus the ``candidate.sha`` it measured
    "after".  The arms that read a comparison read its arithmetic, its
    configuration and the identity strings of its two sides; none put the
    verdict's base next to the baseline it measured, and none opened those two
    commits, so a round could report a ratio against a baseline that is not the
    state it started from -- or against a commit this clone no longer holds --
    while every arm stayed green.  Measured: 34 gate rounds stamp a base_sha and
    all 34 name exactly the baseline their comparison measured; 132 distinct
    commits are cited across those comparisons' two sides and every one opens
    here.

    Not judged: a gate round without a comparison or without a base_sha, a
    baseline whose ``sha`` is absent, a citation that is not a hexadecimal
    object name (the identity arms read those), rows outside a git checkout, and
    a commit this clone does not hold when the base is the only citation --
    the object's absence is reported once, against the citation that names it.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    hexish = re.compile(r"[0-9a-f]{7,40}")
    try:
        probe = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--git-dir"],
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.SubprocessError):
        return bad
    in_repo = probe.returncode == 0
    seen: dict[str, bool] = {}
    for path in sorted(gates.glob("*/gate.json")):
        verdict = load(path)
        if not isinstance(verdict, dict):
            continue
        measured = load(path.parent / "comparison.json")
        if not isinstance(measured, dict):
            continue
        name = f"gates/{path.parent.name}/gate.json"
        base = verdict.get("base_sha")
        baseline = measured.get("baseline")
        if isinstance(base, str) and isinstance(baseline, dict):
            stated = baseline.get("sha")
            if isinstance(stated, str) and hexish.fullmatch(base.strip()) and hexish.fullmatch(stated.strip()):
                base, stated = base.strip(), stated.strip()
                if not (stated == base or stated.startswith(base) or base.startswith(stated)):
                    bad.append(
                        f"{name} branched from base_sha={base!r}, but its comparison "
                        f"measured the baseline {stated!r}: the ratio is against a state "
                        "the round did not start from"
                    )
        if not in_repo:
            continue
        for side in ("baseline", "candidate"):
            block = measured.get(side)
            if not isinstance(block, dict):
                continue
            for key in ("sha", "commit", "rev"):
                cited = block.get(key)
                if not (isinstance(cited, str) and hexish.fullmatch(cited.strip())):
                    continue
                cited = cited.strip()
                if cited not in seen:
                    seen[cited] = _commit_object_exists_here(root, cited)
                if not seen[cited]:
                    bad.append(
                        f"{name} measures the {side} at {cited!r}, which is not a commit "
                        "this clone holds: the number was taken against a state no reader "
                        "can open"
                    )
    return bad


PYTEST_SCOPE_GRANDFATHERED = {"105130", "112445"}


def _pytest_scope_file_names_its_own_round_unbound(root) -> list[str]:
    """The scope file a round ran has to be that round's own scope file.

    ``gates/<run>/pytest.json`` records ``scope_file`` -- the path the round
    handed to pytest -- and the readers that open it bind its counts, its
    command and the files it lists, never the path against the round's own
    name.  A round that re-runs the previous cycle's scope file reports a count
    for somebody else's slice under its own id, and every reader that compares
    a count to the artifact still agrees.

    Read one relation: the scope file's basename must carry the round's id, and
    a retry ``NNNNNN-rN`` may use the file named for the id it retries.

    Measured: 168 archived rounds name a scope file, 166 carry their own id, and
    two re-ran another cycle's slice -- ``105130`` ran ``scope103158.txt`` and
    ``112445`` ran ``scope110539.txt``.  Those two are grandfathered by value.

    Not judged: a directory with no ``pytest.json``, a ``scope_file`` that is
    not a string or is blank, and the older records that count files without
    naming a scope file at all.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for directory in sorted(p for p in gates.iterdir() if p.is_dir()):
        artifact = directory / "pytest.json"
        if not artifact.is_file():
            continue
        payload = load(artifact)
        if not isinstance(payload, dict):
            continue
        stated = payload.get("scope_file")
        if not isinstance(stated, str) or not stated.strip():
            continue
        run = directory.name
        if run in PYTEST_SCOPE_GRANDFATHERED:
            continue
        base = run.split("-r")[0]
        stated = stated.strip()
        if run in stated or (base and base in stated):
            continue
        bad.append(
            f"gates/{run}/pytest.json ran {stated.strip()!r}, which is not this "
            f"round's scope file"
        )
    return bad


def _row_base_sha_is_the_base_its_verdict_names_unbound(root) -> list[str]:
    """A row's ``base_sha`` has to be the base its own verdict names.

    The base is written twice for every modern round: once in the ledger row
    that registers it and once in the verdict artifact beside it
    (``no_gate.json`` or ``gate.json``).  The readers that open the row bind its
    kind, its performance index and its suite to the artifact, and the readers
    that open the artifact bind its base to the measurement next to it -- no arm
    read the two bases against each other.  A row may then register a round as
    branched from one commit while the artifact it cites records another, and
    every one of those readers stays green.

    Read one relation: where both sides state a non-blank string, the two must
    name the same commit (a short sha is a prefix of the long one, as elsewhere
    in this archive).

    Measured: 130 rows state a base on both sides, and every one of them names
    the base its verdict names.

    Not judged: 1257 older rows that never carried ``base_sha`` (the field
    arrives late in the schema), a row with no verdict artifact, a verdict that
    states no base, and either side stating something that is not a string.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not ledger.is_dir() or not gates.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        stated = row.get("base_sha")
        if not isinstance(stated, str) or not stated.strip():
            continue
        run = path.stem
        artifact = None
        for name in ("no_gate.json", "gate.json"):
            candidate = gates / run / name
            if candidate.is_file():
                artifact = (name, load(candidate))
                break
        if artifact is None or not isinstance(artifact[1], dict):
            continue
        name, record = artifact
        named = record.get("base_sha")
        if not isinstance(named, str) or not named.strip():
            continue
        mine = stated.strip()
        theirs = named.strip()
        if mine.startswith(theirs) or theirs.startswith(mine):
            continue
        bad.append(
            f"{run}: the row says base_sha {mine!r} but its {name} says {theirs!r}"
        )
    return bad


def _pytest_passed_is_not_below_its_own_baseline_unbound(root) -> list[str]:
    """A round's suite cannot pass fewer tests than the baseline it declares.

    ``gates/<run>/pytest.json`` states two counts: the suite the round measured
    (``passed``) and the number it treats as the line it must not cross
    (``baseline.passed``).  The readers that open it bind its counts to the
    ledger row, to the verdict and to the files it lists -- none reads the two
    counts inside one record.  A round can then delete tests, measure a smaller
    suite and still file a record whose own numbers say it went backwards, and
    every count-vs-row reader stays green because both counts are reported
    faithfully.

    Read one relation: where both are integers, ``passed`` may not be smaller
    than ``baseline.passed``.  Equal is fine -- a no-gate round adds one module
    and measures the same suite size class, and a retry may legitimately land on
    the number it started from.

    Measured: 167 archived rounds state both counts, and every one of them
    measured at least the baseline it declares.

    Not judged: a record with no ``pytest.json``, either count missing, not an
    integer, or a boolean (``True`` is 1 in Python and would make a nonsense
    pair compare equal).
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for directory in sorted(p for p in gates.iterdir() if p.is_dir()):
        artifact = directory / "pytest.json"
        if not artifact.is_file():
            continue
        payload = load(artifact)
        if not isinstance(payload, dict):
            continue
        passed = payload.get("passed")
        baseline = payload.get("baseline")
        if isinstance(passed, bool) or not isinstance(passed, int):
            continue
        if not isinstance(baseline, dict):
            continue
        floor = baseline.get("passed")
        if isinstance(floor, bool) or not isinstance(floor, int):
            continue
        if passed < floor:
            bad.append(
                f"gates/{directory.name}/pytest.json passed {passed} test(s) after "
                f"declaring a baseline of {floor}"
            )
    return bad


DECISION_CONTRADICTION_GRANDFATHERED = {"004012", "013036", "023039"}


def _decision_does_not_both_approve_and_reject_a_proposal_unbound(root) -> list[str]:
    """One proposal cannot be the approved one and a rejected one at once.

    ``gates/<run>/proposals_decision.json`` names the proposal the TL approved
    (``approved``, an id or a record carrying one) and the proposals it refused
    (``rejected``, a list of records).  The arms that read this file bind its
    members to the proposals filed beside it and its approval to the receipt the
    verdict repeats -- none read the two lists against each other, so a record
    can approve one id and refuse the same id in the same breath, and each list
    still reads correctly on its own.

    Read one relation: no id refused is the id approved.  Only where the
    approved side names a non-blank string and the rejected side is a list of
    records; the same id spelled with surrounding space is the same id.

    Measured: 322 archived decisions name an approved id beside a rejected list,
    and three refuse the very id they approve -- ``004012`` (``004012-p8``),
    ``013036`` (``013036-r8``) and ``023039`` (``023039-r6``).  Those three are
    grandfathered by value, which is the honest reading of a record that cannot
    be rewritten: the round approved a proposal and then listed it among the
    ones it dropped.

    Not judged: a decision that approves nobody, a rejected side that is not a
    list, records in that list that carry no id, and an id that is not a string.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for directory in sorted(p for p in gates.iterdir() if p.is_dir()):
        artifact = directory / "proposals_decision.json"
        if not artifact.is_file():
            continue
        payload = load(artifact)
        if not isinstance(payload, dict):
            continue
        approved = payload.get("approved")
        named = approved.get("id") if isinstance(approved, dict) else approved
        if not isinstance(named, str) or not named.strip():
            continue
        rejected = payload.get("rejected")
        if not isinstance(rejected, list):
            continue
        run = directory.name
        if run in DECISION_CONTRADICTION_GRANDFATHERED:
            continue
        wanted = named.strip()
        for entry in rejected:
            if not isinstance(entry, dict):
                continue
            refusal = entry.get("id")
            if not isinstance(refusal, str) or not refusal.strip():
                continue
            if refusal.strip() != wanted:
                continue
            bad.append(
                f"gates/{run}/proposals_decision.json approves {wanted!r} and "
                f"also lists it among the proposals it rejected"
            )
            break
    return bad


def _pytest_run_id_is_the_round_its_verdict_names_unbound(root) -> list[str]:
    """The pytest record and the verdict in one directory must name one round.

    ``gates/<run>/`` holds two records that each stamp ``run_id``: the pytest
    record of what the round ran and the verdict (``no_gate.json`` or
    ``gate.json``) registering what it decided.  The arms that open either file
    bind its own ``run_id`` to the directory name -- each half is checked
    against the folder, never against the sibling -- so a directory can hold a
    pytest record for this round and a verdict copied from the round before,
    and both keep reading correctly.

    Read one relation: where both files state a non-blank string, the two must
    name the same id.  Surrounding space is not a difference.

    Measured: 257 gate directories state a run id on both sides, and every pair
    names the same round.

    Not judged: a directory that holds only one of the two files, either side
    missing the field or writing something that is not a string, and a blank id
    (``""`` would make a blank verdict and a missing field compare equal).
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for directory in sorted(p for p in gates.iterdir() if p.is_dir()):
        pytest_path = directory / "pytest.json"
        if not pytest_path.is_file():
            continue
        record = load(pytest_path)
        if not isinstance(record, dict):
            continue
        stated = record.get("run_id")
        if not isinstance(stated, str) or not stated.strip():
            continue
        for name in ("no_gate.json", "gate.json"):
            verdict_path = directory / name
            if not verdict_path.is_file():
                continue
            verdict = load(verdict_path)
            if not isinstance(verdict, dict):
                break
            named = verdict.get("run_id")
            if not isinstance(named, str) or not named.strip():
                break
            if named.strip() != stated.strip():
                bad.append(
                    f"gates/{directory.name}/pytest.json names {stated.strip()!r} "
                    f"but its {name} names {named.strip()!r}"
                )
            break
    return bad


def _artifact_cycle_and_run_id_name_the_same_round_unbound(root) -> list[str]:
    """One record may not call itself two different rounds.

    Every modern artifact under ``gates/<run>/`` stamps the round twice:
    ``run_id`` names it and ``cycle`` repeats it (``no_gate.json``,
    ``gate.json`` and ``pytest.json`` all carry both).  The arms that open these
    files bind each field to the directory name and to the sibling record --
    within one file the two spellings are never compared, so a record can name
    the round it belongs to in one field and a neighbouring cycle in the other
    and still pass every reader that looks at either field alone.

    Read one relation per file: where both are non-blank strings, they must name
    the same id.  Surrounding space is not a difference.

    Measured: 336 archived artifacts carry both fields, and every one of them
    names the same round with both.

    Not judged: an artifact carrying only one of the two spellings (older
    records write ``run_id`` alone), either field blank or not a string, and a
    file that is not a JSON object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for name in ("no_gate.json", "gate.json", "pytest.json"):
        for artifact in sorted(gates.glob(f"*/{name}")):
            payload = load(artifact)
            if not isinstance(payload, dict):
                continue
            run_id = payload.get("run_id")
            cycle = payload.get("cycle")
            if not isinstance(run_id, str) or not run_id.strip():
                continue
            if not isinstance(cycle, str) or not cycle.strip():
                continue
            if run_id.strip() != cycle.strip():
                bad.append(
                    f"gates/{artifact.parent.name}/{name} names run_id "
                    f"{run_id.strip()!r} but cycle {cycle.strip()!r}"
                )
    return bad


_ARCHIVE_CLOCK = timezone(timedelta(hours=8))
LEDGER_CLOCK_GRANDFATHERED = {"160133", "162206", "163340"}
LEDGER_CLOCK_EARLY_SLACK_S = 120
LEDGER_CLOCK_LATE_SLACK_S = 3 * 3600


def _ledger_created_at_falls_inside_its_round_unbound(root) -> list[str]:
    """A round's row may not be dated outside the window its own id opens.

    ``benchmarks/ledger/<run>.json`` carries two spellings of when the round
    happened: ``run_id`` is the clock time the guard handed out (``HHMMSS``) and
    ``created_at`` is the stamp the row was written with.  The row-level arms
    read ``created_at`` for ordering against boards and versions, and the run-id
    arms read ``run_id`` for identity, so nothing compared the two to each other:
    a row could claim round ``093000`` while being stamped hours earlier or a
    whole day later, and every reader that trusted one field would still agree
    with itself.

    Read one relation per row: ``created_at`` must fall in
    ``[run start - 2 min, run start + 3 h]``.  The window is deliberately wide --
    a row is filed after the gate, the suite slice and the publish, and slow
    rounds legitimately land hours after the guard opens them.  Midnight is
    handled by comparing the two clock times modulo a day.

    Measured: 1420 rows carry both a six-digit ``run_id`` and a parseable
    ``created_at``; 1417 fall inside the window and three are backfilled under a
    single later stamp (``160133``, ``162206``, ``163340`` -- all written at
    ``2026-12-21T15:37:10`` with their work already merged by other rounds),
    which is how they are grandfathered.

    Not judged: a row without ``created_at``, a ``run_id`` that is not six digits
    (retry ids such as ``012003-r2`` carry the base id and are matched by it), a
    stamp that will not parse, and a file that is not a JSON object.  Stamps are
    compared on the archive's ``+08:00`` clock, so a ``Z`` stamp and a naive
    legacy stamp are read on the same clock as the run id.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for row in sorted(ledger.glob("*.json")):
        payload = load(row)
        if not isinstance(payload, dict):
            continue
        run_id = payload.get("run_id")
        if not isinstance(run_id, str):
            run_id = row.stem
        run_id = run_id.strip().split("-")[0]
        if len(run_id) != 6 or not run_id.isdigit():
            continue
        stamp = payload.get("created_at")
        if not isinstance(stamp, str) or not stamp.strip():
            continue
        text = stamp.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        elif len(text) >= 5 and text[-5] in "+-" and text[-3] != ":":
            text = text[:-2] + ":" + text[-2:]
        try:
            created = datetime.fromisoformat(text)
        except ValueError:
            continue
        if created.tzinfo is None:
            created = created.replace(tzinfo=_ARCHIVE_CLOCK)
        else:
            created = created.astimezone(_ARCHIVE_CLOCK)
        start = created.replace(
            hour=int(run_id[:2]), minute=int(run_id[2:4]), second=int(run_id[4:])
        )
        lag = (created - start).total_seconds()
        if lag < -12 * 3600:
            lag += 24 * 3600
        elif lag > 12 * 3600:
            lag -= 24 * 3600
        if -LEDGER_CLOCK_EARLY_SLACK_S <= lag <= LEDGER_CLOCK_LATE_SLACK_S:
            continue
        if row.stem in LEDGER_CLOCK_GRANDFATHERED:
            continue
        bad.append(
            f"ledger/{row.stem}.json is stamped {stamp.strip()!r}, "
            f"{int(lag)}s from the {run_id} round its run_id opens"
        )
    return bad


LEDGER_FOREIGN_RECEIPT_GRANDFATHERED = {"160133", "162206", "163340"}


def _ledger_row_cites_a_receipt_from_its_own_round_unbound(root) -> list[str]:
    """A row must point at the receipt filed for the round it records.

    ``benchmarks/ledger/<run>.json`` states where the round's evidence lives in
    ``gate_artifact``, a path of the shape
    ``benchmarks/results/gates/<run>/no_gate.json``.  The artifact arms start
    from the directory and read outwards (does the dir name a round, does the
    verdict beside it agree with the row); the row arms read the row's own
    fields and never follow the pointer.  So a row could cite a neighbouring
    round's receipt -- the work of another cycle -- and every reader that opens
    the cited file, or the row, would find a consistent story on its own.

    Read one relation per row: the directory the pointer names must be the
    round id in the row's file name (a retry keeps its base id, so
    ``012003-r2.json`` may cite ``gates/012003-r2/`` or ``gates/012003/``).
    A pointer into a differently named directory is still honest when the cited
    document states the row's own round in ``run_id`` or ``cycle`` -- the receipt
    names itself, so the reader can follow it back; the arm reads that field
    before reporting.

    Measured: 1528 rows point into a ``gates/<dir>/`` path, and 1525 point at
    their own round.  The three that do not -- ``160133``, ``162206`` and
    ``163340`` -- are rows written in one batch that all cite ``gates/153703``,
    the round whose merged work they record; they are grandfathered here and in
    the clock-window arm that found the same three.

    Not judged: a row without a ``gate_artifact``, a pointer that does not go
    through ``gates/``, one whose target directory is absent from the path, a
    path with no directory at all, a cited file that is missing or unreadable,
    and a row that is not a JSON object.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for row in sorted(ledger.glob("*.json")):
        payload = load(row)
        if not isinstance(payload, dict):
            continue
        pointer = payload.get("gate_artifact")
        if not isinstance(pointer, str) or not pointer.strip():
            continue
        parts = [part for part in pointer.strip().split("/") if part]
        if "gates" not in parts:
            continue
        where = parts.index("gates")
        if where + 1 >= len(parts):
            continue
        cited = parts[where + 1]
        own = row.stem
        base = own.split("-")[0]
        if cited in (own, base):
            continue
        receipt = load(Path(root) / pointer.strip())
        if isinstance(receipt, dict):
            names = receipt.get("run_id")
            if not isinstance(names, str) or not names.strip():
                names = receipt.get("cycle")
            if isinstance(names, str) and names.strip() in (own, base):
                continue
        if own in LEDGER_FOREIGN_RECEIPT_GRANDFATHERED:
            continue
        bad.append(
            f"ledger/{own}.json cites gates/{cited}/ for its evidence, "
            f"which is another round's receipt"
        )
    return bad


LEDGER_SUITE_ECHO_GRANDFATHERED = LEDGER_FOREIGN_RECEIPT_GRANDFATHERED


def _ledger_row_suite_matches_the_record_beside_its_receipt_unbound(root) -> list[str]:
    """A row's suite counts must be the counts filed beside the receipt it cites.

    One arm already compares a row's ``test_suite`` to an artifact -- but only
    when the row carries an explicit ``test_suite.artifact`` pointer, which most
    rows do not: they name the round through ``gate_artifact`` alone, and the
    suite record sits in that same directory as ``pytest.json``.  So for the bulk
    of the archive nothing tied the numbers a row reports to the record in its own
    run directory, and a row could claim a green slice while the ``pytest.json``
    beside its receipt reported failures.

    Read one relation per row: take the parent directory of ``gate_artifact``,
    open the ``pytest.json`` filed there, and compare the counts both sides state
    as integers (``passed``, ``failed``, ``files``).  A count only one side states
    is not a difference.

    Measured: 255 rows resolve to a sibling ``pytest.json`` and state ``passed``
    and ``failed``; 252 repeat both exactly, and the 31 that also state ``files``
    repeat it too.  The three exceptions -- ``160133``, ``162206`` and ``163340``
    -- are the batch-written rows that record the work of round ``153703`` and
    cite its receipt, so their own suite counts legitimately describe a different
    run; they are grandfathered under the same set as the receipt-ownership arm.

    Not judged: a row without ``gate_artifact`` or ``test_suite``, a cited
    directory with no ``pytest.json``, a record that will not parse or is not a
    mapping, a count that is not an integer (booleans included), and a row that
    is not a JSON object.
    """
    bad: list[str] = []
    base = Path(root)
    for path in sorted((base / "benchmarks" / "ledger").glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        suite = row.get("test_suite")
        pointer = row.get("gate_artifact")
        if not isinstance(suite, dict) or not isinstance(pointer, str) or not pointer.strip():
            continue
        where = (base / pointer.strip()).parent / "pytest.json"
        if not where.is_file():
            continue
        record = load(where)
        if not isinstance(record, dict):
            continue
        if path.stem in LEDGER_SUITE_ECHO_GRANDFATHERED:
            continue
        for key in ("passed", "failed", "files"):
            claimed = suite.get(key)
            filed = record.get(key)
            if not isinstance(claimed, int) or isinstance(claimed, bool):
                continue
            if not isinstance(filed, int) or isinstance(filed, bool):
                continue
            if claimed != filed:
                bad.append(
                    f"ledger/{path.stem}.json reports {key}={claimed} but the "
                    f"pytest.json beside its receipt records {filed}"
                )
    return bad


def _runbook_section_names_the_suite_it_measured_unbound(root) -> list[str]:
    """A section's slice size must be the file count its run recorded.

    Closing sections state the suite they ran in Chinese prose -- "切片 N 个文件"
    -- next to the round they close, and the same number is written down in
    ``gates/<run>/pytest.json`` as ``files``.  The arm that reads the prose reads
    only the English "N passed / M failed" pair, so the slice size was never
    bound to anything: a section could claim a 274-file slice over a run that
    measured 271, and the heading, the files and the pass count would all still
    check out.

    Read one relation per section: where the body names a six-digit round (a
    retry section names its base round) and states a slice size, that size must
    equal the ``files`` its ``pytest.json`` records.

    Measured: 222 sections state a slice size beside a run that has a
    ``pytest.json``, and every one of them matches the recorded file count.

    Not judged: a section that states no slice size, one that names no round, a
    run with no ``pytest.json``, and a record whose ``files`` is not an integer.
    """
    bad: list[str] = []
    runbook = Path(root) / "docs" / "CYCLE_RUNBOOK.md"
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not runbook.is_file() or not gates.is_dir():
        return bad
    try:
        text = runbook.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return bad
    sections = re.findall(r"^##\s+(\d+\.\d+)(.*?)$([\s\S]*?)(?=^##\s+\d+\.\d+|\Z)",
                          text, re.M)
    named = re.compile(r"第\s*(\d{6})(?:-r\d+)?\s*轮")
    sliced = re.compile(r"切片\s*(\d+)\s*个文件")
    for number, heading, body in sections:
        stated = sliced.search(body)
        if not stated:
            continue
        run_id = named.search(heading + body)
        if not run_id:
            continue
        record = gates / run_id.group(1) / "pytest.json"
        if not record.is_file():
            continue
        payload = load(record)
        if not isinstance(payload, dict):
            continue
        files = payload.get("files")
        if not isinstance(files, int) or isinstance(files, bool):
            continue
        claimed = int(stated.group(1))
        if claimed != files:
            bad.append(
                f"runbook section {number} states a {claimed}-file slice for "
                f"round {run_id.group(1)}, whose pytest.json records {files}"
            )
    return bad


ARTIFACT_PASSED_VERBS = {"accepted", "passed"}


def _artifact_passed_matches_its_own_verdict_unbound(root) -> list[str]:
    """An artifact's ``passed`` flag must agree with the verdict it states.

    ``gates/<run>/no_gate.json`` and ``gate.json`` say how the round ended twice:
    ``passed`` is a boolean and ``decision`` is the word (``accepted``,
    ``rejected``, ``timeout``...).  One arm binds the word to the ledger row and
    another reads the gate's own measurements, but nothing compared the boolean
    to the word *inside the same file*, so a receipt could state
    ``"passed": true`` beside ``"decision": "rejected"`` and each half would
    still be believed by the readers that follow it.

    Read one relation per artifact: a ``true`` flag needs an accepting head word
    and a ``false`` flag may not carry one.  Two words accept -- ``accepted`` is
    the current spelling and ``passed`` is how two older receipts (082254,
    091641) wrote the same outcome -- and only the head word is read, since
    sixteen artifacts append prose after it.

    Measured: 1352 artifacts state both fields and every one of them agrees.

    Not judged: an artifact with no ``decision``, a ``passed`` that is not a
    boolean (some older receipts write the verdict as a string), a blank
    decision, and a file that is not a JSON object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for artifact in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        payload = load(artifact)
        if not isinstance(payload, dict):
            continue
        passed = payload.get("passed")
        verdict = payload.get("decision")
        if not isinstance(passed, bool):
            continue
        if not isinstance(verdict, str) or not verdict.strip():
            continue
        head = re.split(r"[\s(:\-\u2014,;]", verdict.strip(), maxsplit=1)[0].strip().lower()
        accepts = head in ARTIFACT_PASSED_VERBS
        if passed != accepts:
            bad.append(
                f"gates/{artifact.parent.name}/{artifact.name} states passed={passed} "
                f"beside decision {verdict.strip()!r}"
            )
    return bad


def _ledger_decision_names_the_receipt_kind_unbound(root) -> list[str]:
    """An accepted row must cite the gate receipt, a rejected one the tooling one.

    A round that runs the gate writes ``gate.json``; a round that makes no
    performance claim writes ``no_gate.json``.  The row states the outcome in
    ``decision`` and points at the receipt in ``gate_artifact``, and the arms
    that read either one stop there -- the kind arms read the row's ``kind``
    field against the directory, the verdict arm reads the row's word against
    the artifact's word.  Nothing tied the row's outcome to which of the two
    receipts it names, so a rejected round could cite ``gate.json`` -- evidence
    of a gate that ran and passed -- while every reader stayed green on its own
    half.

    Read one relation per row: ``accepted`` cites ``gate.json``; any other
    outcome (``rejected``, ``timeout``, ``inconclusive``) cites
    ``no_gate.json``.  Only a receipt with one of those two names is judged --
    the row's pointer is allowed to name another file entirely, and older rows
    that kept no receipt are not a claim about the gate.

    Measured: 1459 rows cite one of the two receipts and every one of them
    cites the receipt its outcome calls for.

    Not judged: a row without ``decision`` or ``gate_artifact``, a pointer that
    names neither receipt, a decision that is not a string, and a row whose
    body is not a JSON object.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        verdict = row.get("decision")
        pointer = row.get("gate_artifact")
        if not isinstance(verdict, str) or not verdict.strip():
            continue
        if not isinstance(pointer, str) or not pointer.strip():
            continue
        receipt = pointer.strip().rstrip("/").rsplit("/", 1)[-1]
        if receipt not in ("gate.json", "no_gate.json"):
            continue
        head = re.split(r"[\s(:\-\u2014,;]", verdict.strip(), maxsplit=1)[0].strip().lower()
        if head == "accepted":
            if receipt != "gate.json":
                bad.append(
                    f"ledger/{path.stem}.json is accepted but cites {receipt}, "
                    f"which records a round that made no gate claim"
                )
        elif receipt != "no_gate.json":
            bad.append(
                f"ledger/{path.stem}.json ended {head or verdict.strip()!r} but cites "
                f"gate.json, which records a gate that passed"
            )
    return bad


def _is_timed_path(entry: str) -> bool:
    """True when a repo-relative path sits under the timed path."""
    clean = entry.strip().lstrip("./")
    return clean.startswith(("mini_vllm/", "scripts/run_gate", "scripts/bench", "benchmarks/bench_"))


def _proposal_timed_claim_matches_its_own_files_unbound(root) -> list[str]:
    """A proposal's timed-path flag must agree with the files it lists.

    Every filed proposal states two things a reader trusts downstream: the
    ``files`` it means to write and whether any of them sits under the timed
    path (``timed_path_touched``).  The arms that read the flag compare it
    across the decision and the receipt, and the arms that read ``files`` check
    shape and membership, but nothing ever put the two halves of one proposal
    together -- so a proposal could declare ``timed_path_touched: false`` while
    listing ``mini_vllm/model.py``, and every reader stayed green on its own
    half while the round's read-only promise quietly rested on an unread field.

    Read one relation per proposal: when the flag is true at least one listed
    file must sit under the timed path, and when it is false none may.  The
    timed path is the one the runbook names: ``mini_vllm/``, ``scripts/run_gate*``,
    ``scripts/bench*`` and ``benchmarks/bench_*``.

    Measured: 108 proposals state the flag and a non-empty file list, and every
    one of them tells the truth about its own files.

    Not judged: a proposal without the flag or without a file list, a flag that
    is not a boolean, an empty file list, entries that are not paths, and a
    ``proposals.json`` whose body is not an object (the shared reader already
    refuses that shape).
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        filed = doc.get("proposals")
        if not isinstance(filed, (list, dict)):
            filed = doc.get("filed")
        if isinstance(filed, dict):
            filed = list(filed.values())
        if not isinstance(filed, list):
            continue
        for proposal in filed:
            if not isinstance(proposal, dict):
                continue
            claim = proposal.get("timed_path_touched")
            listed = proposal.get("files")
            if not isinstance(claim, bool) or not isinstance(listed, list):
                continue
            names = [f for f in listed if isinstance(f, str) and f.strip()]
            if not names:
                continue
            hits = [f for f in names if _is_timed_path(f)]
            who = proposal.get("id") or path.parent.name
            if claim and not hits:
                bad.append(
                    f"{path.parent.name}: {who} declares timed_path_touched=true "
                    f"but none of its files sits under the timed path"
                )
            elif not claim and hits:
                bad.append(
                    f"{path.parent.name}: {who} declares timed_path_touched=false "
                    f"but lists a timed file ({hits[0]})"
                )
    return bad


def _decision_lane_count_counts_its_filed_ids_unbound(root) -> list[str]:
    """A decision's ``lane_count`` must count the proposals it actually filed.

    Every decision states two accounts of the same round: the ``filed`` list of
    proposal ids the lanes submitted, and ``lane_count``, the number the
    decision maker read out of that list.  The arms that read ``filed`` check
    membership, uniqueness and the approval, and the arms that read floats and
    booleans check their own fields, but no arm ever read ``lane_count`` -- so a
    decision could say ``lane_count: 1`` over three filed ids, and the reviewer
    auditing whether a round really had the lanes it claims would read a number
    nothing else in the archive contradicts.

    Read one relation per decision: ``lane_count`` equals the number of ids in
    ``filed``.  Only a decision that states both is judged.

    Measured: 325 decisions state both, and every one of them counts the ids it
    lists.

    Not judged: a decision without ``filed`` or without ``lane_count``, a
    ``lane_count`` that is not an integer (a boolean is not a count), a
    ``filed`` that is not a list, and a body that is not a JSON object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals_decision.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        filed = doc.get("filed")
        count = doc.get("lane_count")
        if not isinstance(filed, list):
            continue
        if not isinstance(count, int) or isinstance(count, bool):
            continue
        if count != len(filed):
            bad.append(
                f"{path.parent.name}: lane_count says {count} but the decision "
                f"filed {len(filed)} proposal id(s)"
            )
    return bad


def _pytest_file_count_is_a_slice_the_tree_holds_unbound(root) -> list[str]:
    """A pytest record cannot have run more files than the tree contains.

    ``pytest.json.files`` is the size of the slice the round measured, and every
    other arm that reads it treats the number as an echo of a real run: the
    suite arms compare it to the receipt beside the record, the baseline arm
    compares it to the round it succeeded, the runbook arm to the paragraph that
    reports it.  None of them asked whether a tree with this many test files
    could have produced that slice at all, so a record could claim a hundred
    thousand files and every reader would keep agreeing with itself.

    Read one relation per record: ``files`` is no larger than the number of
    ``tests/test_*.py`` files the archive holds.  The comparison is a ceiling,
    not an equality -- a round is free to measure a subset (the earliest rounds
    did), and the slice has grown one module per cycle since.

    Measured: 150 records state a count, none exceeds the 772 test modules the
    tree holds, and the newest record sits at the tree's own size.

    Not judged: a record without ``files``, a value that is not an integer (a
    boolean is not a count), and a body that is not a JSON object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    tests = Path(root) / "tests"
    if not gates.is_dir() or not tests.is_dir():
        return bad
    held = sum(1 for _ in tests.glob("test_*.py"))
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        count = doc.get("files")
        if not isinstance(count, int) or isinstance(count, bool):
            continue
        if count > held:
            bad.append(
                f"{path.parent.name}: pytest.json claims {count} files but the "
                f"tree holds {held} test modules"
            )
    return bad


def _proposal_files_are_unique_unbound(root) -> list[str]:
    """A proposal's file list must not name the same path twice.

    ``files`` is the proposal's claim about what it would touch, and the
    decision maker reads that claim to check the round keeps one variable: the
    arms that read the list check its shape, that each entry exists, and that
    the landed commit declares the same paths -- but none asked whether the list
    is a set.  A proposal can name ``scripts/check_release_state.py`` twice and
    every reader counts two files, so an audit of "how much does this unit
    touch" reads a number the tree cannot produce.

    Read one relation per proposal: no path appears twice.  The comparison is on
    the entries verbatim, so a path written two different ways is not caught
    here -- the shape arm owns how a path is written, this one owns repetition.

    Measured: 332 proposals carry a non-empty file list, and none of them
    repeats a path.

    Not judged: a proposal without ``files``, an empty list, entries that are
    not strings, and a ``proposals.json`` whose body is not an object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        filed = doc.get("proposals")
        if not isinstance(filed, list):
            continue
        for proposal in filed:
            if not isinstance(proposal, dict):
                continue
            listed = proposal.get("files")
            if not isinstance(listed, list):
                continue
            names = [f for f in listed if isinstance(f, str) and f.strip()]
            if len(set(names)) != len(names):
                seen: set[str] = set()
                repeats: list[str] = []
                for name in names:
                    if name in seen and name not in repeats:
                        repeats.append(name)
                    seen.add(name)
                who = proposal.get("id") or path.parent.name
                bad.append(
                    f"{path.parent.name}: {who} lists {', '.join(repeats)} more "
                    f"than once, so its file account counts a path twice"
                )
    return bad


def _ledger_changed_files_are_unique_unbound(root) -> list[str]:
    """A ledger row's ``changed_files`` must not name the same path twice.

    ``changed_files`` is the row's own account of what the round wrote, and every
    later reader treats it as that list: the arms resolve each entry in the tree,
    check the timed-path claim against it, and match it to the landed commit's
    files.  None of them asked whether the list is a set, so a row can name
    ``scripts/check_release_state.py`` twice and the account reads as two files
    where the round touched one -- an overstatement no other arm can see,
    because they all agree with the list as written.

    Read one relation per row: no entry appears twice.  Entries are compared
    verbatim; how a path is written belongs to the shape arm, repetition belongs
    here.

    Measured: 296 rows carry a non-empty ``changed_files``, and none of them
    repeats an entry.

    Not judged: a row without ``changed_files``, an empty list, entries that are
    not strings, and a row whose body is not a JSON object.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        listed = row.get("changed_files")
        if not isinstance(listed, list):
            continue
        names = [f for f in listed if isinstance(f, str) and f.strip()]
        if len(set(names)) == len(names):
            continue
        seen: set[str] = set()
        repeats: list[str] = []
        for name in names:
            if name in seen and name not in repeats:
                repeats.append(name)
            seen.add(name)
        bad.append(
            f"ledger/{path.stem}.json lists {', '.join(repeats)} more than once, "
            f"so its account of what the round wrote counts a path twice"
        )
    return bad


def _artifact_changed_files_are_unique_unbound(root) -> list[str]:
    """A gate receipt's ``changed_files`` must not name a path twice.

    Both receipts -- ``gate.json`` for a round that ran the gate and
    ``no_gate.json`` for one that made no performance claim -- list the files the
    round wrote, and every reader of that list treats it as the round's account:
    the arms resolve each entry, hash what it names, compare it to the landed
    commit and to the ledger row.  No arm asked whether it is a set, so a
    receipt can name ``scripts/check_release_state.py`` twice and the account
    reads as two changed files where the round changed one, with every other arm
    agreeing because they all read the list as written.

    Read one relation per receipt: no entry appears twice.  The comparison is on
    the entries verbatim -- how a path is written belongs to the shape arm,
    repetition belongs here.

    Measured: 1797 receipts carry a non-empty ``changed_files`` across both
    kinds, and none of them repeats an entry.

    Not judged: a receipt without ``changed_files``, an empty list, entries that
    are not strings, and a body that is not a JSON object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for name in ("gate.json", "no_gate.json"):
        for path in sorted(gates.glob(f"*/{name}")):
            doc = load(path)
            if not isinstance(doc, dict):
                continue
            listed = doc.get("changed_files")
            if not isinstance(listed, list):
                continue
            names = [f for f in listed if isinstance(f, str) and f.strip()]
            if len(set(names)) == len(names):
                continue
            seen: set[str] = set()
            repeats: list[str] = []
            for entry in names:
                if entry in seen and entry not in repeats:
                    repeats.append(entry)
                seen.add(entry)
            bad.append(
                f"{path.parent.name}/{name} lists {', '.join(repeats)} more than "
                f"once, so its account of what the round wrote counts a path twice"
            )
    return bad


def _receipt_failure_reasons_are_unique_unbound(root) -> list[str]:
    """A receipt's ``failure_reasons`` must not state the same reason twice.

    Both receipts name why the round did not land: ``failure_reasons`` is the
    list the dashboard counts, the ledger row repeats, and the runbook paragraph
    explains.  The arms that read row and receipt compare the verdict, the kind,
    the counts and the suite, but none asked whether a receipt repeats itself, so
    a receipt can cite ``no_perf_claim`` twice and a census of why rounds fail
    reads two failures where the round had one -- with every other arm agreeing,
    because they never look inside the list.

    Read one relation per receipt: no reason appears twice.  Entries are
    compared verbatim.

    Measured: 445 receipts carry a non-empty ``failure_reasons`` across both
    kinds, and none of them repeats an entry.

    Not judged: a receipt without the field, an empty list, entries that are not
    strings, and a body that is not a JSON object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for name in ("gate.json", "no_gate.json"):
        for path in sorted(gates.glob(f"*/{name}")):
            doc = load(path)
            if not isinstance(doc, dict):
                continue
            listed = doc.get("failure_reasons")
            if not isinstance(listed, list):
                continue
            reasons = [f for f in listed if isinstance(f, str) and f.strip()]
            if len(set(reasons)) == len(reasons):
                continue
            seen: set[str] = set()
            repeats: list[str] = []
            for reason in reasons:
                if reason in seen and reason not in repeats:
                    repeats.append(reason)
                seen.add(reason)
            bad.append(
                f"{path.parent.name}/{name} states {', '.join(repeats)} more than "
                f"once, so its account of why the round failed counts a reason twice"
            )
    return bad


def _decision_filed_ids_are_unique_unbound(root) -> list[str]:
    """A decision's ``filed`` list must not name the same proposal id twice.

    ``filed`` is the decision maker's account of which proposals the lanes
    submitted, and the archive reads it three ways: ``lane_count`` counts it, the
    membership arms hold the approved and rejected ids to it, and the ledger row
    repeats it.  The arm on the proposals file already refuses a repeated id
    there, but nothing read the decision's copy -- so a decision can name one id
    twice and the lane count, the membership check and the row all agree with a
    list that says a round had one more proposal than the file it cites.

    Read one relation per decision: no id appears twice.  Ids are compared as
    written.

    Measured: 398 decisions carry a non-empty ``filed``, and none repeats an id.

    Not judged: a decision without ``filed``, an empty list, entries that are not
    strings, and a body that is not a JSON object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals_decision.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        filed = doc.get("filed")
        if not isinstance(filed, list):
            continue
        ids = [f for f in filed if isinstance(f, str) and f.strip()]
        if len(set(ids)) == len(ids):
            continue
        seen: set[str] = set()
        repeats: list[str] = []
        for ident in ids:
            if ident in seen and ident not in repeats:
                repeats.append(ident)
            seen.add(ident)
        bad.append(
            f"{path.parent.name}: filed names {', '.join(repeats)} more than "
            f"once, so the decision counts a proposal the file files once"
        )
    return bad


def _row_proposal_record_is_the_filing_of_its_own_round_unbound(root) -> list[str]:
    """A row's ``proposals.record`` must be the filing of the row's own round.

    The record pointer is written twice for every modern round: the verdict
    artifact names it under ``proposals.record`` and the ledger row that registers
    the round repeats it.  An arm already reads the artifact's copy and holds it
    to exist and to be filed for the verdict's own run -- nothing ever read the
    row's copy, so a row can point at another round's filing, or at a path that
    does not exist, while the artifact beside it names the right one and every
    reader stays green.

    Read one relation per row: the record it names exists, and the directory
    holding it is named after the row's own run.

    Measured: 52 rows state a record, every one of them exists and every one is
    filed for its own round.

    Not judged: a row with no ``proposals`` block or one that is not a mapping, a
    ``record`` that is empty or not a string, and a ledger file whose shape is not
    an object at all.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        proposals = row.get("proposals")
        if not isinstance(proposals, dict):
            continue
        record = proposals.get("record")
        if not isinstance(record, str) or not record.strip():
            continue
        run = path.stem
        target = Path(root) / record.strip()
        if not target.is_file():
            bad.append(
                f"{run}: the row names its proposal record {record!r}, which does "
                f"not exist, so the counts it repeats count a file nobody can open"
            )
            continue
        if target.parent.name != run:
            bad.append(
                f"{run}: the row names its proposal record {record!r}, which is "
                f"filed under {target.parent.name!r} rather than the row's own "
                f"round, so it repeats somebody else's filing"
            )
    return bad


def _runbook_section_carries_prose_unbound(root) -> list[str]:
    """A numbered runbook section must carry prose under its heading.

    ``docs/CYCLE_RUNBOOK.md`` numbers its sections ``## 7.NNN``.  The arms that
    read this document follow a heading's number, its order and the cycle id in
    its title; none reads what stands under it, so a section can be opened as a
    heading and left empty -- and a reader who counts the sections, or who
    follows a cycle id to the paragraph that is supposed to tell its story, lands
    on a title with nothing after it while every reader stays green.

    Read one relation per section: between its heading and the next numbered
    heading there is at least one line that is not blank.

    Measured: 461 numbered sections, every one of them carries prose.

    Not judged: prose sections that carry no ``## 7.NNN`` number (the early
    chapters are procedures, not cycles), and a tree with no runbook.
    """
    bad: list[str] = []
    runbook = Path(root) / "docs" / "CYCLE_RUNBOOK.md"
    if not runbook.is_file():
        return bad
    try:
        lines = runbook.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return bad
    heads: list[int] = []
    for index, line in enumerate(lines):
        if re.match(r"^##\s+7\.\d+", line):
            heads.append(index)
    for position, index in enumerate(heads):
        end = heads[position + 1] if position + 1 < len(heads) else len(lines)
        if any(lines[body].strip() for body in range(index + 1, end)):
            continue
        bad.append(
            f"docs/CYCLE_RUNBOOK.md opens {lines[index].strip()[:40]!r} and writes "
            f"nothing under it, so the section counts without narrating"
        )
    return bad


def _pytest_file_names_its_own_round_unbound(root) -> list[str]:
    """A gate directory's ``pytest.json`` must name the round it sits in.

    Every gate directory carries ``pytest.json``: the slice that was run, how many
    files and cases it bound, and -- in ``run_id`` -- the round it ran for.  The
    arms that read this file bind its counts to the tree, its scope file to the
    command and its pass count to the slice; the one reader that touches
    ``run_id`` at all falls back to the directory name when it is missing, so a
    file that names a different round is accepted as long as some run id is there.
    A copy of another round's receipt can then be filed beside a round's verdict
    and every reader stays green.

    Read one relation per directory: where the receipt states a non-blank string,
    it must name the directory it sits in.

    Measured: 1556 gate directories carry a receipt that states a run id as a
    string, and every one of them names its own directory.

    Not judged: a receipt that states no ``run_id`` (the earlier shape), a value
    that is not a string (a bare number, as the first rounds wrote), a directory
    with no receipt at all, and a receipt whose shape is not an object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        stated = doc.get("run_id")
        if not isinstance(stated, str) or not stated.strip():
            continue
        run = path.parent.name
        if stated.strip() == run:
            continue
        bad.append(
            f"{run}: pytest.json states run_id {stated.strip()!r}, which is not "
            f"the round the receipt sits in"
        )
    return bad


def _pytest_command_runs_pytest_or_says_it_did_not_unbound(root) -> list[str]:
    """A gate receipt's ``command`` must be a pytest run or say it did not run.

    ``pytest.json`` records the line that produced its counts in ``command``.
    Two arms read that line, and both of them skip a command that does not
    mention pytest -- one to compare it with the scope file, one to compare the
    recurring ``$(cat ...)`` expansion -- so a receipt may record a command that
    ran something else entirely (a shell probe, an editor session, a hand-written
    note) and both readers treat it as "the older shape" and stay green, while
    the counts beside it claim a slice that was run.

    Read one relation per receipt: where a command is recorded, it is one of the
    two shapes this archive writes -- a line that invokes pytest, or an explicit
    ``not run: ...`` note saying no slice was executed.

    Measured: 1045 receipts record a command, 1043 of them invoke pytest and the
    other two are the ``not run: ...`` notes the two no-change rounds wrote.

    Not judged: a receipt with no ``command``, a blank one, a value that is not a
    string, a directory with no receipt at all, and a receipt whose shape is not
    an object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        command = doc.get("command")
        if not isinstance(command, str) or not command.strip():
            continue
        stated = command.strip()
        if "pytest" in stated or stated.lower().startswith("not run"):
            continue
        bad.append(
            f"{path.parent.name}: pytest.json records the command {stated[:60]!r}, "
            f"which neither invokes pytest nor says the slice did not run"
        )
    return bad


def _artifact_filed_ids_are_unique_unbound(root) -> list[str]:
    """A verdict's ``proposals.filed`` list must not name the same id twice.

    The filed set is written three times for a modern round: the filing itself,
    the decision that approves one of them, and the verdict artifact that reports
    the outcome.  An arm reads the filing's ids as a set and another reads the
    decision's copy; nothing read the verdict's copy, so a verdict can file one id
    twice -- and a reader who counts the list, or who follows it to the filing,
    sees a round with one more proposal than the lanes submitted while every arm
    stays green.

    Read one relation per verdict: no id appears twice in ``proposals.filed``.
    Ids are compared as written.

    Measured: 525 archived verdicts carry a non-empty ``proposals.filed``, and
    none of them repeats an id.

    Not judged: a verdict with no ``proposals`` block or one that is not a
    mapping, a ``filed`` that is not a list or is empty, entries that are not
    strings, blank entries, and a verdict whose shape is not an object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        proposals = doc.get("proposals")
        if not isinstance(proposals, dict):
            continue
        filed = proposals.get("filed")
        if not isinstance(filed, list):
            continue
        ids = [entry for entry in filed if isinstance(entry, str) and entry.strip()]
        if len(set(ids)) == len(ids):
            continue
        seen: set[str] = set()
        repeats: list[str] = []
        for ident in ids:
            if ident in seen and ident not in repeats:
                repeats.append(ident)
            seen.add(ident)
        bad.append(
            f"{path.parent.name}/{path.name}: proposals.filed names "
            f"{', '.join(repeats)} more than once, so the verdict reports a "
            f"proposal the filing files once"
        )
    return bad


def _decision_base_sha_is_the_base_its_row_registers_unbound(root) -> list[str]:
    """A decision's ``base_sha`` must be the base its ledger row registers.

    The base a round branched from is written three times: the ledger row that
    registers the round, the verdict artifact beside it, and the decision record
    that approves one proposal.  One arm holds the row against the verdict and
    another holds the verdict's base to the measurement it names -- nothing read
    the decision's copy, so a decision can approve a proposal against a base the
    row never registered, and a reader who takes the decision as the round's
    starting point starts from a commit the archive does not tie to that round.

    Read one relation per decision: where both the decision and the row state a
    non-blank string, the two must name the same commit (a short sha is a prefix
    of the long one, as elsewhere in this archive).

    Measured: 32 decisions state a base on both sides, and every one of them
    names the base its row registers.

    Not judged: a decision or a row that states no ``base_sha``, either side
    stating something that is not a string, a decision whose round has no ledger
    row, and a body that is not a JSON object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not gates.is_dir() or not ledger.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals_decision.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        named = doc.get("base_sha")
        if not isinstance(named, str) or not named.strip():
            continue
        run = path.parent.name
        row = load(ledger / f"{run}.json")
        if not isinstance(row, dict):
            continue
        stated = row.get("base_sha")
        if not isinstance(stated, str) or not stated.strip():
            continue
        mine = named.strip()
        theirs = stated.strip()
        if mine.startswith(theirs) or theirs.startswith(mine):
            continue
        bad.append(
            f"{run}: the decision approves against base_sha {mine!r} but the row "
            f"registers {theirs!r}"
        )
    return bad


def _pytest_scope_file_is_outside_the_tree_unbound(root) -> list[str]:
    """A receipt's scope list must not live inside the repository tree.

    ``pytest.json`` names the file the round ran over in ``scope_file``.  The
    convention is a scratch list outside the clone (``/tmp/scope<run>.txt``), and
    the arms that read it bind its stem to the run and its name to the command --
    none asks where the file lives.  A round can write its scope list into the
    tree instead and still pass every reader: the list is then a file the round
    touched that never appears in ``changed_files``, so the published diff and the
    slice it certifies disagree about what the round wrote.

    Read one relation per receipt: where the scope list is stated, its resolved
    path is not inside the repository root.

    Measured: 194 receipts state a scope file, and every one of them points
    outside the tree.

    Not judged: a receipt that states no scope file (the earlier shape), a blank
    value, a value that is not a string, a directory with no receipt, and a
    receipt whose shape is not an object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    try:
        base = Path(root).resolve()
    except OSError:
        return bad
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        stated = doc.get("scope_file")
        if not isinstance(stated, str) or not stated.strip():
            continue
        target = Path(stated.strip())
        if not target.is_absolute():
            target = base / target
        try:
            resolved = target.resolve()
        except OSError:
            continue
        if base != resolved and base not in resolved.parents:
            continue
        bad.append(
            f"{path.parent.name}: pytest.json runs over {stated.strip()!r}, which "
            f"lives inside the tree, so the round wrote a file its changed_files "
            f"never names"
        )
    return bad


def _published_tree_is_the_tree_of_its_head_unbound(root) -> list[str]:
    """A publish receipt's tree must be the tree of the head it names.

    ``pytest.json.published`` records what the publish step left behind:
    ``final_head`` (the commit it committed to) and ``final_tree`` (the tree it
    certified).  The pair is the archive's own statement that the commit and the
    content are the same thing, and it is written twice -- the head can be opened
    for its tree, the tree is stated beside it -- yet no arm ever compared the two
    copies: the bundle arms read the *version* bundles, and the receipt arms read
    counts, names and pointers.  A receipt could name a head whose tree is not the
    one it certified (a rebase, a re-commit, a copied stanza from another round)
    and a reader that reproduces the run from ``final_head`` would get different
    content than the row says the run produced.

    Read one relation per receipt: where ``published`` states both values, the
    tree of ``final_head`` is ``final_tree``.

    Measured: 464 receipts state the pair, every head opens in this clone and
    every pair agrees.

    Not judged: a receipt with no ``published`` stanza, a stanza that states only
    one of the two, a value that is not a string, a blank value, a directory with
    no receipt, and a receipt whose shape is not an object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    try:
        probe = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--git-dir"],
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.SubprocessError):
        return bad
    if probe.returncode != 0:
        return bad
    seen: dict[str, "str | None"] = {}
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        published = doc.get("published")
        if not isinstance(published, dict):
            continue
        head = published.get("final_head")
        tree = published.get("final_tree")
        if not (isinstance(head, str) and head.strip() and isinstance(tree, str) and tree.strip()):
            continue
        head, tree = head.strip(), tree.strip()
        if head not in seen:
            code, out = git(root, "rev-parse", "--verify", "--quiet", head + "^{tree}")
            seen[head] = out if code == 0 and out else None
        resolved = seen[head]
        if resolved is None:
            bad.append(
                f"{path.parent.name}: published final_head {head!r} is not a commit this "
                f"clone can open, so the tree it certified {tree!r} has no commit behind it"
            )
            continue
        if resolved != tree:
            bad.append(
                f"{path.parent.name}: published final_head {head!r} carries tree "
                f"{resolved!r} but the receipt certifies {tree!r}, so reproducing the "
                f"run from the commit gives other content than the row reports"
            )
    return bad


def _published_refs_contain_the_head_they_name_unbound(root) -> list[str]:
    """Every ref a publish receipt says contains its head must contain it.

    ``pytest.json.published`` closes the receipt with the refs the publish step
    left the commit reachable from -- ``refs_containing`` -- beside ``final_head``.
    The tree of that head is compared by its own arm; the *reachability* claim was
    read by nobody, so a receipt could list a ref that never advanced to the commit
    (the publish failed after the commit, or the stanza was copied from another
    round) and a reader who trusts the list would fetch a branch that does not hold
    the round it says it holds.  The list is also a collection: the same ref named
    twice counts two claims about one branch.

    Read one relation per receipt: where the stanza states both the head and the
    list, every ref listed opens and the head is an ancestor of it, and no ref is
    named twice.

    Measured: 465 receipts state the pair, 668 ref entries between them, every ref
    opens, every head is reachable from every ref listed beside it, and no list
    repeats a name.

    Not judged: a receipt with no ``published`` stanza, a stanza that states only
    one of the two, an empty list (a commit can be reachable from no ref while it is
    still in flight), a value that is not a string, a blank value, a directory with
    no receipt, and a receipt whose shape is not an object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    try:
        probe = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--git-dir"],
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.SubprocessError):
        return bad
    if probe.returncode != 0:
        return bad
    resolved: dict[str, "str | None"] = {}
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        published = doc.get("published")
        if not isinstance(published, dict):
            continue
        head = published.get("final_head")
        refs = published.get("refs_containing")
        if not (isinstance(head, str) and head.strip()):
            continue
        if not isinstance(refs, list) or not refs:
            continue
        head = head.strip()
        run = path.parent.name
        named: list[str] = []
        for ref in refs:
            if not (isinstance(ref, str) and ref.strip()):
                continue
            named.append(ref.strip())
        if len(set(named)) != len(named):
            seen_once: set[str] = set()
            repeated = sorted({r for r in named if r in seen_once or seen_once.add(r)})
            bad.append(
                f"{run}: published refs_containing names {', '.join(repeated)} more than "
                f"once, so one branch is counted as two places the head is reachable from"
            )
        for ref in named:
            if ref not in resolved:
                code, out = git(root, "rev-parse", "--verify", "--quiet", ref)
                resolved[ref] = out if code == 0 and out else None
            if resolved[ref] is None:
                bad.append(
                    f"{run}: published refs_containing names {ref!r}, which this clone "
                    f"does not hold, so the receipt points at a branch that is not here"
                )
                continue
            code, _ = git(root, "merge-base", "--is-ancestor", head, ref)
            if code != 0:
                bad.append(
                    f"{run}: published says {head!r} is reachable from {ref!r}, but the "
                    f"head is not an ancestor of that ref, so a reader who fetches it "
                    f"does not get the round the receipt describes"
                )
    return bad


def _every_arm_is_computed_and_reported_unbound(root) -> list[str]:
    """An arm this file defines must be called, and its result must be reported.

    ``main()`` runs each arm into a ``bad_<name>`` local and then builds the list
    of ``(ok, text)`` pairs the report is made of.  Both steps are written by hand,
    three lines apart, and neither is checked by anything: an arm that is defined
    but never called costs a function that does nothing, and an arm that is called
    but never placed in the list -- the usual slip when a new arm is inserted, since
    the tuple entry sits forty lines below the assignment -- never turns into a
    problem.  The check would then report ``problems: []`` over an invariant nobody
    is measuring, which is the one failure mode a verifier cannot show from its own
    output.

    Read one relation over this file's own source: every ``_<name>_unbound`` defined
    is called, and every ``bad_<name>`` assigned from a call appears in a
    ``(not bad_<name>,`` entry.

    Measured: 259 arms are defined, all 259 are called, and all 259 assigned
    results appear in the reported list.

    Not judged: source that does not parse into the two shapes (a renamed helper, a
    differently indented call) -- the pair is skipped rather than guessed at, and a
    tree with no ``scripts/check_release_state.py`` at all, which is not this file.
    """
    bad: list[str] = []
    source_path = Path(root) / "scripts" / "check_release_state.py"
    try:
        source = source_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return bad
    defined = re.findall(r"^def _([a-z0-9_]+)_unbound\(", source, re.M)
    called = set(re.findall(r"_([a-z0-9_]+)_unbound\(", source))
    for name in defined:
        if name not in called or len(re.findall(rf"_{name}_unbound\(", source)) < 2:
            bad.append(
                f"the arm _{name}_unbound is defined but never called, so the rule it "
                f"states is never measured"
            )
    assigned = re.findall(r"^\s{4}bad_([a-z0-9_]+) = _[a-z0-9_]+_unbound\(", source, re.M)
    reported = set(re.findall(r"\(not bad_([a-z0-9_]+),", source))
    for name in assigned:
        if name not in reported:
            bad.append(
                f"the arm _{name}_unbound is computed into bad_{name} but never placed "
                f"in the reported list, so its finding cannot reach the report"
            )
    return bad


def _row_names_its_round_the_same_way_twice_unbound(root) -> list[str]:
    """A ledger row's ``run_id`` and ``cycle`` must be the same round.

    A row carries the round's name twice: ``run_id`` is the directory and receipt
    it files under, ``cycle`` is what the boards and the trend page group by.  The
    arms that read a row's identity read one or the other -- the clock arm opens
    ``run_id`` as a time, the board arms group by ``cycle`` -- and the receipts are
    checked against each other by their own arm, so a row could carry two different
    names and every reader would still see one consistent half of it: the round
    would appear twice on one page and never on the other, and the receipt its
    ``gate_artifact`` points at would be filed under the name the other field does
    not use.

    Read one relation per row: where both are strings, they are the same round.

    Measured: 171 rows state both, and every pair agrees.

    Not judged: a row that states only one of the two, a blank value, a value that
    is not a string, and a ledger file whose shape is not an object.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        run_id = doc.get("run_id")
        cycle = doc.get("cycle")
        if not (isinstance(run_id, str) and run_id.strip()):
            continue
        if not (isinstance(cycle, str) and cycle.strip()):
            continue
        if run_id.strip() != cycle.strip():
            bad.append(
                f"{path.stem}: the row names run_id {run_id.strip()!r} but cycle "
                f"{cycle.strip()!r}, so the round it files is two rounds to two readers"
            )
    return bad


def _decision_rejections_are_filings_of_its_round_unbound(root) -> list[str]:
    """A decision may only reject proposals it filed, and must name each once.

    The decision record writes the round's proposals three ways: ``filed`` (the ids
    the lanes submitted), ``approved`` (the one that landed) and ``rejected`` (the
    rest).  The filed list is read as a set by its own arm, the approved id is
    compared to the base and to the row, and the rejected entries' *reasons* are
    read as prose -- but nothing resolved the rejected *ids* against the filing, so
    a decision could reject a proposal id no lane ever filed (a typo, or a stanza
    copied from another round) and count it among the refusals the round reports;
    and it could reject the same id twice, counting one refusal as two.

    Read one relation per decision: where both lists are non-empty, every rejected
    id appears in ``filed``, and no id is rejected twice.

    Measured: 80 decisions carry both a filing and a rejected list, every rejected
    id is one of the filed ids, and none repeats.

    Not judged: a decision with no ``rejected`` list (a round that approved
    everything, or the timeout shape), a decision with no ``filed`` list, an entry
    that is not an object, an entry with no id, and a record whose shape is not an
    object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals_decision.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        filed = doc.get("filed")
        rejected = doc.get("rejected")
        if not isinstance(filed, list) or not filed:
            continue
        if not isinstance(rejected, list) or not rejected:
            continue
        filed_ids = {str(x) for x in filed}
        named: list[str] = []
        for entry in rejected:
            if not isinstance(entry, dict):
                continue
            pid = entry.get("id")
            if isinstance(pid, str) and pid.strip():
                named.append(pid.strip())
        run = path.parent.name
        for pid in named:
            if pid not in filed_ids:
                bad.append(
                    f"{run}: the decision rejects {pid!r}, which the round never filed, "
                    f"so the refusal is counted against a proposal no lane submitted"
                )
        seen: set[str] = set()
        for pid in named:
            if pid in seen:
                bad.append(
                    f"{run}: the decision rejects {pid!r} more than once, so one refusal "
                    f"is counted as two"
                )
                break
            seen.add(pid)
    return bad


ROUND_RECORD_FILES = ("docs/CYCLE_RUNBOOK.md", "benchmarks/results/PERF_TREND.md")
ROUND_RECORD_DIRS = (
    "benchmarks/results/versions/",
    "benchmarks/results/dashboard/",
    "benchmarks/results/figs/",
    "benchmarks/figs/",
)


def _round_changes_only_the_files_its_proposal_declared_unbound(root) -> list[str]:
    """A round changes only the files its approved proposal said it would.

    A round is one variable because the decision says so: ``approved.landed.files``
    is the list the approved lane declared, and the reviewer reads it as the scope
    the construction was allowed to take.  ``one_variable: true`` is then written
    into the row and the receipt, but nothing compared the *files the round
    actually changed* with the files it declared, so a round could edit anything
    else in the tree -- another reader, a config, a test it never announced -- and
    still report one variable.

    Read one relation per round: every path in the row's ``changed_files`` is
    either a file the approval declared, or a file of the round's own record --
    its gate directory, its ledger row, the version bundle and the dashboard,
    trend page and figures the publish step regenerates, and the runbook section
    that records the round.  The record of a round is not a variable it changed.

    Measured: 223 rounds carry both an approval's declared files and a row's
    changed_files, and every changed path is either declared or a record path.

    Not judged: a decision with no ``approved`` object, an approval with no
    ``landed.files`` (the timeout shape), an empty declaration, a row that is
    absent or is not an object, and a ``changed_files`` that is not a list.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals_decision.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        approved = doc.get("approved")
        if not isinstance(approved, dict):
            continue
        landed = approved.get("landed")
        declared = landed.get("files") if isinstance(landed, dict) else None
        if not isinstance(declared, list) or not declared:
            continue
        run = path.parent.name
        row = load(Path(root) / "benchmarks" / "ledger" / f"{run}.json")
        if not isinstance(row, dict):
            continue
        changed = row.get("changed_files")
        if not isinstance(changed, list):
            continue
        declared_files = {str(one) for one in declared}
        own_gate = f"benchmarks/results/gates/{run}/"
        own_row = f"benchmarks/ledger/{run}.json"
        extra: list[str] = []
        for entry in changed:
            if not isinstance(entry, str):
                continue
            name = entry.strip()
            if not name or name in declared_files:
                continue
            if name == own_row or name.startswith(own_gate):
                continue
            if name in ROUND_RECORD_FILES or name.startswith(ROUND_RECORD_DIRS):
                continue
            extra.append(name)
        if extra:
            bad.append(
                f"{run}: the round changed {len(extra)} file(s) its approved proposal "
                f"never declared ({', '.join(extra[:3])}), so the round moved more "
                f"than the one variable it reports"
            )
    return bad


def _row_names_the_proposal_its_decision_approved_unbound(root) -> list[str]:
    """A row's ``proposal_id`` must denote the proposal its decision approved.

    The row answers "which proposal landed" with ``proposal_id``; the decision
    beside it answers the same question with ``approved.id``.  Both are written
    by the same round, so a reader that resolves one against the other is
    entitled to find the same proposal -- but no arm ever did.  The row's own
    ``tl_proposal_id`` is compared with its ``proposal_id``, and the verdict's
    ``tl_approval`` string is compared with the decision's, yet the ids the two
    records *name* were never resolved against each other, so a row could cite a
    proposal the decision refused (or a stanza copied from another round) and
    both files would keep reading as an account of the one that landed.

    Read one relation per round: the approved id is the row's id, or it is that
    id scoped by the round's own name -- ``<run>-<id>`` -- which is how the
    decisions file the global ids the lanes submit.

    Measured: 888 rounds state both an approved id and a row ``proposal_id``, and
    every approval names the row's proposal -- 887 verbatim, and one (``151003``)
    where the lane filed the global id ``profile-attribution`` and the decision
    approves its scoped form ``151003-profile-attribution``.

    Not judged: a round with no decision, a decision with no ``approved`` object
    or no id, a row with no ``proposal_id``, and an id that is blank or not a
    string on either side.  Absence is not a claim.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals_decision.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        approved = doc.get("approved")
        if not isinstance(approved, dict):
            continue
        approved_id = approved.get("id")
        if not isinstance(approved_id, str) or not approved_id.strip():
            continue
        run = path.parent.name
        row = load(Path(root) / "benchmarks" / "ledger" / f"{run}.json")
        if not isinstance(row, dict):
            continue
        filed_id = row.get("proposal_id")
        if not isinstance(filed_id, str) or not filed_id.strip():
            continue
        named = filed_id.strip()
        if approved_id.strip() == named or approved_id.strip() == f"{run}-{named}":
            continue
        bad.append(
            f"{run}: the row files proposal_id {named!r} but its decision approves "
            f"{approved_id.strip()!r}, so the row accounts for a proposal the round "
            f"did not land"
        )
    return bad


def _landed_files_are_the_files_its_proposal_filed_unbound(root) -> list[str]:
    """The files an approval lands must be the files its proposal filed.

    A lane submits ``proposals.json`` with the ``files`` it means to change; the
    TL's decision approves one of those ids and states, under
    ``approved.landed.files``, what actually landed.  Both lists describe the same
    proposal's scope.  The row is checked against the landed list and the landed
    list against the changed files, but nothing resolved the landed list against
    the filing it comes from -- so an approval could land a different file than
    the proposal it approved declared (a lane quietly widening its own scope, or
    a stanza copied from another round) and every reader, asked separately,
    would still answer consistently.

    Read one relation per round: where a decision lands a non-empty file list and
    its filing states the files of the approved proposal, the two name the same
    set of paths.  Ordering is not judged; a set of files is not a sequence.

    Measured: 200 rounds state both and every approval lands exactly the set its
    proposal filed (0 extra, 0 missing).

    Not judged: a round with no ``proposals.json``, no ``approved`` object, no
    landed file list, no filing for the approved id, or a filing whose ``files``
    is not a list.  Entries that are not strings, and blank ones, are skipped
    rather than compared -- they name no path.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals_decision.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        approved = doc.get("approved")
        if not isinstance(approved, dict):
            continue
        landed = approved.get("landed")
        landed_files = landed.get("files") if isinstance(landed, dict) else None
        if not isinstance(landed_files, list) or not landed_files:
            continue
        filing = load(path.parent / "proposals.json")
        if not isinstance(filing, dict):
            continue
        proposals = filing.get("proposals")
        if not isinstance(proposals, list):
            continue
        approved_id = approved.get("id")
        filed: list | None = None
        for entry in proposals:
            if isinstance(entry, dict) and entry.get("id") == approved_id:
                filed = entry.get("files")
                break
        if not isinstance(filed, list):
            continue
        run = path.parent.name
        wanted = {one.strip() for one in filed if isinstance(one, str) and one.strip()}
        got = {one.strip() for one in landed_files if isinstance(one, str) and one.strip()}
        missing = sorted(wanted - got)
        extra = sorted(got - wanted)
        if missing:
            bad.append(
                f"{run}: the approval lands {len(got)} file(s) but the proposal it "
                f"approved filed {len(wanted)}: {', '.join(missing[:3])} never landed"
            )
        if extra:
            bad.append(
                f"{run}: the approval lands {len(got)} file(s) but the proposal it "
                f"approved filed {len(wanted)}: {', '.join(extra[:3])} was never filed"
            )
    return bad


ROW_BRANCH_GRANDFATHERED = frozenset({"102101", "160133", "162206", "163340"})


def _row_branch_denotes_its_round_unbound(root) -> list[str]:
    """A row's branch must denote the round the row is filed under.

    ``branch`` in a ledger row is where the round's commits live; the row's file
    name is the round it was filed as.  The artifacts beside the row have their
    branch read against their own directory, and the row repeats the same value
    for the same round -- but no arm ever read the row's branch, so a row could
    record somebody else's line (or a blank) and every reader that followed the
    handle would land in a round that never did this work.

    Read one identity per row, through the helper the artifact arm uses (which
    knows the ``-rN`` retry spelling): the branch denotes this row's round, or it
    names the destination an early round merged into and recorded instead of its
    working branch.

    Measured: 1655 rows state a branch; 1642 either denote their own round or
    name ``prerelease``, and four name another round's branch -- ``102101``
    (``100430``) and the three rows ``160133``/``162206``/``163340`` filed under
    ``153703``'s branch -- which are grandfathered as measured drift rather than
    laundered.

    Not judged: a row that states no branch at all, and a value that is not a
    string -- absence is not a claim about which round this was.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        run = path.stem
        if run in ROW_BRANCH_GRANDFATHERED:
            continue
        row = load(path)
        if not isinstance(row, dict):
            continue
        branch = row.get("branch")
        if branch is None:
            continue
        if not isinstance(branch, str):
            bad.append(
                f"{run}: branch is not a branch name "
                f"({type(branch).__name__}: {_text(branch)})"
            )
            continue
        named = branch.strip()
        if not named:
            continue
        if named == "prerelease" or _branch_names_own_run(run, named):
            continue
        bad.append(
            f"{run}: the row records branch {named!r}, which denotes no commit of "
            f"this round -- a reader following the handle lands in another round's line"
        )
    return bad


def _accuracy_receipt_names_artifacts_the_archive_holds_unbound(root) -> list[str]:
    """A round's accuracy receipt must name artifacts the archive still holds.

    ``accuracy`` in a ledger row records the two things a 12/12 verdict was
    scored against: ``git_commit``, the tree the model ran from, and
    ``golden_sha256``, the digest of the expected outputs.  The arms that read a
    ledger row's commits read ``base_sha`` and the commit a decision landed; the
    arm that reads a golden digest reads it from ``comparison.json``.  Nothing
    compared a row's own receipt with the tree itself, so a row can certify
    output from a commit this archive cannot open, or against a golden set whose
    bytes have since changed, and its 12/12 still reads as a certification of
    what is here.

    Measured: 84 rows record a hexadecimal ``git_commit`` and all 84 open in this
    clone; 75 rows record a ``golden_sha256`` and all 75 are the bytes of
    ``benchmarks/golden/golden.json`` (654aaf2a...).

    Not judged: a row whose ``accuracy`` block is absent, and either field that
    is absent, null or not a string -- silence is not disagreement.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    golden = Path(root) / "benchmarks" / "golden" / "golden.json"
    digest = hashlib.sha256(golden.read_bytes()).hexdigest() if golden.is_file() else None
    hexish = re.compile(r"[0-9a-f]{7,40}")
    seen: dict[str, bool] = {}
    for path in sorted(ledger.glob("*.json")):
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        accuracy = doc.get("accuracy")
        if not isinstance(accuracy, dict):
            continue
        run = doc.get("run_id") or path.stem
        commit = accuracy.get("git_commit")
        if isinstance(commit, str) and hexish.fullmatch(commit.strip()):
            commit = commit.strip()
            if commit not in seen:
                seen[commit] = _commit_object_exists_here(root, commit)
            if not seen[commit]:
                bad.append(
                    f"{run}: ledger accuracy was measured at commit {commit!r}, "
                    "which this clone cannot open: the 12/12 certifies a tree the "
                    "archive does not hold"
                )
        certified = accuracy.get("golden_sha256")
        if (digest is not None and isinstance(certified, str)
                and certified.strip() and certified.strip() != digest):
            bad.append(
                f"{run}: ledger accuracy was scored against golden set "
                f"{certified.strip()}, but benchmarks/golden/golden.json is {digest}"
            )
    return bad


def _decision_base_is_the_base_its_round_was_cut_from_unbound(root) -> list[str]:
    """The base a decision records must be the base the rest of the round names.

    ``proposals_decision.json`` stamps ``base_sha`` -- the ``prerelease`` tip the
    round cut its branch from.  The row and its verdict stamp the same base, and
    the arm that reads those two binds them to each other; nothing read the
    decision, so the record that decides what landed can name a base neither the
    row nor the verdict agrees with and every other reader stays green.

    Read one relation: where both sides state a non-blank string, the two must
    name the same commit (a short sha is a prefix of the long one, as elsewhere
    in this archive).

    Measured: 189 decisions state a base their verdict states too, 44 state one
    their ledger row states too, and every one of them agrees.

    Not judged: a decision with no sibling verdict or with no row, either side
    stating nothing, and either side stating something that is not a string --
    silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals_decision.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        run = path.parent.name
        stated = doc.get("base_sha")
        if not isinstance(stated, str) or not stated.strip():
            continue
        mine = stated.strip()
        sides = []
        for name in ("no_gate.json", "gate.json"):
            sibling = path.parent / name
            if sibling.is_file():
                record = load(sibling)
                if isinstance(record, dict):
                    sides.append((name, record.get("base_sha")))
                break
        row_path = ledger / f"{run}.json"
        if row_path.is_file():
            row = load(row_path)
            if isinstance(row, dict):
                sides.append((f"ledger/{run}.json", row.get("base_sha")))
        for name, theirs in sides:
            if not isinstance(theirs, str) or not theirs.strip():
                continue
            theirs = theirs.strip()
            if mine.startswith(theirs) or theirs.startswith(mine):
                continue
            bad.append(
                f"gates/{run}/proposals_decision.json records base_sha {mine!r}, "
                f"but {name} records {theirs!r}: the decision decides a round that "
                "was cut from another commit"
            )
    return bad


#: Rounds whose verdict states suite counts the report beside it no longer
#: repeats: the verdict was filed before the report it cites was rerun, so the
#: two describe different slices of the same round.
VERDICT_SUITE_GRANDFATHERED = frozenset({"001511", "010139", "024007", "065557", "214206"})


def _verdict_suite_is_the_record_beside_it_unbound(root) -> list[str]:
    """A verdict's suite counts must be the counts of the pytest report beside it.

    ``no_gate.json`` and ``gate.json`` each carry a ``test_suite`` block, and the
    same run directory holds ``pytest.json`` -- the report the block summarizes.
    One arm compares a ledger row with that report, another compares a row with
    its verdict; nothing compared the verdict with the report in its own
    directory, so a verdict can file a green suite beside a report that records
    failures and every reader stays green.

    Read one relation per verdict: compare the counts both sides state as
    integers (``files``, ``passed``, ``failed``).  A count only one side states
    is not a difference.

    Measured: 61 verdicts resolve to a sibling ``pytest.json`` and state counts;
    all 61 repeat the report's ``files`` exactly, and all but five repeat
    ``passed``/``failed`` as well.  The five -- ``001511``, ``010139``,
    ``024007``, ``065557``, ``214206`` -- are the rounds whose verdict was
    written before the report it cites (three of them already drift under the
    suite-count arm), so their counts legitimately describe a different run;
    they are registered in ``VERDICT_SUITE_GRANDFATHERED``.

    Not judged: a verdict whose ``test_suite`` is a prose string or absent, a
    run directory without ``pytest.json``, a count on either side that is not an
    integer, and the grandfathered rounds above -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/*.json")):
        if path.name not in ("no_gate.json", "gate.json"):
            continue
        if path.parent.name in VERDICT_SUITE_GRANDFATHERED:
            continue
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        suite = doc.get("test_suite")
        if not isinstance(suite, dict):
            continue
        report = path.parent / "pytest.json"
        if not report.is_file():
            continue
        measured = load(report)
        if not isinstance(measured, dict):
            continue
        name = f"gates/{path.parent.name}/{path.name}"
        for field in ("files", "passed", "failed"):
            mine = suite.get(field)
            theirs = measured.get(field)
            if not isinstance(mine, int) or isinstance(mine, bool):
                continue
            if not isinstance(theirs, int) or isinstance(theirs, bool):
                continue
            if mine == theirs:
                continue
            bad.append(
                f"{name}: its test_suite records {field}={mine}, but the "
                f"pytest.json beside it records {field}={theirs}"
            )
    return bad


#: The one round whose approval lists the same file twice: the decision was
#: hand-edited to repeat a path the proposal filed once, and the drift is
#: recorded rather than rewritten.
DUPLICATE_FILE_LIST_GRANDFATHERED = frozenset({"194332"})


def _file_lists_name_each_file_once_unbound(root) -> list[str]:
    """A list of files is a set: no path may appear in it twice.

    Four records answer "which files did this round touch": the ledger row's
    ``changed_files``, the verdict's ``changed_files``, the decision's
    ``approved.landed.files`` and each proposal's ``files``.  Every arm that
    reads them treats them as collections to compare or count, so a repeated
    path inflates what a round appears to have written and makes a two-file
    round read as three, while no comparison notices the repeat.

    Read one relation per list: where an entry is a string, the same string must
    not appear twice in that list.

    Measured: 323 rows, 1507 verdicts, 457 proposals and 413 decisions state a
    list, and exactly one repeats a path -- ``194332``'s approval names
    ``tests/test_release_state.py`` twice, a hand edit of the filed proposal, so
    it is registered in ``DUPLICATE_FILE_LIST_GRANDFATHERED``.

    Not judged: a list that is absent or not a list, an entry that is not a
    string, and the grandfathered round above.
    """
    bad: list[str] = []

    def repeated(entries) -> list[str]:
        seen: set[str] = set()
        twice: list[str] = []
        for entry in entries:
            if not isinstance(entry, str):
                continue
            if entry in seen and entry not in twice:
                twice.append(entry)
            seen.add(entry)
        return twice

    ledger = Path(root) / "benchmarks" / "ledger"
    if ledger.is_dir():
        for path in sorted(ledger.glob("*.json")):
            row = load(path)
            if not isinstance(row, dict):
                continue
            entries = row.get("changed_files")
            if not isinstance(entries, list):
                continue
            for entry in repeated(entries):
                bad.append(
                    f"{path.stem}: ledger changed_files names {entry!r} twice"
                )
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if gates.is_dir():
        for path in sorted(gates.glob("*/no_gate.json")):
            doc = load(path)
            if not isinstance(doc, dict):
                continue
            entries = doc.get("changed_files")
            if not isinstance(entries, list):
                continue
            for entry in repeated(entries):
                bad.append(
                    f"gates/{path.parent.name}/{path.name}: changed_files names "
                    f"{entry!r} twice"
                )
        for path in sorted(gates.glob("*/gate.json")):
            doc = load(path)
            if not isinstance(doc, dict):
                continue
            entries = doc.get("changed_files")
            if not isinstance(entries, list):
                continue
            for entry in repeated(entries):
                bad.append(
                    f"gates/{path.parent.name}/{path.name}: changed_files names "
                    f"{entry!r} twice"
                )
        for path in sorted(gates.glob("*/proposals_decision.json")):
            if path.parent.name in DUPLICATE_FILE_LIST_GRANDFATHERED:
                continue
            doc = load(path)
            if not isinstance(doc, dict):
                continue
            approved = doc.get("approved")
            if not isinstance(approved, dict):
                continue
            landed = approved.get("landed")
            if not isinstance(landed, dict):
                continue
            entries = landed.get("files")
            if not isinstance(entries, list):
                continue
            for entry in repeated(entries):
                bad.append(
                    f"gates/{path.parent.name}/proposals_decision.json: "
                    f"approved.landed.files names {entry!r} twice"
                )
        for path in sorted(gates.glob("*/proposals.json")):
            doc = load(path)
            if not isinstance(doc, dict):
                continue
            proposals = doc.get("proposals")
            if not isinstance(proposals, list):
                continue
            for proposal in proposals:
                if not isinstance(proposal, dict):
                    continue
                entries = proposal.get("files")
                if not isinstance(entries, list):
                    continue
                for entry in repeated(entries):
                    bad.append(
                        f"gates/{path.parent.name}/proposals.json: proposal "
                        f"{proposal.get('id')!r} files names {entry!r} twice"
                    )
    return bad


def _verdict_filed_ids_are_the_decisions_filed_ids_unbound(root) -> list[str]:
    """A verdict's ``filed`` ids must be the ids its decision filed.

    A verdict and the decision beside it both answer "what did the lanes file
    this round": ``no_gate.json``/``gate.json`` under ``proposals.filed`` and
    ``proposals_decision.json`` under ``filed``.  The arms that read a verdict
    bind its record path, its approval and its suite; the arms that read a
    decision bind its lane count and the ids it approves and rejects -- nothing
    compared the two lists, so a verdict can report a lane's proposal as filed
    while the decision never saw it, or drop one the decision acted on.

    Read one relation per round: where both sides state a list of strings, the
    two name the same ids.  A missing id and an extra id are reported apart,
    since they are different injuries: one hides a filing, the other invents one.

    Measured: 352 archived verdicts state a filed list and every one of them
    names exactly the ids its decision filed.

    Not judged: a verdict without a ``proposals`` block, a decision without
    ``filed``, either side stating something that is not a list of strings, and
    an empty list on either side -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        block = doc.get("proposals")
        if not isinstance(block, dict):
            continue
        mine = block.get("filed")
        if not isinstance(mine, list) or not mine:
            continue
        if not all(isinstance(entry, str) for entry in mine):
            continue
        record = path.parent / "proposals_decision.json"
        if not record.is_file():
            continue
        decision = load(record)
        if not isinstance(decision, dict):
            continue
        theirs = decision.get("filed")
        if not isinstance(theirs, list) or not theirs:
            continue
        if not all(isinstance(entry, str) for entry in theirs):
            continue
        name = f"gates/{path.parent.name}/{path.name}"
        missing = [entry for entry in mine if entry not in theirs]
        extra = [entry for entry in theirs if entry not in mine]
        if missing:
            bad.append(
                f"{name}: it files {', '.join(repr(e) for e in missing)}, which the "
                "decision beside it does not list"
            )
        if extra:
            bad.append(
                f"{name}: the decision beside it files "
                f"{', '.join(repr(e) for e in extra)}, which it does not list"
            )
    return bad


def _gate_dirs_are_rows_the_ledger_files_unbound(root) -> list[str]:
    """A gate directory named like a cycle must be a cycle the ledger files.

    ``benchmarks/results/gates/<run>/`` is where a round's evidence lands, and every
    cycle id in the archive is a six-digit clock stamp, optionally with a ``-rN``
    retry suffix.  The rows point at their own directories, so a directory that
    nothing points back from is evidence no row accounts for: a run whose ledger
    row was lost or renamed, and every reader that walks the rows never sees it.
    Directories that are not cycle ids (``aa_calibration``) are fixtures, not runs.
    Measured: 1626 run-shaped directories, every one filed by a ledger row; the one
    non-cycle directory is the calibration fixture.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not gates.is_dir() or not ledger.is_dir():
        return bad
    pattern = re.compile(r"^\d{6}(?:-r\d+)?$")
    for directory in sorted(p for p in gates.iterdir() if p.is_dir()):
        run = directory.name
        if not pattern.match(run):
            continue
        if not (ledger / f"{run}.json").is_file():
            bad.append(
                f"benchmarks/results/gates/{run}/ holds a run the ledger does not file"
            )
    return bad


RECEIPTS_FILED_AS_LISTS = frozenset({"proposals.json", "b1_smallop_probe.json"})


def _gate_receipts_parse_as_objects_unbound(root) -> list[str]:
    """Every receipt a run directory holds must parse as a JSON object.

    A gate directory is the evidence a round leaves behind, and every reader of it
    opens one file and reads named fields out of one object.  A file that does not
    parse -- a write cut short, a half-flushed merge -- is not a receipt at all: the
    reader either raises or treats the round as silent, and nothing in the archive
    says the evidence is broken.  Measured: 6423 receipts across the run-shaped
    directories, every one parses, and every one is an object except the two shapes
    the archive files as top-level lists (the older ``proposals.json`` filings and
    the b1 dispatch probe).
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    pattern = re.compile(r"^\d{6}(?:-r\d+)?$")
    for directory in sorted(p for p in gates.iterdir() if p.is_dir()):
        run = directory.name
        if not pattern.match(run):
            continue
        for receipt in sorted(directory.iterdir()):
            if not receipt.is_file() or receipt.suffix != ".json":
                continue
            label = f"benchmarks/results/gates/{run}/{receipt.name}"
            if receipt.name in RECEIPTS_FILED_AS_LISTS:
                continue
            try:
                payload = json.loads(receipt.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                bad.append(f"{label} does not parse as JSON ({type(exc).__name__})")
                continue
            if not isinstance(payload, dict):
                bad.append(f"{label} parses as a {type(payload).__name__}, not a receipt object")
    return bad


PERF_INDEX_ECHO_GRANDFATHERED = frozenset({"234625"})


def _receipt_perf_index_is_the_rows_unbound(root) -> list[str]:
    """The perf_index a no_gate receipt files must be the number its row files.

    ``gate_artifact`` is the row's pointer at the receipt it was written from, so the
    two answers to "what did this round measure" have to be the same answer: the row
    is what every trend page and registry tally counts, and the receipt is what a
    reviewer opens when they doubt the row.  A receipt that files 1.0 while the row
    files null reads as a measured round that the archive never counted.  Measured:
    1456 rows file both sides, every one agrees but 234625, whose receipt files 1.0
    from a superseded shape while its row files null -- grandfathered rather than
    rewritten, because the archive is append-only.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not ledger.is_dir() or not gates.is_dir():
        return bad
    for row_path in sorted(ledger.glob("*.json")):
        run = row_path.stem
        if run in PERF_INDEX_ECHO_GRANDFATHERED:
            continue
        row = load(row_path)
        if not isinstance(row, dict):
            continue
        artifact = row.get("gate_artifact")
        if not isinstance(artifact, str) or not artifact.endswith("no_gate.json"):
            continue
        receipt_path = gates / run / "no_gate.json"
        if not receipt_path.is_file():
            continue
        receipt = load(receipt_path)
        if not isinstance(receipt, dict):
            continue
        if "perf_index" not in row or "perf_index" not in receipt:
            continue
        if receipt.get("perf_index") != row.get("perf_index"):
            bad.append(
                f"{run}: the receipt files perf_index {receipt.get('perf_index')!r} "
                f"while the row files {row.get('perf_index')!r}"
            )
    return bad


FAILURE_REASONS_ECHO_GRANDFATHERED = frozenset({
    "000230", "001654", "010934", "160105", "223016",
    "230430", "231859", "233326", "234759",
})


def _receipt_failure_reasons_are_the_rows_unbound(root) -> list[str]:
    """A no_gate receipt must file the same failure reasons as the row beside it.

    ``failure_reasons`` is the archive's own list of why a round did not land, and it
    is written twice: into the receipt the round produced and into the ledger row that
    files it.  A reader who filters the rows by reason and a reader who opens the
    receipt must reach the same set, or the archive counts a round under one reason
    while its evidence argues another.  Measured: 1036 rows file both sides, all agree
    but nine grandfathered rows -- six file ``no_perf_claim`` against a later
    ``no_unread_variable``, two reword the same timeout paragraph, and one files
    ``no_perf_claim_tooling_round`` against a receipt's prose.  The archive is
    append-only, so those are listed rather than rewritten.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not ledger.is_dir() or not gates.is_dir():
        return bad
    for row_path in sorted(ledger.glob("*.json")):
        run = row_path.stem
        if run in FAILURE_REASONS_ECHO_GRANDFATHERED:
            continue
        row = load(row_path)
        if not isinstance(row, dict):
            continue
        artifact = row.get("gate_artifact")
        if not isinstance(artifact, str) or not artifact.endswith("no_gate.json"):
            continue
        receipt_path = gates / run / "no_gate.json"
        if not receipt_path.is_file():
            continue
        receipt = load(receipt_path)
        if not isinstance(receipt, dict):
            continue
        stated = receipt.get("failure_reasons")
        filed = row.get("failure_reasons")
        if not isinstance(stated, list) or not isinstance(filed, list):
            continue
        if stated != filed:
            bad.append(
                f"{run}: the receipt files reasons {stated!r} while the row files {filed!r}"
            )
    return bad


ROW_SUITE_ECHO_GRANDFATHERED = LEDGER_FOREIGN_RECEIPT_GRANDFATHERED


def _row_suite_is_the_verdict_beside_its_receipt_unbound(root) -> list[str]:
    """A row's suite counts must be the counts its own verdict files.

    Three records answer "how big was the slice this round ran": the ledger row,
    the verdict beside the receipt it cites, and the ``pytest.json`` report in that
    directory.  Two arms compare each of the first two with the report, but a round
    whose report is missing -- the older rounds that only quoted a count -- has no
    third leg, so the row and its verdict were never compared with each other.
    Read one relation per row: open the verdict its ``gate_artifact`` points beside
    and compare the counts both sides state as integers.  Measured: 236 rows state
    ``passed`` on both sides and all 236 agree; the 69 that also state ``files``
    agree too.
    """
    bad: list[str] = []
    base = Path(root)
    ledger = base / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        if path.stem in ROW_SUITE_ECHO_GRANDFATHERED:
            continue
        row = load(path)
        if not isinstance(row, dict):
            continue
        suite = row.get("test_suite")
        pointer = row.get("gate_artifact")
        if not isinstance(suite, dict) or not isinstance(pointer, str) or not pointer.strip():
            continue
        verdict = load(base / pointer.strip())
        if not isinstance(verdict, dict):
            continue
        filed = verdict.get("test_suite")
        if not isinstance(filed, dict):
            continue
        for key in ("files", "passed", "failed"):
            mine = suite.get(key)
            theirs = filed.get(key)
            if isinstance(mine, bool) or not isinstance(mine, int):
                continue
            if isinstance(theirs, bool) or not isinstance(theirs, int):
                continue
            if mine != theirs:
                bad.append(
                    f"{path.stem}: the row files test_suite.{key}={mine}, but the "
                    f"verdict beside its receipt files {theirs}"
                )
    return bad


VERDICT_CHANGED_GRANDFATHERED = frozenset({"160133", "162206", "163340", "231113"})


def _verdict_changed_files_are_the_rows_unbound(root) -> list[str]:
    """Every file a verdict declares changed must be one its row declares too.

    The round states what it changed twice: ``changed_files`` on the verdict beside
    its receipt, and ``changed_files`` on the ledger row that archives the round.
    Both are read -- the verdict by the arms that count what a round shipped, the
    row by the ledger readers -- but they were never compared with each other, so a
    row could understate the round it archives while every arm stayed green and the
    file a reader would miss is exactly the one the verdict already names.

    Read one relation per round: each entry of the verdict's list appears in the
    row's list.  The reverse is not required -- a row may declare the derived
    artifacts its publish rewrote, which no verdict names.

    Measured: 269 rounds state both lists and every entry of the verdict's list is
    on the row's, with four exceptions: the three rounds that cite a foreign
    receipt (160133, 162206, 163340, whose verdicts list a sibling round's files)
    and 231113, whose row was published with the three source files only while its
    verdict also listed the four artifacts below the gate directory.  The archive
    is append-only, so the four are listed here rather than corrected.

    Not judged: a round with no verdict pointer, a verdict that is not an object,
    and a list that is absent, empty or not a list on either side.
    """
    bad: list[str] = []
    base = Path(root)
    ledger = base / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        if path.stem in VERDICT_CHANGED_GRANDFATHERED:
            continue
        row = load(path)
        if not isinstance(row, dict):
            continue
        pointer = row.get("gate_artifact")
        mine = row.get("changed_files")
        if not isinstance(pointer, str) or not pointer.strip():
            continue
        if not isinstance(mine, list) or not mine:
            continue
        verdict = load(base / pointer.strip())
        if not isinstance(verdict, dict):
            continue
        theirs = verdict.get("changed_files")
        if not isinstance(theirs, list) or not theirs:
            continue
        declared = {entry for entry in mine if isinstance(entry, str)}
        missing = [entry for entry in theirs if isinstance(entry, str) and entry not in declared]
        if missing:
            bad.append(
                f"{path.stem}: the verdict beside its receipt declares "
                f"{len(missing)} changed file(s) the row does not: {missing[:3]}"
            )
    return bad


def _pytest_scope_names_its_own_round_unbound(root) -> list[str]:
    """The scope a pytest report cites must be the slice its own round ran.

    ``pytest.json`` names the scope it ran under twice: ``scope_file``, the path the
    command read, and ``command``, the line that read it.  The arms that read the
    scope resolve the file beside the report and compare it to ``files``, but none
    asked whether the path is that round's own slice -- a report could cite the
    scope of another round, and the count it files would then be the count of a
    suite this round never ran, while every arm stayed green.

    Read one relation per report: the base name of the scope it cites carries the
    report's own ``run_id``.  The two rounds that broke this (105130 and 112445,
    whose reports say nothing ran and cite an earlier round's scope) are the same
    two the scope-file arm already grandfathers for the same reason, so the set is
    shared rather than grown.

    Measured: 216 reports cite a scope and 214 carry their own round's id in its
    name.  Not judged: a report with no ``scope_file``, an empty one, one that is
    not a string, and a report whose ``run_id`` is absent.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/pytest.json")):
        if path.parent.name in PYTEST_SCOPE_GRANDFATHERED:
            continue
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        scope = doc.get("scope_file")
        run = doc.get("run_id")
        if not isinstance(scope, str) or not scope.strip():
            continue
        if not isinstance(run, str) or not run.strip():
            continue
        if run.strip() not in Path(scope.strip()).name:
            bad.append(
                f"gates/{path.parent.name}/pytest.json cites the scope "
                f"{Path(scope.strip()).name!r}, which is not this round's slice: "
                f"its name carries no {run.strip()}"
            )
    return bad


def _verdict_base_sha_is_the_rows_unbound(root) -> list[str]:
    """The commit a round started from must be the one its row files too.

    ``base_sha`` is the commit a round branched from, and it is written twice: on
    the verdict beside the receipt, and on the ledger row that archives the round.
    The arms that read ``base_sha`` read it on one side at a time -- a verdict's is
    checked against the commits and the branches -- so the two records could name
    different starting points and every arm would stay green, leaving a reader who
    asks what the round built on with two answers.

    Read one relation per round: where both records state a ``base_sha``, they are
    the same commit, compared as written (the archive stores full lower-case shas
    throughout).  Measured: 160 rounds state both and all 160 agree.  Not judged: a
    round whose verdict pointer is missing, a verdict that is not an object, a
    ``base_sha`` that is absent, empty or not a string on either side.
    """
    bad: list[str] = []
    base = Path(root)
    ledger = base / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        pointer = row.get("gate_artifact")
        mine = row.get("base_sha")
        if not isinstance(pointer, str) or not pointer.strip():
            continue
        if not isinstance(mine, str) or not mine.strip():
            continue
        verdict = load(base / pointer.strip())
        if not isinstance(verdict, dict):
            continue
        theirs = verdict.get("base_sha")
        if not isinstance(theirs, str) or not theirs.strip():
            continue
        if mine.strip() != theirs.strip():
            bad.append(
                f"{path.stem}: the row files base_sha {mine.strip()[:12]}, but the "
                f"verdict beside its receipt files {theirs.strip()[:12]}"
            )
    return bad


def _pytest_command_reads_the_scope_it_cites_unbound(root) -> list[str]:
    """The command a report files must be the line that read the scope it cites.

    ``pytest.json`` states the slice it ran twice: ``scope_file``, the path, and
    ``command``, the line a reader is meant to paste to reproduce it.  One arm
    reads whether the path is this round's own slice; none read whether the two
    agree, so a report could cite one scope and file a command that reads another
    -- or a command that reads no file at all, the "not run" sentences -- and a
    reader trying to reproduce the count would run a different suite than the one
    whose size the report files.

    Read one relation per report: the base name of the cited scope appears in the
    command.  The two rounds that broke it (105130 and 112445) are the rounds
    whose command says nothing ran while the scope field still cites an earlier
    round's file -- the same pair the scope arms already grandfather, so the set is
    shared rather than grown.

    Measured: 216 reports state both and 214 name their scope in the command.  Not
    judged: a report with no ``scope_file`` or no ``command``, an empty one, or one
    that is not a string.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/pytest.json")):
        if path.parent.name in PYTEST_SCOPE_GRANDFATHERED:
            continue
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        scope = doc.get("scope_file")
        command = doc.get("command")
        if not isinstance(scope, str) or not scope.strip():
            continue
        if not isinstance(command, str) or not command.strip():
            continue
        name = Path(scope.strip()).name
        if name not in command:
            bad.append(
                f"gates/{path.parent.name}/pytest.json cites the scope {name!r}, "
                f"but its command does not read it"
            )
    return bad


VERDICT_BRANCH_ECHO_GRANDFATHERED = frozenset({"023003", "052241", "053951", "055436", "060611", "062055", "063237", "064602", "070003", "071002", "072002", "073003"})


def _verdict_branch_is_the_rows_unbound(root) -> list[str]:
    """The branch a verdict was written on must be the branch its row names.

    ``branch`` says which branch the round ran on, and it is written twice: on the
    verdict beside the receipt, and on the ledger row that archives the round.  The
    arms that read a branch read one side at a time -- whether the name denotes the
    round, whether it is the branch the round was cut from -- so the two records
    could name different branches and every arm would stay green, leaving the
    archive with two answers to "what was this round built on".

    Read one relation per round: where both records state a branch, the names are
    equal as written.  Measured: 1357 rounds state both and 1345 agree.  The twelve
    that do not are the archive's two shapes of drift: eleven rounds whose row
    files ``prerelease`` while the verdict files the working branch (the row was
    written after the merge, by hand, in the era before the row was machine-filed),
    and 023003, whose verdict name lost its timestamp in transcription and reads
    ``bench-dev-improved--agent1``.  The archive is append-only, so they are listed
    here rather than corrected.

    Not judged: a round with no verdict pointer, a verdict that is not an object,
    and a ``branch`` that is absent, empty or not a string on either side.
    """
    bad: list[str] = []
    base = Path(root)
    ledger = base / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        if path.stem in VERDICT_BRANCH_ECHO_GRANDFATHERED:
            continue
        row = load(path)
        if not isinstance(row, dict):
            continue
        pointer = row.get("gate_artifact")
        mine = row.get("branch")
        if not isinstance(pointer, str) or not pointer.strip():
            continue
        if not isinstance(mine, str) or not mine.strip():
            continue
        verdict = load(base / pointer.strip())
        if not isinstance(verdict, dict):
            continue
        theirs = verdict.get("branch")
        if not isinstance(theirs, str) or not theirs.strip():
            continue
        if mine.strip() != theirs.strip():
            bad.append(
                f"{path.stem}: the row files branch {mine.strip()!r}, but the verdict "
                f"beside its receipt files {theirs.strip()!r}"
            )
    return bad


def _receipt_base_sha_is_the_decision_beside_it_unbound(root) -> list[str]:
    """A receipt's ``base_sha`` must be the base the decision beside it approves against.

    Two records land in the same gate directory for a round: the receipt that
    files what the round measured (``no_gate.json`` or ``gate.json``) and the
    decision that approves one proposal.  Both state the base the round branched
    from.  Every arm reads one of them against the ledger row, so a reader asks
    the round's starting point twice and gets two answers whenever the receipt
    and its own decision disagree -- the row cannot arbitrate, because a receipt
    that drifts from the row is a different finding.

    Read one relation per gate directory: where both the receipt and the decision
    beside it state a non-blank string, the two must name the same commit (a short
    sha is a prefix of the long one, as elsewhere in this archive).

    Measured: 217 gate directories state a base on both sides, and every one of
    them names the base its own decision approves against.

    Not judged: a gate directory with no receipt or no decision, either record
    stating no ``base_sha``, a blank value, a value that is not a string, and a
    record whose shape is not a JSON object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals_decision.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        approved = doc.get("base_sha")
        if not isinstance(approved, str) or not approved.strip():
            continue
        receipt = None
        for name in ("no_gate.json", "gate.json"):
            candidate = path.parent / name
            if candidate.is_file():
                receipt = (name, load(candidate))
                break
        if receipt is None or not isinstance(receipt[1], dict):
            continue
        name, record = receipt
        stated = record.get("base_sha")
        if not isinstance(stated, str) or not stated.strip():
            continue
        mine = stated.strip()
        theirs = approved.strip()
        if mine.startswith(theirs) or theirs.startswith(mine):
            continue
        bad.append(
            f"{path.parent.name}: its {name} files base_sha {mine!r} but the "
            f"decision beside it approves against {theirs!r}"
        )
    return bad


def _decision_branch_is_the_proposals_it_files_unbound(root) -> list[str]:
    """A decision's ``branch`` must be the branch its own proposals were filed on.

    ``gates/<run>/proposals.json`` files the round's proposals and names the
    branch they were filed against; ``proposals_decision.json`` beside it approves
    one of them and names the same branch again.  The arms that read a branch bind
    the verdict to the ledger row, and the ones that read a filing bind the ids --
    nothing read the branch of the filing itself, so the two records a round files
    first can name two branches while every reader stays green, and a reader
    asking which branch the proposal was filed on gets two answers.

    Read one relation per decision: where both the decision and the filing beside
    it state a non-blank string, the two must name the same branch.

    Measured: 121 decisions state a branch on both sides, and every one of them
    names the branch its own filing names.

    Not judged: a decision with no filing beside it, a filing that is not a JSON
    object, either record stating no ``branch``, a blank value, and a value that
    is not a string.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals_decision.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        decided = doc.get("branch")
        if not isinstance(decided, str) or not decided.strip():
            continue
        filed = load(path.parent / "proposals.json")
        if not isinstance(filed, dict):
            continue
        stated = filed.get("branch")
        if not isinstance(stated, str) or not stated.strip():
            continue
        mine = decided.strip()
        theirs = stated.strip()
        if mine == theirs:
            continue
        bad.append(
            f"{path.parent.name}: the decision names branch {mine!r} but the "
            f"proposals it files were filed on {theirs!r}"
        )
    return bad


PYTEST_BASELINE_GRANDFATHERED = frozenset({"065835", "071611", "115511"})


def _pytest_baseline_is_a_suite_the_archive_recorded_unbound(root) -> list[str]:
    """A round's ``baseline.passed`` must be a count an earlier round recorded.

    ``pytest.json`` states the suite the round starts from in ``baseline``.  By
    construction that is the suite the round before it measured, so the number
    must be one the archive already carries as somebody's ``passed``.  The arms
    that read the baseline compare it to the round's own counts (not below it,
    plus-one arithmetic), and none asks whether the number was ever measured:
    a fabricated baseline -- a round that claims to start from a suite no round
    ever ran -- reads as a legitimate floor and lowers the bar it is compared to.

    Read one relation per gate directory, in the archive's own clock order: the
    baseline count has to appear as the ``passed`` count of a round that finished
    earlier.  A round's own count joins the set after its baseline is read.

    Measured: 222 receipts state a baseline count, and 219 of them name a suite
    the archive recorded earlier.  Three (065835, 071611, 115511) name counts no
    round ever recorded; the archive only appends, so they are grandfathered by
    id rather than rewritten.

    Not judged: a receipt with no ``baseline`` block, a baseline that states no
    ``passed``, a value that is not an integer, and a receipt that is not a JSON
    object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not gates.is_dir():
        return bad

    def clock(run: str):
        row = load(ledger / f"{run}.json")
        if isinstance(row, dict):
            at = row.get("created_at")
            if isinstance(at, str) and at.strip():
                return (0, at.strip(), run)
        return (1, "", run)

    runs = sorted(
        (path.parent.name for path in gates.glob("*/pytest.json")), key=clock
    )
    recorded: set[int] = set()
    for run in runs:
        doc = load(gates / run / "pytest.json")
        if not isinstance(doc, dict):
            continue
        floor = doc.get("baseline")
        stated = floor.get("passed") if isinstance(floor, dict) else None
        if isinstance(stated, int) and not isinstance(stated, bool):
            if stated not in recorded and run not in PYTEST_BASELINE_GRANDFATHERED:
                bad.append(
                    f"{run}: its baseline names {stated} passed, a suite no earlier "
                    f"round recorded"
                )
        measured = doc.get("passed")
        if isinstance(measured, int) and not isinstance(measured, bool):
            recorded.add(measured)
    return bad


def _filing_branch_is_the_receipt_beside_it_unbound(root) -> list[str]:
    """A round's filing and its receipt must name the same branch.

    ``proposals.json`` files the round's proposals and names the branch they were
    filed on; the receipt beside it (``no_gate.json`` or ``gate.json``) names the
    branch the round ran on.  The arms that read a branch bind the verdict to the
    ledger row and the decision to the filing, so the two records a round writes
    first -- its proposals and its receipt -- can disagree while every reader
    stays green, and a reader asking which branch these proposals were filed on
    gets two answers from the same directory.

    Read one relation per gate directory: where both the filing and the receipt
    beside it state a non-blank string, the two must name the same branch.

    Measured: 158 rounds state a branch on both sides, and every one of them names
    the branch its filing was filed on.

    Not judged: a gate directory with no filing or no receipt, either record
    stating no ``branch``, a blank value, and a value that is not a string.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals.json")):
        filed = load(path)
        if not isinstance(filed, dict):
            continue
        stated = filed.get("branch")
        if not isinstance(stated, str) or not stated.strip():
            continue
        receipt = None
        for name in ("no_gate.json", "gate.json"):
            candidate = path.parent / name
            if candidate.is_file():
                receipt = (name, load(candidate))
                break
        if receipt is None or not isinstance(receipt[1], dict):
            continue
        name, record = receipt
        ran = record.get("branch")
        if not isinstance(ran, str) or not ran.strip():
            continue
        mine = stated.strip()
        theirs = ran.strip()
        if mine == theirs:
            continue
        bad.append(
            f"{path.parent.name}: the filing names branch {mine!r} but its {name} "
            f"ran on {theirs!r}"
        )
    return bad


def _decision_branch_is_the_receipt_beside_it_unbound(root) -> list[str]:
    """A decision's ``branch`` must be the branch the receipt beside it ran on.

    A gate directory holds the receipt of the round and, for a round that filed a
    decision, the decision record.  Both name the branch the round ran on.  The
    arms that read a branch bind the verdict to the ledger row, the decision to
    its filing and the filing to the receipt, so the pair a reader is most likely
    to open together -- the receipt and the decision in the same directory -- was
    the one pair nothing read: they can name two branches while every other edge
    of that chain stays green, because neither of them is the row.

    Read one relation per decision: where both the decision and the receipt beside
    it state a non-blank string, the two must name the same branch.

    Measured: 750 decisions state a branch on both sides, and every one of them
    names the branch its receipt ran on.

    Not judged: a decision with no receipt beside it, a receipt that is not a JSON
    object, either record stating no ``branch``, a blank value, and a value that
    is not a string.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals_decision.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        decided = doc.get("branch")
        if not isinstance(decided, str) or not decided.strip():
            continue
        receipt = None
        for name in ("no_gate.json", "gate.json"):
            candidate = path.parent / name
            if candidate.is_file():
                receipt = (name, load(candidate))
                break
        if receipt is None or not isinstance(receipt[1], dict):
            continue
        name, record = receipt
        ran = record.get("branch")
        if not isinstance(ran, str) or not ran.strip():
            continue
        mine = decided.strip()
        theirs = ran.strip()
        if mine == theirs:
            continue
        bad.append(
            f"{path.parent.name}: the decision names branch {mine!r} but its "
            f"{name} ran on {theirs!r}"
        )
    return bad


RECEIPT_CHANGED_FILES_GRANDFATHERED = frozenset(
    {"130444", "181245", "183513", "231113", "233002"}
)


def _receipt_changed_files_are_the_rows_unbound(root) -> list[str]:
    """The files a receipt says the round changed must be the row's list.

    A round's diff is written twice: in the receipt that files what it built
    (``no_gate.json`` or ``gate.json``) and in the ledger row that registers it.
    The arms read the row's list for uniqueness and hold the decision's landed
    files and the verdict's copy against it, but the receipt's own copy was never
    read against the row -- so the two records can describe two different diffs
    while every reader stays green, and the receipt a reader opens first names
    files the round's own row does not.

    Read one relation per round: where both the row and its receipt state a
    non-empty list of strings, the two lists must name the same files in any
    order.

    Measured: 296 rows state a file list on both sides, and 291 of them name the
    same files.  The five that differ (130444, 181245, 183513, 231113, 233002) are
    transcription differences -- a receipt that lists its own artifacts where the
    row trims them, or a row that later grew the ledger file -- and the archive
    only appends, so they are grandfathered by id.

    Not judged: a row with no receipt, either side stating no list, an empty list,
    a list that carries anything other than strings, and a receipt whose shape is
    not a JSON object.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not ledger.is_dir() or not gates.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        stated = row.get("changed_files")
        if (
            not isinstance(stated, list)
            or not stated
            or not all(isinstance(item, str) for item in stated)
        ):
            continue
        run = path.stem
        receipt = None
        for name in ("no_gate.json", "gate.json"):
            candidate = gates / run / name
            if candidate.is_file():
                receipt = (name, load(candidate))
                break
        if receipt is None or not isinstance(receipt[1], dict):
            continue
        name, record = receipt
        claimed = record.get("changed_files")
        if (
            not isinstance(claimed, list)
            or not claimed
            or not all(isinstance(item, str) for item in claimed)
        ):
            continue
        if sorted(claimed) == sorted(stated):
            continue
        if run in RECEIPT_CHANGED_FILES_GRANDFATHERED:
            continue
        only_receipt = sorted(set(claimed) - set(stated))
        only_row = sorted(set(stated) - set(claimed))
        parts = []
        if only_receipt:
            parts.append("its " + name + " lists " + repr(only_receipt[0]) + " only")
        if only_row:
            parts.append("the row lists " + repr(only_row[0]) + " only")
        bad.append(f"{run}: the two diffs differ -- " + "; ".join(parts))
    return bad


def _decision_lane_count_is_the_proposals_it_files_unbound(root) -> list[str]:
    """A decision's ``lane_count`` must be the number of proposals it files.

    A decision record states two things about the same filing: ``lane_count``,
    the tally of lanes that reported, and ``filed``, the list of proposal ids it
    registers.  Readers that summarize a round read the number and readers that
    audit it walk the list, and nothing compared the two -- a round that files
    three proposals could claim eight lanes, and the dashboard would show eight
    lanes of work while the decision itself names only three.

    Read one relation per decision: where ``lane_count`` is an integer and
    ``filed`` is a non-empty list, the count must be the length of the list.

    Measured: 360 decisions state both, and all 360 agree.  The archive only
    appends, so nothing is grandfathered.

    Not judged: a decision that states no ``lane_count``, one whose count is not
    an integer, an empty or missing ``filed`` list, and a record that is not a
    JSON object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals_decision.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        stated = doc.get("lane_count")
        if isinstance(stated, bool) or not isinstance(stated, int):
            continue
        filed = doc.get("filed")
        if not isinstance(filed, list) or not filed:
            continue
        if stated == len(filed):
            continue
        bad.append(
            f"{path.parent.name}: it states {stated} lane(s) but files "
            f"{len(filed)} proposal(s)"
        )
    return bad


ROW_PROPOSAL_ID_GRANDFATHERED = frozenset(
    {"001801", "055236", "134302", "145004", "151003", "152040"}
)


def _row_proposal_id_is_one_the_decision_filed_unbound(root) -> list[str]:
    """A row's ``proposal_id`` must be one of the proposals its decision filed.

    The ledger row credits the proposal the round built, in ``proposal_id``; the
    decision beside it registers what was actually filed, in ``filed``.  The arms
    read the decision's approval and the row's own signoff, but nothing tied the
    credited proposal back to the filing -- so a row can credit a proposal no
    lane ever filed, and the record that answers "what was built this round"
    points at a proposal the round's own decision does not know.

    Read one relation per round: where the row states a non-blank proposal id and
    the decision states a non-empty ``filed`` list of strings, the credited id
    must appear in that list.

    Measured: 431 rows state both, and 425 credit a filed proposal.  The six that
    differ (001801, 055236, 134302, 145004, 151003, 152040) are older rounds whose
    rows credited a lane label or a foreign round's id where the decision filed
    ``wN``/``laneN`` handles, and the archive only appends, so they are
    grandfathered by id.

    Not judged: a row with no ``proposal_id``, a blank value, a value that is not
    a string, a round with no decision, an empty or missing ``filed`` list, and a
    decision that is not a JSON object.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not ledger.is_dir() or not gates.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        credited = row.get("proposal_id")
        if not isinstance(credited, str) or not credited.strip():
            continue
        run = path.stem
        decision = gates / run / "proposals_decision.json"
        if not decision.is_file():
            continue
        doc = load(decision)
        if not isinstance(doc, dict):
            continue
        filed = doc.get("filed")
        if (
            not isinstance(filed, list)
            or not filed
            or not all(isinstance(item, str) for item in filed)
        ):
            continue
        if credited in filed:
            continue
        if run in ROW_PROPOSAL_ID_GRANDFATHERED:
            continue
        bad.append(
            f"{run}: it credits {credited!r} but its decision filed "
            + ", ".join(repr(item) for item in filed)
        )
    return bad


def _runbook_sections_are_numbered_once_and_in_order_unbound(root) -> list[str]:
    """The runbook's section numbers must be unique and strictly rising.

    ``docs/CYCLE_RUNBOOK.md`` is the archive's prose log: each cycle appends one
    arm section and one result section, and the numbers in the headings are what
    readers cite when they point at a finding.  Nothing read those numbers, so a
    section could reuse a number already spent -- two findings answering to the
    same citation -- or be appended under a number smaller than the one above it,
    and every cross-reference in the file would silently point at the wrong text.

    Read one relation per file: the numbers parsed from the ``## <major>.<minor>``
    headings must appear once each and must rise down the page.

    Measured: 540 numbered sections, all 540 distinct and strictly rising.

    Not judged: a missing runbook, and headings whose number is not two integers.
    """
    bad: list[str] = []
    path = Path(root) / "docs" / "CYCLE_RUNBOOK.md"
    if not path.is_file():
        return bad
    text = path.read_text(encoding="utf-8", errors="replace")
    seen: dict[tuple[int, int], int] = {}
    previous: tuple[int, int] | None = None
    for line in text.splitlines():
        if not line.startswith("## "):
            continue
        match = re.match(r"## (\d+)\.(\d+)", line)
        if match is None:
            continue
        number = (int(match.group(1)), int(match.group(2)))
        label = f"{number[0]}.{number[1]:03d}"
        if number in seen:
            bad.append(f"section {label} is numbered twice")
        elif previous is not None and number <= previous:
            bad.append(
                f"section {label} is numbered after {previous[0]}.{previous[1]:03d}"
            )
        seen[number] = seen.get(number, 0) + 1
        if previous is None or number > previous:
            previous = number
    return bad


def _landed_files_are_files_the_row_changed_unbound(root) -> list[str]:
    """The files a decision approved must be files its round says it changed.

    A decision records what the approved proposal landed, in
    ``approved.landed.files``; the ledger row records the round's diff, in
    ``changed_files``.  The arms compare the row's diff against the verdict and
    check the landed list for repeats, but nothing asked whether the approved
    files are inside the round's own diff -- so an approval could credit a file
    the row's accounting does not carry, and a reader counting the round's work
    from its row would miss what the approval says was built.

    Read one relation per round: where the row states a non-empty list of strings
    and the decision's ``approved.landed.files`` is a non-empty list of strings,
    every landed file must appear in the row's list.

    Measured: 252 rounds state both, and all 252 credit only files the row
    carries.

    Not judged: a round with no decision or no row, either side stating no list,
    an empty list, a list carrying anything other than strings, a decision whose
    ``approved`` has no ``landed`` block, and a record that is not a JSON object.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not ledger.is_dir() or not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals_decision.json")):
        run = path.parent.name
        row = load(ledger / f"{run}.json")
        if not isinstance(row, dict):
            continue
        carried = row.get("changed_files")
        if (
            not isinstance(carried, list)
            or not carried
            or not all(isinstance(item, str) for item in carried)
        ):
            continue
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        approved = doc.get("approved")
        if not isinstance(approved, dict):
            continue
        landed = approved.get("landed")
        if not isinstance(landed, dict):
            continue
        files = landed.get("files")
        if (
            not isinstance(files, list)
            or not files
            or not all(isinstance(item, str) for item in files)
        ):
            continue
        outside = [item for item in files if item not in carried]
        if not outside:
            continue
        bad.append(
            f"{run}: its decision landed " + repr(outside[0])
            + ", which its row does not list"
        )
    return bad


PYTEST_BASELINE_FILES_GRANDFATHERED = frozenset({"213804"})


def _pytest_baseline_files_are_the_previous_round_suite_unbound(root) -> list[str]:
    """A round's ``baseline.files`` must be the scope size the round before ran.

    ``pytest.json`` states the suite the round starts from in
    ``baseline.files``, and the number is by construction the ``files`` count of
    the round before it.  The arms read the baseline's ``passed`` count and the
    round's own scope, but nothing carried the file count from one round to the
    next -- so a round can claim a baseline of 306 files while the round it
    claims to start from ran 307, and the scope drifts without a receipt saying
    so.

    Read one relation per gate directory, in the archive's own clock order: the
    baseline's file count must be the ``files`` count of the round that finished
    before it.  A round's own count becomes the expectation after its baseline is
    read.

    Measured: 68 rounds state both a baseline file count and an earlier round to
    compare it to, and 67 name the earlier round's scope.  One (213804) names 306
    where the round before it ran 307, and the archive only appends, so it is
    grandfathered by id.

    Not judged: a receipt with no ``baseline`` block, a baseline that states no
    ``files``, a value that is not an integer, the first round in clock order, a
    round whose predecessor states no ``files`` count, and a record that is not a
    JSON object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    if not gates.is_dir():
        return bad

    def clock(run: str):
        row = load(ledger / f"{run}.json")
        if isinstance(row, dict):
            at = row.get("created_at")
            if isinstance(at, str) and at.strip():
                return (0, at.strip(), run)
        return (1, "", run)

    runs = sorted(
        (path.parent.name for path in gates.glob("*/pytest.json")), key=clock
    )
    earlier = None
    for run in runs:
        doc = load(gates / run / "pytest.json")
        if not isinstance(doc, dict):
            continue
        floor = doc.get("baseline")
        stated = floor.get("files") if isinstance(floor, dict) else None
        if (
            isinstance(stated, int)
            and not isinstance(stated, bool)
            and isinstance(earlier, int)
            and stated != earlier
            and run not in PYTEST_BASELINE_FILES_GRANDFATHERED
        ):
            bad.append(
                f"{run}: its baseline names {stated} files where the round before "
                f"it ran {earlier}"
            )
        measured = doc.get("files")
        if isinstance(measured, int) and not isinstance(measured, bool):
            earlier = measured
    return bad


DECISION_FILING_GRANDFATHERED = frozenset({"134302", "145004"})


def _decision_files_the_proposals_the_round_wrote_unbound(root) -> list[str]:
    """A decision's ``filed`` list must be the ids the round's proposals carry.

    Two files answer "what did this round file": ``proposals.json``, the lane
    proposals as they were written, and ``proposals_decision.json``, whose
    ``filed`` list registers the same filing for the reader who only opens the
    decision.  The arms read the decision's branch, approve/reject membership and
    lane tally, but nothing compared the registered ids with the ids the round
    actually wrote -- so a decision can file a name no proposal carries, or drop
    a proposal the round submitted, and its own filings read consistently.

    Read one relation per round: where the decision's ``filed`` is a non-empty
    list of strings and the round's ``proposals.json`` is a non-empty list of
    objects that each carry a string ``id``, the two sets of ids must be equal.

    Measured: 72 rounds state both, and 70 register exactly the ids their
    proposals carry.  Two (134302, 145004) registered ``w1``..``w8`` handles over
    proposals filed under descriptive ids, and the archive only appends, so they
    are grandfathered by id.

    Not judged: a round without a decision or a proposal file, either side absent
    or empty, a proposal without a string id, a ``filed`` entry that is not a
    string, and a record that is not a JSON object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals_decision.json")):
        run = path.parent.name
        decision = load(path)
        if not isinstance(decision, dict):
            continue
        filed = decision.get("filed")
        if (
            not isinstance(filed, list)
            or not filed
            or not all(isinstance(item, str) for item in filed)
        ):
            continue
        written = load(path.parent / "proposals.json")
        if not isinstance(written, dict):
            continue
        proposals = written.get("proposals")
        if not isinstance(proposals, list) or not proposals:
            continue
        ids: list[str] = []
        ok = True
        for proposal in proposals:
            if not isinstance(proposal, dict):
                ok = False
                break
            pid = proposal.get("id")
            if not isinstance(pid, str):
                ok = False
                break
            ids.append(pid)
        if not ok:
            continue
        if set(ids) == set(filed):
            continue
        if run in DECISION_FILING_GRANDFATHERED:
            continue
        unregistered = sorted(set(ids) - set(filed))
        unmatched = sorted(set(filed) - set(ids))
        if unregistered:
            bad.append(
                f"{run}: its decision does not register " + repr(unregistered[0])
                + ", which its proposals file"
            )
        else:
            bad.append(
                f"{run}: its decision registers " + repr(unmatched[0])
                + ", which no proposal carries"
            )
    return bad


def _decision_approves_a_proposal_it_files_unbound(root) -> list[str]:
    """A decision's approved proposal must be one of the proposals it files.

    ``proposals_decision.json`` states the round's filings twice: ``proposals.filed``
    is the list of ids the round registered and ``proposals.approved`` is the one
    proposal the TL let through.  The arms hold the filed list against
    ``proposals.json`` and the row's proposal id against the filed list, but the
    decision's own approved id was never read against its own filing -- so a
    decision could approve a name that appears in no filing, and the reader who
    opens the approval finds no filed proposal to follow.

    Read one relation per decision: where ``proposals.filed`` is a non-empty list
    of strings and ``proposals.approved`` is a non-empty string, the approved id
    must appear in the filed list.

    Measured: 185 decisions state both sides, and every approved id is one of the
    ids it files.  Two decisions (001001, 235001) state an empty string for
    ``approved`` -- no approval that round -- and are not judged.

    Not judged: a missing or non-object decision, no ``proposals`` object, either
    side absent or empty, a filed list carrying anything but strings, and an
    approved value that is not a string.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals_decision.json")):
        record = load(path)
        if not isinstance(record, dict):
            continue
        proposals = record.get("proposals")
        if not isinstance(proposals, dict):
            continue
        filed = proposals.get("filed")
        if (
            not isinstance(filed, list)
            or not filed
            or not all(isinstance(item, str) for item in filed)
        ):
            continue
        approved = proposals.get("approved")
        if not isinstance(approved, str) or not approved:
            continue
        if approved in filed:
            continue
        bad.append(
            f"{path.parent.name} approves {approved} but files "
            + ", ".join(sorted(filed))
        )
    return bad


def _receipt_files_the_proposals_the_round_wrote_unbound(root) -> list[str]:
    """A receipt's filed ids must be the ids the round's proposals carry.

    ``no_gate.json`` (or ``gate.json``) states ``proposals.filed``: the ids the
    round registered.  The arms hold that list for uniqueness and against the
    decision beside it, and they hold the *decision's* copy against
    ``proposals.json``; the receipt's own copy was never read against the round's
    proposals -- so a receipt could register an id the round never wrote, or drop
    one the round did write, while the decision's list stayed correct and no
    reader noticed the receipt a reviewer opens first disagreeing with the filing.

    Read one relation per round: where ``proposals.filed`` on the receipt is a
    non-empty list of strings, the round's ``proposals.json`` is a non-empty list
    whose every item is an object carrying a string ``id``, the two id sets must
    be equal.

    Measured: 82 receipts state a filed list over a round that wrote proposals,
    and 80 of them register exactly the ids those proposals carry.  Two (134302,
    145004) register the ``w1``..``w8`` handles of descriptive proposal ids and
    are the pair the decision side already exempts, so the archive's existing
    exemption is reused rather than widened.

    Not judged: a round with no receipt, a receipt with no ``proposals`` object,
    either side absent or empty, a filed list carrying anything but strings, a
    proposal that is not an object or carries no string ``id``.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals.json")):
        run = path.parent.name
        written = load(path)
        if not isinstance(written, dict):
            continue
        proposals = written.get("proposals")
        if not isinstance(proposals, list) or not proposals:
            continue
        ids: list[str] = []
        ok = True
        for proposal in proposals:
            if not isinstance(proposal, dict):
                ok = False
                break
            pid = proposal.get("id")
            if not isinstance(pid, str):
                ok = False
                break
            ids.append(pid)
        if not ok:
            continue
        for name in ("no_gate.json", "gate.json"):
            receipt_path = path.parent / name
            if not receipt_path.is_file():
                continue
            receipt = load(receipt_path)
            block = receipt.get("proposals") if isinstance(receipt, dict) else None
            filed = block.get("filed") if isinstance(block, dict) else None
            if (
                not isinstance(filed, list)
                or not filed
                or not all(isinstance(item, str) for item in filed)
            ):
                continue
            if set(filed) == set(ids):
                continue
            if run in DECISION_FILING_GRANDFATHERED:
                continue
            unregistered = sorted(set(ids) - set(filed))
            unmatched = sorted(set(filed) - set(ids))
            if unregistered:
                bad.append(
                    f"{run}: its receipt does not register " + repr(unregistered[0])
                    + ", which its proposals file carry"
                )
            else:
                bad.append(
                    f"{run}: its receipt registers " + repr(unmatched[0])
                    + ", which no proposal carries"
                )
            break
    return bad


def _receipt_approves_the_proposal_its_decision_approved_unbound(root) -> list[str]:
    """A receipt's approved proposal must be the one its decision approved.

    ``no_gate.json`` (or ``gate.json``) carries ``proposals.approved``: the id the
    round says the TL let through.  The arms bind the receipt's ``tl_proposal_id``
    receipt, its filed list, its branch and its changed files, and they bind the
    row's proposal id to the decision's approval -- but the receipt's own copy of
    the approval was never read, so a receipt could credit the round's landing to
    a proposal its decision never approved, and the two records a reviewer reads
    side by side would name different work.

    Read one relation per round: where the receipt's ``proposals.approved`` is a
    non-empty string and the decision beside it states ``proposals.approved`` as a
    non-empty string, the two ids must be equal.

    Measured: 159 receipts state an approval over a decision that states one, and
    every pair names the same id.

    Not judged: a round with no decision, a decision or receipt without a
    ``proposals`` object, either side absent or empty, and a value that is not a
    string.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals_decision.json")):
        run = path.parent.name
        decision = load(path)
        block = decision.get("proposals") if isinstance(decision, dict) else None
        approved = block.get("approved") if isinstance(block, dict) else None
        if not isinstance(approved, str) or not approved:
            continue
        for name in ("no_gate.json", "gate.json"):
            receipt_path = path.parent / name
            if not receipt_path.is_file():
                continue
            receipt = load(receipt_path)
            filed = receipt.get("proposals") if isinstance(receipt, dict) else None
            stated = filed.get("approved") if isinstance(filed, dict) else None
            if not isinstance(stated, str) or not stated:
                continue
            if stated == approved:
                continue
            bad.append(
                f"{run}: its receipt approves {stated} but its decision approves "
                f"{approved}"
            )
            break
    return bad


TEST_FLAG_GRANDFATHERED = frozenset({"110539"})


def _test_flag_is_the_verdict_its_own_suite_records_unbound(root) -> list[str]:
    """A row's ``G1_tests`` square must be the verdict its suite records.

    ``_accepted_without_test_evidence`` asks only whether an *accepted* row says
    True, and ``_test_anchor`` re-derives a True square from the cited artifact;
    nothing reads the reverse direction, so a row can record zero failures in its
    own ``test_suite`` and still carry ``G1_tests: false``.  The gate square and
    the suite count are two records of one verdict -- a reader who opens the row
    sees a red test gate over a clean suite and cannot tell which record to trust.

    Read one relation per row: where ``test_suite.failed`` is an integer and
    ``gates.G1_tests`` is a boolean, the square must be true exactly when the
    failure count is zero.

    Measured: 309 rows state both, and 308 of them agree.  One (110539) records
    zero failures under a false square; the archive only appends, so it is
    grandfathered by id.

    Not judged: a row with no ``test_suite`` or no ``gates`` object, a failure
    count that is not an integer, and a square that is neither true nor false.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        suite = row.get("test_suite")
        gates = row.get("gates")
        if not isinstance(suite, dict) or not isinstance(gates, dict):
            continue
        failed = suite.get("failed")
        if not isinstance(failed, int) or isinstance(failed, bool):
            continue
        square = gates.get("G1_tests")
        if not isinstance(square, bool):
            continue
        if square == (failed == 0):
            continue
        if path.stem in TEST_FLAG_GRANDFATHERED:
            continue
        bad.append(
            f"{path.stem}: G1_tests={square!r} but its suite records {failed} failed"
        )
    return bad


def _accuracy_flag_is_the_verdict_its_own_block_records_unbound(root) -> list[str]:
    """A row's ``G2_accuracy`` square must be the verdict its accuracy block records.

    ``_accepted_accuracy_evidence`` reads a ticked square and requires the block
    behind it to be full; the reverse direction was never read, so a row can
    record ``accuracy.passed: true`` beside a false ``G2_accuracy`` -- the exact
    mirror of the test-flag arm, one gate over -- and a reader who opens the row
    sees a red accuracy gate over an accuracy block that says the golden cases
    all matched.

    Read one relation per row: where ``gates.G2_accuracy`` is a boolean and
    ``accuracy.passed`` is a boolean, the two must be equal.

    Measured: 130 rows state both -- 124 ticked squares over passed blocks and 6
    unticked squares over failed ones -- and every pair agrees.

    Not judged: a row with no ``gates`` or no ``accuracy`` object, and either
    side stated as something other than a boolean.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for path in sorted(ledger.glob("*.json")):
        row = load(path)
        if not isinstance(row, dict):
            continue
        gates = row.get("gates")
        block = row.get("accuracy")
        if not isinstance(gates, dict) or not isinstance(block, dict):
            continue
        square = gates.get("G2_accuracy")
        passed = block.get("passed")
        if not isinstance(square, bool) or not isinstance(passed, bool):
            continue
        if square == passed:
            continue
        bad.append(
            f"{path.stem}: G2_accuracy={square!r} but its accuracy block records "
            f"passed={passed!r}"
        )
    return bad


def _pytest_suite_size_is_the_counts_it_reports_unbound(root) -> list[str]:
    """A pytest record's ``suite_size`` must be the tests its own counts add up to.

    ``gates/<run>/pytest.json`` states the slice it ran twice: ``suite_size`` is
    how many tests the round says the slice holds, and ``passed`` / ``failed`` /
    ``errors`` / ``skipped`` are what came back from it.  The arms that read this
    record read the counts -- the row's echo of them, the raw summary, the
    baseline, the file list -- and never read ``suite_size`` at all, so a record
    can carry a slice size that is not the tests it reports: the round claims a
    wider or narrower scope than its own result line, and every board that
    quotes the size while the counts come from the line shows two numbers for
    one run.

    Read one relation per record: ``suite_size`` equals the sum of the counts the
    record states.  A count the record does not state is not read as a zero it
    declared -- the older records keep only ``passed`` and ``failed`` -- so each
    record is judged against the parts it writes and no other.

    Measured: 386 records state ``suite_size``; 383 state ``passed`` and
    ``failed``, 3 state all four counts, and every record's size is the sum of
    the parts it writes.

    Not judged: a record without ``suite_size``, a size that is not an integer
    (``true`` is an integer in Python and is not a count), a record that states
    no count at all, and a file whose shape is not an object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    parts = ("passed", "failed", "errors", "skipped")
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        size = doc.get("suite_size")
        if not isinstance(size, int) or isinstance(size, bool):
            continue
        stated = [
            (name, doc.get(name))
            for name in parts
            if isinstance(doc.get(name), int) and not isinstance(doc.get(name), bool)
        ]
        if not stated:
            continue
        total = sum(value for _, value in stated)
        if size != total:
            run = doc.get("run_id") or path.parent.name
            breakdown = " + ".join(f"{name} {value}" for name, value in stated)
            bad.append(
                f"{run}: the record says the suite holds {size} tests but its own "
                f"counts add up to {total} ({breakdown}), so the size it quotes is "
                "not the slice it reports"
            )
    return bad


def _pytest_new_tests_are_the_growth_it_reports_unbound(root) -> list[str]:
    """A pytest record's ``new_tests`` must be the growth its own counts show.

    A round's ``pytest.json`` says how many tests it added in ``new_tests`` and
    says what came back from the slice in ``passed``, over the ``baseline`` it
    states for the round before.  The arms that read the baseline read its file
    count; the arms that read the run read ``passed`` and the raw summary; none
    of them reads ``new_tests`` at all, so a record can claim a number of new
    tests that is not the growth it reports -- a note copied from a neighbour
    round, or a count from before the construction commit landed -- and the
    round advertises work its own result line does not show.

    Read one relation per record: ``new_tests`` is ``passed`` minus the baseline.
    The baseline is the previous passed count; the records write it as a bare
    integer in the early era (their own note reads it that way: "5086 = 5081
    passed last round + 5 net new tests") and as a block carrying ``passed`` in
    the later one, so both spellings are read and no other is.

    Measured: 242 records state ``new_tests`` beside a baseline and a passed
    count, and every one of them adds up: the growth it claims is the growth it
    reports.

    Not judged: a record without ``new_tests``, a count that is not an integer
    (``true`` is an integer in Python and is not a count), a baseline in neither
    spelling, a baseline that states no passed count, a record without a passed
    count, and a file whose shape is not an object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        new = doc.get("new_tests")
        if not isinstance(new, int) or isinstance(new, bool):
            continue
        passed = doc.get("passed")
        if not isinstance(passed, int) or isinstance(passed, bool):
            continue
        floor = doc.get("baseline")
        if isinstance(floor, dict):
            floor = floor.get("passed")
        if not isinstance(floor, int) or isinstance(floor, bool):
            continue
        growth = passed - floor
        if growth != new:
            run = doc.get("run_id") or path.parent.name
            bad.append(
                f"{run}: the record says it added {new} tests but its passed count "
                f"went {floor} -> {passed}, a growth of {growth}, so the work it "
                "claims is not the work its own slice reports"
            )
    return bad


def _quoted_result_line_is_the_passed_count_beside_it_unbound(root) -> list[str]:
    """A suite block's quoted result line must carry the passed count it files.

    The receipts in ``gates/<run>/`` quote the run twice: ``result`` is the line
    pytest printed -- ``994 passed, 1 warning in 36.10s`` -- and ``passed`` is the
    same outcome filed as a number beside it.  The arm that reads quoted lines
    reads ``raw`` on the round's own ``pytest.json``; no arm reads a block's
    ``result`` at all, so a receipt can quote a green line over a number that is
    not that line's: the board prints the number, the prose quotes the run, and
    the two halves of one receipt disagree about how much green the round had.

    Read one relation per block: where a block states ``result`` (a line led by
    a count of passed tests) and ``passed`` (an integer count), the line's count
    is the number filed beside it.

    Measured: 192 blocks across the receipts quote such a line beside a passed
    count, and every quote carries the number beside it.

    Not judged: a block without ``result``, a line that does not open with a
    passed-test count, a ``passed`` that is not an integer (``true`` is an
    integer in Python and is not a count), a block reached through a value that
    is not a mapping or a list, and a file whose shape is not an object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    quoted_re = re.compile(r"\s*(\d+)\s+passed\b")

    def blocks(doc):
        stack = [doc]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                if "result" in node:
                    yield node
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)

    for path in sorted(gates.glob("*/*.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        for block in blocks(doc):
            line = block.get("result")
            if not isinstance(line, str):
                continue
            found = quoted_re.match(line)
            if not found:
                continue
            passed = block.get("passed")
            if not isinstance(passed, int) or isinstance(passed, bool):
                continue
            quoted = int(found.group(1))
            if quoted != passed:
                bad.append(
                    f"{path.parent.name}: {path.name} quotes {quoted} passed but files "
                    f"{passed} beside it, so the receipt's own line and its own count "
                    "are two different runs"
                )
    return bad


def _receipt_suite_size_is_the_counts_it_reports_unbound(root) -> list[str]:
    """A receipt's suite block must state its size as the counts it reports.

    The receipts a round files beside its run -- ``no_gate.json``, ``gate.json``
    and ``proposals_decision.json`` -- each restate the suite in a ``test_suite``
    block: ``suite_size`` is how many tests the slice held and ``passed`` /
    ``failed`` / ``errors`` / ``skipped`` are what came back from it.  The arm
    that reads the size reads the round's own ``pytest.json`` and only that file,
    so a receipt can restate a slice size that is not the counts in the block it
    writes: the board quotes the size from the receipt and the counts from the
    record, and one round is two sizes to two readers.

    Read one relation per block: ``suite_size`` equals the sum of the counts the
    block states.  A count the block does not state is not read as a zero it
    declared -- the older receipts keep only ``passed`` and ``failed`` -- so each
    block is judged against the parts it writes and no other.

    Measured: 272 receipt blocks state ``suite_size``, and every size is the sum
    of the parts its own block writes.

    Not judged: a block without ``suite_size``, a size that is not an integer
    (``true`` is an integer in Python and is not a count), a block that states no
    count at all, the round's own ``pytest.json`` (its own arm reads it), and a
    file whose shape is not an object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    parts = ("passed", "failed", "errors", "skipped")
    receipts = ("no_gate.json", "gate.json", "proposals_decision.json")

    def blocks(doc):
        stack = [doc]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                yield node
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)

    for path in sorted(gates.glob("*/*.json")):
        if path.name not in receipts:
            continue
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        for block in blocks(doc):
            size = block.get("suite_size")
            if not isinstance(size, int) or isinstance(size, bool):
                continue
            stated = [
                (name, block.get(name))
                for name in parts
                if isinstance(block.get(name), int)
                and not isinstance(block.get(name), bool)
            ]
            if not stated:
                continue
            total = sum(value for _, value in stated)
            if size != total:
                breakdown = " + ".join(f"{name} {value}" for name, value in stated)
                bad.append(
                    f"{path.parent.name}: {path.name} says the suite holds {size} tests "
                    f"but its own block counts {total} ({breakdown}), so the size the "
                    "receipt restates is not the run it restates"
                )
    return bad


def _branch_inventory_has_code_is_the_files_it_lists_unbound(root) -> list[str]:
    """A branch's has-code flag must be the code files it lists beside it.

    ``branch_inventory.json`` is the tray a round files when it takes stock of the
    branches the bench left behind: each entry names a branch, the files its
    unlanded commits touch (``code_files``) and a ``has_code`` flag saying whether
    any of them is code.  Nothing compared the flag to the list it stands for, so
    an entry could say a branch carries code while listing no code file -- or say
    it carries none while listing three -- and the reader that sorts the tray on
    the flag and the reader that opens the files get two different branches.

    Read one relation per entry: ``has_code`` is true exactly when the entry's own
    ``code_files`` list is not empty.  The flag is what the entry declares about
    its own list, not a claim about the branch on disk.

    Measured: 355 inventory entries state ``has_code`` and ``code_files``, and
    every flag agrees with the list it stands for.

    Not judged: an entry without both keys, a flag that is not a boolean (``0``
    and ``1`` are integers and are not a declared yes or no), a ``code_files``
    that is not a list (a bare count is not the files), and a file whose shape is
    not an object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad

    def blocks(doc):
        stack = [doc]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                yield node
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)

    for path in sorted(gates.glob("*/branch_inventory.json")):
        doc = load(path)
        for block in blocks(doc):
            flag = block.get("has_code")
            files = block.get("code_files")
            if not isinstance(flag, bool) or not isinstance(files, list):
                continue
            if flag != bool(files):
                name = block.get("name") or block.get("branch") or "(unnamed branch)"
                bad.append(
                    f"{path.parent.name}: {path.name} says {name} has_code="
                    f"{'true' if flag else 'false'} but lists {len(files)} code "
                    f"file(s), so the flag a reader sorts on is not the list it sorts"
                )
    return bad


def _branch_inventory_code_files_are_among_the_files_it_lists_unbound(root) -> list[str]:
    """A branch's code files must be among the files its commits touch.

    ``branch_inventory.json`` files each branch twice: ``unlanded_files`` is every
    file its unlanded commits change, and ``code_files`` is the code among them --
    the list the round sorts on when it decides which branches are worth carrying.
    Nothing compared the two, so an entry could name a code file it does not list
    as touched: the reader that counts code files and the reader that opens the
    touched files get two different branches, and a file appears in the tray under
    a branch whose commits never touched it.

    Read one relation per entry: every path in ``code_files`` is also in the
    entry's own ``unlanded_files``.  The list of touched files is the wider claim
    the narrower one has to sit inside; the arm does not ask the two lists to be
    equal, because a branch may touch tests and docs beside its code.

    Measured: 355 inventory entries list both keys, and every code file is among
    the files the entry says its commits touch.

    Not judged: an entry missing either key, a value that is not a list of
    strings, and a file whose shape is not an object.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad

    def blocks(doc):
        stack = [doc]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                yield node
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)

    def paths(value):
        if not isinstance(value, list):
            return None
        if not all(isinstance(item, str) for item in value):
            return None
        return value

    for path in sorted(gates.glob("*/branch_inventory.json")):
        doc = load(path)
        for block in blocks(doc):
            code = paths(block.get("code_files"))
            touched = paths(block.get("unlanded_files"))
            if code is None or touched is None:
                continue
            touched_set = set(touched)
            stray = [item for item in code if item not in touched_set]
            if stray:
                name = block.get("name") or block.get("branch") or "(unnamed branch)"
                bad.append(
                    f"{path.parent.name}: {path.name} lists {name} with code file "
                    f"{stray[0]!r} that its {len(touched)} touched file(s) never "
                    "include, so the code the tray sorts on is not the branch it sorts"
                )
    return bad


def _branch_inventory_echo_is_the_ledger_row_it_quotes_unbound(root) -> list[str]:
    """A branch inventory's quoted row must be the row on disk.

    ``branch_inventory.json`` does not only name branches: each entry carries a
    ``ledger`` block quoting the row the branch filed -- its decision, kind,
    branch, proposal and gate artifact.  The tray is what a later round reads to
    decide whether a leftover branch was already judged, so the quote stands in
    for the row; nothing compared the two.  An entry could quote a rejected row
    as accepted, or point at a gate artifact the row does not file, and the round
    that trusts the tray and the round that opens the ledger disagree about the
    branch.

    Read one relation per quoted field: the value the entry quotes equals the
    value ``benchmarks/ledger/<run_id>.json`` states under the same name.  Only
    the fields the quote writes are compared, and only those whose row states
    them -- a quote is judged against the row it names, not against a field the
    row never wrote.

    Measured: 352 entries quote a ledger block, and all 2112 field values they
    quote are the values the named row states.

    Not judged: an entry whose ``ledger`` is absent or not an object, a quote
    with no ``run_id``, a row that is not on disk (the tray is not asked to hold
    the rows it quotes), and a field the quote or the row does not state.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledgers = Path(root) / "benchmarks" / "ledger"
    if not gates.is_dir():
        return bad
    fields = ("decision", "kind", "branch", "proposal_id", "gate_artifact", "perf_index")

    def blocks(doc):
        stack = [doc]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                yield node
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)

    for path in sorted(gates.glob("*/branch_inventory.json")):
        doc = load(path)
        for block in blocks(doc):
            quote = block.get("ledger")
            if not isinstance(quote, dict):
                continue
            run_id = quote.get("run_id")
            if not isinstance(run_id, str) or not run_id:
                continue
            row_path = ledgers / f"{run_id}.json"
            try:
                row = load(row_path)
            except (OSError, ValueError):
                continue
            if not isinstance(row, dict):
                continue
            for field in fields:
                if field not in quote or field not in row:
                    continue
                quoted = quote[field]
                stated = row[field]
                if quoted == stated:
                    continue
                bad.append(
                    f"{path.parent.name}: {path.name} quotes row {run_id} as "
                    f"{field}={quoted!r} but the row states {stated!r}, so the tray "
                    "and the ledger disagree about the branch it carries"
                )
    return bad


def _raw_record_is_the_run_its_filename_names_unbound(root) -> list[str]:
    """A raw record's stated configuration must be the one its name encodes.

    ``benchmarks/results/raw/`` files each run as ``S<scenario>_B<batch>_L<prompt>_out<output>_T<threads>_r<rep>.jsonl``,
    and the first line of the file restates the same run: scenario, batch,
    prompt length, output length, threads.  Every reader of the archive picks a
    file by its name -- ``make_report.py`` builds ``summary.csv`` from the
    summaries, the compare tables pair runs across thread counts -- so a record
    filed as ``T8`` that states ``threads: 16`` is two runs at once: the table
    quotes it under the name it was found by and reports the numbers of a run
    nobody asked for.

    Read one relation per named field: the value the summary line states equals
    the value its own filename encodes.  Only the fields the filename encodes and
    the line states are compared; the repetition index is not read, because it
    numbers repeats and the line keeps no such count.

    Measured: 32 raw files carry the full name pattern and a summary first line,
    and all 160 configurations they name match the configuration they state.

    Not judged: a file whose name does not fit the pattern (``S9_C1.jsonl`` and
    its kin file smoke runs with no configuration in the name), a first line that
    is not a ``summary`` record, and a field the line does not state.
    """
    bad: list[str] = []
    raw = Path(root) / "benchmarks" / "results" / "raw"
    if not raw.is_dir():
        return bad
    pattern = re.compile(
        r"^(S[0-9A-Za-z]+)_B(\d+)_L(\d+)_out(\d+)_T(\d+)_r\d+\.jsonl$"
    )
    numeric = (("batch", 2), ("prompt_len", 3), ("output_len", 4), ("threads", 5))

    for path in sorted(raw.glob("*.jsonl")):
        match = pattern.match(path.name)
        if match is None:
            continue
        try:
            with path.open(encoding="utf-8") as handle:
                first = json.loads(handle.readline())
        except (OSError, ValueError):
            continue
        if not isinstance(first, dict) or first.get("type") != "summary":
            continue
        stated = [("scenario", first.get("scenario"), match.group(1))]
        for field, group in numeric:
            value = first.get(field)
            if isinstance(value, bool) or not isinstance(value, int):
                continue
            stated.append((field, value, int(match.group(group))))
        for field, value, named in stated:
            if value == named:
                continue
            bad.append(
                f"{path.name}: the record states {field}={value!r} but its own "
                f"filename names {named!r}, so the run a reader picks by name is "
                "not the run the file reports"
            )
    return bad


def _summary_row_is_one_run_its_columns_describe_unbound(root) -> list[str]:
    """A results row's columns must describe one run, not two spliced together.

    ``benchmarks/results/summary.csv`` carries one row per measured run, and
    every report, comparison table and release note reads those rows column by
    column: a percentile beside its own p50, the request count beside the batch
    it was issued at, the per-token latency beside the whole-request latency.
    Nothing about the file makes the columns agree, so a row edited in place --
    a p99 lifted from another run, a count left over from a wider batch, a
    per-token figure that is really a whole-request figure -- reads as a run
    that never happened while every column remains a plausible number.

    Read three relations per row, each between columns of the same row:

    * a p99 is an upper order statistic of the same samples as its p50, so it
      cannot sit below the p50 beside it (``ttft``, ``itl`` and ``e2e``);
    * ``tpot_p50_ms`` times the output length is roughly the whole-request
      latency, so the per-token p50 cannot exceed the ``e2e_p50_ms`` it was
      measured inside;
    * ``n_requests`` counts the requests the run issued and ``batch`` is the
      batch they were issued at, so a run that states a batch states it as its
      request count.

    Measured: 20 rows carry the full column set, 56 percentile pairs bracket
    their p50, 18 per-token latencies sit inside their request latency, and 20
    request counts equal their batch.

    Not judged: a row whose columns do not parse as numbers, a cell the writer
    left empty (``S6on``/``S6off`` keep no ``itl`` percentile), and the
    throughput columns, which are quotients of rounded columns and drift.
    """
    bad: list[str] = []
    table = Path(root) / "benchmarks" / "results" / "summary.csv"
    if not table.is_file():
        return bad

    def number(row: dict, column: str):
        value = row.get(column)
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    pairs = (
        ("ttft_p50_ms", "ttft_p99_ms"),
        ("itl_p50_ms", "itl_p99_ms"),
        ("e2e_p50_ms", "e2e_p99_ms"),
    )
    try:
        with table.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, csv.Error):
        return bad
    for row in rows:
        if not isinstance(row, dict):
            continue
        label = "{} B{}".format(row.get("scenario"), row.get("batch"))
        for low, high in pairs:
            floor = number(row, low)
            ceiling = number(row, high)
            if floor is None or ceiling is None:
                continue
            if ceiling >= floor:
                continue
            bad.append(
                f"{label}: the row states {high}={ceiling!r} below its own "
                f"{low}={floor!r}, so the percentile and the p50 beside it "
                "were not measured on the same samples"
            )
        per_token = number(row, "tpot_p50_ms")
        whole = number(row, "e2e_p50_ms")
        if per_token is not None and whole is not None and per_token > whole:
            bad.append(
                f"{label}: the row states tpot_p50_ms={per_token!r} above its "
                f"own e2e_p50_ms={whole!r}, so a per-token latency is longer "
                "than the request it was measured inside"
            )
        count = number(row, "n_requests")
        batch = number(row, "batch")
        if count is not None and batch is not None and count != batch:
            bad.append(
                f"{label}: the row states n_requests={count!r} for batch "
                f"{batch!r}, so the count of requests is not the batch that "
                "issued them"
            )
    return bad


def _results_row_is_a_run_the_raw_archive_holds_unbound(root) -> list[str]:
    """Every results row must be an archived run, and every archived run rowed.

    ``benchmarks/results/summary.csv`` is the table readers quote, and
    ``benchmarks/results/raw/`` is the archive it is built from: each raw file
    opens with a ``summary`` line that states the configuration it ran
    (``scenario``, ``batch``, ``prompt_len``, ``output_len``, ``threads``), and
    ``make_report.py`` turns those lines into one table row per configuration.
    Nothing in either file ties a row back to its file, so a row left behind by
    a re-run whose raw file was pruned -- or a configuration benchmarked but
    never rowed -- reads as the whole measurement while the other half is
    missing from the archive, and the table and the trace disagree about which
    runs exist.

    Read the correspondence in both directions on the configuration alone:

    * a row's stated configuration must be one the archive holds a summary for;
    * an archived summary's configuration must be one the table carries a row
      for.

    Measured: 20 rows and 20 archived configurations, all 20 rows found in the
    archive and all 20 archived configurations found in the table (the 34 raw
    files collapse to 20 configurations because each is repeated).

    Not judged: a row whose configuration cells do not parse as integers, a raw
    first line that is not a ``summary`` or lacks a configuration field, and the
    numbers themselves, which are averaged over repeats and drift.
    """
    bad: list[str] = []
    results = Path(root) / "benchmarks" / "results"
    table = results / "summary.csv"
    raw = results / "raw"
    if not table.is_file() or not raw.is_dir():
        return bad
    fields = ("scenario", "batch", "prompt_len", "output_len", "threads")
    numeric = ("batch", "prompt_len", "output_len", "threads")

    def key(parts):
        if not isinstance(parts, dict):
            return None
        label = parts.get("scenario")
        if not isinstance(label, str) or not label:
            return None
        values = [label]
        for field in numeric:
            value = parts.get(field)
            if isinstance(value, bool):
                return None
            if isinstance(value, str):
                try:
                    value = int(value)
                except ValueError:
                    return None
            if not isinstance(value, int):
                return None
            values.append(value)
        return tuple(values)

    def describe(found):
        return "{} B{} L{} out{} T{}".format(*found)

    archived: dict = {}
    try:
        for path in sorted(raw.glob("*.jsonl")):
            try:
                with path.open(encoding="utf-8") as handle:
                    first = json.loads(handle.readline())
            except (OSError, ValueError):
                continue
            if not isinstance(first, dict) or first.get("type") != "summary":
                continue
            found = key(first)
            if found is None:
                continue
            archived.setdefault(found, path.name)
    except OSError:
        return bad

    rowed: dict = {}
    try:
        with table.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                found = key(row)
                if found is not None:
                    rowed.setdefault(found, True)
    except (OSError, csv.Error):
        return bad

    for found in sorted(set(rowed) | set(archived)):
        rowed_here = found in rowed
        name = archived.get(found)
        if rowed_here and name is not None:
            continue
        if rowed_here:
            bad.append(
                f"summary.csv files a row for {describe(found)}, but no raw file in "
                "benchmarks/results/raw/ opens with a summary for that configuration, "
                "so the table quotes a run the archive does not hold"
            )
        else:
            bad.append(
                f"benchmarks/results/raw/{name} ran {describe(found)}, but summary.csv "
                "carries no row for that configuration, so a measured run never reaches "
                "the table every report reads"
            )
    return bad


def _rejection_names_a_proposal_the_round_filed_unbound(root) -> list[str]:
    """A decision may only reject a proposal the round actually filed.

    A gate directory keeps two halves of one round: ``proposals.json`` lists what
    the lanes filed, and ``proposals_decision.json`` records what the team lead
    did with them -- one ``approved`` and a ``rejected`` list of ``{id, reason}``
    pairs.  The reason is the useful part of a rejection and survives on its own;
    the id is the only thing tying it back to the proposal it answers.  A
    rejection that names no filed proposal is a decision about a proposal nobody
    made -- a stale id left after a re-filing, an id copied from another round --
    so the reader who follows it lands on nothing while the round's real
    rejections stay unrecorded.

    Read one relation: every id in ``rejected`` is one of the ids
    ``proposals.json`` files.  The reference set is the proposals file's own ids,
    not the decision's ``filed`` list, because the proposals file is the half
    that was written before the decision was made.

    Measured: 93 gate directories carry both halves as objects with a proposal
    list and a rejection list, and all 687 rejected ids are ids those rounds
    filed.

    Not judged: a directory missing either half, a half that is not an object or
    whose list is the wrong shape, a proposal without a string id, and a
    rejection entry that is not an object or states no string id.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for directory in sorted(gates.iterdir()):
        if not directory.is_dir():
            continue
        filed_path = directory / "proposals.json"
        decision_path = directory / "proposals_decision.json"
        try:
            filed = load(filed_path)
            decision = load(decision_path)
        except (OSError, ValueError):
            continue
        if not isinstance(filed, dict) or not isinstance(decision, dict):
            continue
        proposals = filed.get("proposals")
        rejected = decision.get("rejected")
        if not isinstance(proposals, list) or not isinstance(rejected, list):
            continue
        ids = {
            proposal.get("id")
            for proposal in proposals
            if isinstance(proposal, dict) and isinstance(proposal.get("id"), str)
        }
        if not ids:
            continue
        for entry in rejected:
            if not isinstance(entry, dict):
                continue
            named = entry.get("id")
            if not isinstance(named, str):
                continue
            if named in ids:
                continue
            bad.append(
                f"gates/{directory.name}: the decision rejects {named!r}, but the "
                "round's proposals.json files no proposal by that id, so the "
                "rejection answers a proposal nobody made"
            )
    return bad


def _results_row_identity_is_the_run_it_summarizes_unbound(root) -> list[str]:
    """A results row must carry the identity of the run it summarizes.

    Each row of ``benchmarks/results/summary.csv`` names what was measured --
    ``tier``, ``model``, ``dtype``, ``device`` and ``status`` -- beside the
    numbers it reports, and every reader that groups or filters the table
    (tier splits in the trend, the CPU-only claims in the release notes) trusts
    those columns to say which run the numbers belong to.  The archive states
    the same five fields on the ``summary`` line each row was built from.  A row
    whose identity drifted from its own trace -- a ``float32`` row carrying a
    ``bfloat16`` label, a failed run filed as ``ok`` -- keeps plausible numbers
    under the wrong name, so a comparison puts it in the wrong group and no
    column of the row disagrees.

    Read one relation per field: for a row whose configuration the archive
    holds, each identity column equals the value the archived summaries for that
    configuration state.  A configuration repeated over several files may state
    the value once, so the row matches if any of its summaries agrees.

    Measured: 20 rows join to their archived runs and all 100 identity cells
    equal the value the archive states.

    Not judged: a row whose configuration cells do not parse as integers, a
    configuration no archived summary states (that is the archive-correspondence
    arm's question), a cell the row leaves empty, and a field the archived line
    does not state.
    """
    bad: list[str] = []
    results = Path(root) / "benchmarks" / "results"
    table = results / "summary.csv"
    raw = results / "raw"
    if not table.is_file() or not raw.is_dir():
        return bad
    fields = ("tier", "model", "dtype", "device", "status")
    numeric = ("batch", "prompt_len", "output_len", "threads")

    def key(parts):
        if not isinstance(parts, dict):
            return None
        label = parts.get("scenario")
        if not isinstance(label, str) or not label:
            return None
        values = [label]
        for field in numeric:
            value = parts.get(field)
            if isinstance(value, bool):
                return None
            if isinstance(value, str):
                try:
                    value = int(value)
                except ValueError:
                    return None
            if not isinstance(value, int):
                return None
            values.append(value)
        return tuple(values)

    archived: dict = {}
    try:
        for path in sorted(raw.glob("*.jsonl")):
            try:
                with path.open(encoding="utf-8") as handle:
                    first = json.loads(handle.readline())
            except (OSError, ValueError):
                continue
            if not isinstance(first, dict) or first.get("type") != "summary":
                continue
            found = key(first)
            if found is None:
                continue
            archived.setdefault(found, []).append(first)
    except OSError:
        return bad
    if not archived:
        return bad

    try:
        with table.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, csv.Error):
        return bad
    for row in rows:
        found = key(row)
        if found is None or found not in archived:
            continue
        sources = archived[found]
        label = "{} B{} L{} out{} T{}".format(*found)
        for field in fields:
            stated = row.get(field)
            if not isinstance(stated, str) or not stated:
                continue
            values = {
                source.get(field)
                for source in sources
                if isinstance(source.get(field), str)
            }
            if not values or stated in values:
                continue
            bad.append(
                f"summary.csv files {label} as {field}={stated!r}, but the run it "
                f"summarizes states {field}={sorted(values)[0]!r}, so the row "
                "carries the numbers under an identity its own trace does not claim"
            )
    return bad


def _results_row_counts_are_the_numbers_its_traces_state_unbound(root) -> list[str]:
    """A results row's counts and capacity figures must be its traces' own.

    ``benchmarks/results/summary.csv`` reports, beside its latency and
    throughput columns, four numbers that are not averages of anything: the
    request count the run issued (``n_requests``), how many times it preempted
    (``preemptions``), the peak cache occupancy (``kv_usage_peak``) and the peak
    resident set (``peak_rss_mb``).  Each is a count or a measured capacity, the
    archive states the same value on the ``summary`` line it was built from, and
    a reader that asks "did this run preempt?" or "which run held more cache?"
    gets the answer from that cell alone.  A cell that drifted from its trace
    reports a run that never happened -- a preemption count of zero beside a
    trace that preempted, a peak RSS from another configuration -- while every
    other column stays plausible.

    Read one relation per column: for a row whose configuration the archive
    holds, each of the four equals the value the archived summaries for that
    configuration state.  A configuration repeated over several files must agree
    with every one of them, because these are counts and capacities rather than
    averages: repeats may differ in timing, not in how many requests were issued.

    Measured: 20 rows join to their archived runs, and all 136 count and capacity
    cells equal the value the archive states.

    Not judged: a row whose configuration cells do not parse as integers, a
    configuration no archived summary states, a cell that does not parse as a
    number, and ``cpu_util``, which the writer rounds and therefore drifts.
    """
    bad: list[str] = []
    results = Path(root) / "benchmarks" / "results"
    table = results / "summary.csv"
    raw = results / "raw"
    if not table.is_file() or not raw.is_dir():
        return bad
    columns = ("n_requests", "preemptions", "kv_usage_peak", "peak_rss_mb")
    numeric = ("batch", "prompt_len", "output_len", "threads")

    def key(parts):
        if not isinstance(parts, dict):
            return None
        label = parts.get("scenario")
        if not isinstance(label, str) or not label:
            return None
        values = [label]
        for field in numeric:
            value = parts.get(field)
            if isinstance(value, bool):
                return None
            if isinstance(value, str):
                try:
                    value = int(value)
                except ValueError:
                    return None
            if not isinstance(value, int):
                return None
            values.append(value)
        return tuple(values)

    def number(value):
        if isinstance(value, bool) or value is None:
            return None
        if isinstance(value, str):
            if not value:
                return None
            try:
                return float(value)
            except ValueError:
                return None
        if isinstance(value, (int, float)):
            return float(value)
        return None

    archived: dict = {}
    try:
        for path in sorted(raw.glob("*.jsonl")):
            try:
                with path.open(encoding="utf-8") as handle:
                    first = json.loads(handle.readline())
            except (OSError, ValueError):
                continue
            if not isinstance(first, dict) or first.get("type") != "summary":
                continue
            found = key(first)
            if found is None:
                continue
            archived.setdefault(found, []).append(first)
    except OSError:
        return bad
    if not archived:
        return bad

    try:
        with table.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, csv.Error):
        return bad
    for row in rows:
        found = key(row)
        if found is None or found not in archived:
            continue
        label = "{} B{} L{} out{} T{}".format(*found)
        for column in columns:
            stated = number(row.get(column))
            if stated is None:
                continue
            for source in archived[found]:
                traced = number(source.get(column))
                if traced is None or traced == stated:
                    continue
                bad.append(
                    f"summary.csv files {label} with {column}={stated!r}, but the "
                    f"trace it summarizes states {column}={traced!r}, so a count "
                    "or a capacity figure names a run the archive does not record"
                )
                break
    return bad


def _registry_digest_is_the_archive_it_pins_unbound(root) -> list[str]:
    """A registry's ledger digest must be the digest of the ledger it names.

    ``benchmarks/results/gate_registry.json`` states ``ledger_digest``, a
    ``sha256:`` value over every ``benchmarks/ledger/*.json`` entry, and every
    reader that wants to know whether the registry still describes the archive
    on disk -- the dashboard, the trend page, a reviewer comparing two runs --
    compares that one string instead of walking 1700 files.  The digest is
    written by ``scripts/gate_registry.py`` and nothing re-derived it afterwards,
    so a row filed without regenerating the registry leaves a digest that pins an
    archive the tree no longer holds, and the comparison answers "unchanged" for
    a ledger that changed.

    Read one relation: the stored digest equals the SHA-256 over the
    (filename, NUL, bytes, NUL) of every ledger entry, sorted by filename --
    the same construction ``gate_registry.py`` writes.

    Measured: 1702 ledger entries hash to the digest the registry stores.

    Not judged: a tree without a registry or without ledger entries, a registry
    that will not parse or is not an object, and a digest that is not a string --
    the registry shape arms report those, and a missing digest is not a wrong one.
    """
    bad: list[str] = []
    results = Path(root) / "benchmarks" / "results"
    ledger = Path(root) / "benchmarks" / "ledger"
    registry = results / "gate_registry.json"
    if not registry.is_file() or not ledger.is_dir():
        return bad
    try:
        with registry.open(encoding="utf-8") as handle:
            document = json.load(handle)
    except (OSError, ValueError):
        return bad
    if not isinstance(document, dict):
        return bad
    stored = document.get("ledger_digest")
    if not isinstance(stored, str) or not stored:
        return bad
    try:
        entries = sorted(ledger.glob("*.json"))
    except OSError:
        return bad
    if not entries:
        return bad
    digest = hashlib.sha256()
    try:
        for path in entries:
            digest.update(path.name.encode("utf-8"))
            digest.update(b"\0")
            digest.update(path.read_bytes())
            digest.update(b"\0")
    except OSError:
        return bad
    computed = "sha256:" + digest.hexdigest()
    if computed != stored:
        bad.append(
            f"gate_registry.json pins the archive with ledger_digest={stored!r}, "
            f"but the {len(entries)} ledger entries it summarizes hash to "
            f"{computed!r}, so the registry describes a ledger the tree no longer "
            "holds and a reader that trusts the digest reads a stale archive"
        )
    return bad


def _dashboard_delta_is_the_ratio_of_the_numbers_beside_it_unbound(root) -> list[str]:
    """A percentage the board prints beside two numbers must be their ratio.

    ``dashboard.json``'s summary states, for each of the three series it plots
    (``b1``, ``b8``, ``prefill_ms``), a delta string such as ``+106.1% vs #1``.
    The string is what a reader quotes when asked how far the project has come:
    it names a percentage and the cycle it is measured from.  Nothing recomputed
    it, so a summary could keep ``+106.1%`` beside numbers that moved, and the
    headline would still read as a measurement of the series it sits in.

    Read one relation per series: the percentage in ``<key>_delta`` equals the
    change from the cycle the string names to the value the summary states,
    rounded the way the writer rounds it (one decimal, explicit sign), and the
    cycle the string names is one the board plots.

    Measured: 3 series, all 3 percentages equal the ratio of the two numbers
    beside them and all 3 name cycle #1.

    Not judged: a board without a summary or without plotted cycles, a series
    either side of which is not a number, a delta that is not a string, and a
    delta without the ``% vs #N`` shape -- the dashboard shape arms report a
    board that will not parse, and a missing delta is not a wrong one.
    """
    bad: list[str] = []
    results = Path(root) / "benchmarks" / "results"
    path = results / "dashboard" / "dashboard.json"
    if not path.is_file():
        return bad
    try:
        with path.open(encoding="utf-8") as handle:
            board = json.load(handle)
    except (OSError, ValueError):
        return bad
    if not isinstance(board, dict):
        return bad
    summary = board.get("summary")
    cycles = board.get("cycles")
    if not isinstance(summary, dict) or not isinstance(cycles, list):
        return bad
    numbered: dict[int, dict] = {}
    for point in cycles:
        if not isinstance(point, dict):
            continue
        number = point.get("n")
        if isinstance(number, bool) or not isinstance(number, int):
            continue
        numbered[number] = point
    if not numbered:
        return bad
    pattern = re.compile(r"^([+-]\d+(?:\.\d+)?)% vs #(\d+)$")

    def number(value):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return float(value)

    for value_key in ("b1", "b8", "prefill_ms"):
        stated = summary.get(value_key + "_delta")
        if not isinstance(stated, str):
            continue
        match = pattern.match(stated.strip())
        if match is None:
            continue
        reported = float(match.group(1))
        ordinal = int(match.group(2))
        base = numbered.get(ordinal)
        if base is None:
            bad.append(
                f"dashboard.json states {value_key}_delta={stated!r}, but the board "
                f"plots no cycle #{ordinal}, so the percentage names a baseline "
                "the page does not hold"
            )
            continue
        start = number(base.get(value_key))
        end = number(summary.get(value_key))
        if start is None or end is None or start == 0.0:
            continue
        computed = round((end / start - 1.0) * 100.0, 1)
        if abs(computed - reported) > 0.05:
            bad.append(
                f"dashboard.json states {value_key}_delta={stated!r}, but its own "
                f"numbers give {value_key} {start!r} at cycle #{ordinal} and "
                f"{end!r} at the latest cycle, a change of {computed:+.1f}%, so the "
                "headline quotes a movement the series it sits beside does not show"
            )
    return bad


def _results_page_table_is_the_row_it_prints_unbound(root) -> list[str]:
    """A table on the results page must print the row the archive holds.

    ``benchmarks/results/RESULTS.md`` is the page a human reads first: its S2
    table prints, one line per batch size, the throughput and latency the sweep
    measured, and the prose beneath it draws the project's conclusions from those
    lines.  ``make_report.py`` writes the table from ``summary.csv``, and nothing
    re-read the page afterwards, so a page generated from an older table -- or a
    table edited by hand -- keeps printing numbers the archive no longer states,
    while every cell in ``summary.csv`` stays true.

    Read one relation per printed cell: for the batch-sweep table whose columns
    name the ``summary.csv`` fields, the number in each row equals the archived
    value for that configuration, to the precision the page prints it.

    Measured: 5 rows, 40 printed cells, all 40 round-trip to the archived row.

    Not judged: a page without the S2 table, columns the page does not print, a
    row whose batch cell does not parse, a configuration the table does not hold,
    and cells holding text rather than a number.
    """
    bad: list[str] = []
    results = Path(root) / "benchmarks" / "results"
    page = results / "RESULTS.md"
    table_path = results / "summary.csv"
    if not page.is_file() or not table_path.is_file():
        return bad
    try:
        text = page.read_text(encoding="utf-8")
    except OSError:
        return bad
    columns = {
        "TTFT p50 (ms)": "ttft_p50_ms",
        "ITL p50 (ms)": "itl_p50_ms",
        "TPOT p50 (ms)": "tpot_p50_ms",
        "输出 tok/s": "out_tok_s",
        "总 tok/s": "total_tok_s",
        "CPU": "cpu_util",
        "KV": "kv_usage_peak",
    }
    lines = text.splitlines()
    header_index = None
    for index, line in enumerate(lines):
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells and cells[0] == "批" and set(cells) & set(columns):
            header_index = index
            header = cells
            break
    if header_index is None:
        return bad
    printed: list[tuple[int, list[str]]] = []
    for line in lines[header_index + 2:]:
        if not line.strip().startswith("|"):
            break
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != len(header):
            break
        try:
            batch = int(cells[0])
        except ValueError:
            break
        printed.append((batch, cells))
    if not printed:
        return bad
    try:
        with table_path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, csv.Error):
        return bad
    archived: dict[int, dict] = {}
    for row in rows:
        if row.get("scenario") != "S2" or row.get("prompt_len") != "128":
            continue
        if row.get("output_len") != "32" or row.get("threads") != "16":
            continue
        try:
            batch = int(row.get("batch", ""))
        except ValueError:
            continue
        archived[batch] = row
    if not archived:
        return bad

    def number(value):
        if not isinstance(value, str):
            return None
        cleaned = value.replace(",", "").strip()
        try:
            return float(cleaned)
        except ValueError:
            return None

    for batch, cells in printed:
        row = archived.get(batch)
        if row is None:
            continue
        for position, label in enumerate(header):
            field = columns.get(label)
            if field is None:
                continue
            stated = number(cells[position])
            traced = number(row.get(field))
            if stated is None or traced is None:
                continue
            if abs(stated - traced) > 0.006:
                bad.append(
                    f"RESULTS.md prints B={batch} {label}={cells[position]!r}, but "
                    f"summary.csv holds {field}={traced!r} for that configuration, so "
                    "the page states a measurement the archive does not carry"
                )
    return bad


def _results_page_headline_is_the_row_it_names_unbound(root) -> list[str]:
    """The results page's headline must print the row it names.

    ``benchmarks/results/RESULTS.md`` opens with the numbers the project quotes
    when it is asked how fast it is: the decode ceiling with the sweep
    configuration it came from, the single-stream latency, the longest prompt's
    TTFT, and the ratios derived from them.  ``make_report.py`` writes those
    sentences from ``summary.csv``, and nothing re-read them afterwards, so a
    page generated before a re-run -- or a sentence edited by hand -- keeps
    quoting a number for a configuration the archive has since measured
    differently, while every cell in ``summary.csv`` stays true.

    Read one relation per printed claim: a sentence that names a configuration
    prints that configuration's archived value, to the precision the sentence
    prints it; a sentence that states a percentage or a multiple prints the
    ratio of the two numbers it prints beside it.

    Measured: 3 configuration claims and 3 ratios, all 6 re-derive from the
    archive and from the numbers the sentences themselves print.

    Not judged: a page without the headline section, a sentence carrying no
    backticked number, a named configuration the archive does not hold, a ratio
    whose operands are not both printed in the same sentence, and a ratio of
    zero.
    """
    bad: list[str] = []
    results = Path(root) / "benchmarks" / "results"
    page = results / "RESULTS.md"
    table_path = results / "summary.csv"
    if not page.is_file() or not table_path.is_file():
        return bad
    try:
        text = page.read_text(encoding="utf-8")
    except OSError:
        return bad
    head = text.split("## 2.", 1)[0]
    bullets = [line.strip() for line in head.splitlines() if line.strip().startswith("- ")]
    if not bullets:
        return bad
    try:
        with table_path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, csv.Error):
        return bad
    archived: dict[tuple[str, int, int, int], dict] = {}
    for row in rows:
        try:
            key = (
                str(row.get("scenario", "")),
                int(row.get("batch", "")),
                int(row.get("prompt_len", "")),
                int(row.get("threads", "")),
            )
        except (TypeError, ValueError):
            continue
        archived[key] = row

    def number(text_cell):
        if not isinstance(text_cell, str):
            return None
        try:
            return float(text_cell.replace(",", "").strip())
        except ValueError:
            return None

    def decimals(text_cell):
        body = text_cell.replace(",", "").strip()
        return len(body.split(".", 1)[1]) if "." in body else 0

    named = {
        "decode 吞吐上限": (("S2", 8, 128, 16), "out_tok_s"),
        "单流 ITL p50": (("S3", 1, 128, 16), "itl_p50_ms"),
        "最长 prompt 的 TTFT": (("S3", 1, 2048, 16), "ttft_p50_ms"),
    }
    for bullet in bullets:
        for name, (config, field) in named.items():
            if name not in bullet:
                continue
            match = re.search(r"`\s*(-?[\d,]+(?:\.[\d]+)?)[^`]*`", bullet)
            if match is None:
                continue
            stated_text = match.group(1)
            stated = number(stated_text)
            row = archived.get(config)
            traced = number(row.get(field)) if row is not None else None
            if stated is None or traced is None:
                continue
            tolerance = 0.5 * 10 ** -decimals(stated_text) + 1e-6
            if abs(stated - traced) > tolerance:
                bad.append(
                    f"RESULTS.md headline says {name} {stated_text}, but summary.csv "
                    f"holds {field}={traced!r} for that configuration, so the page "
                    "quotes a measurement the archive does not carry"
                )
        percent = re.search(r"\*\*([\d.]+)%\*\*", bullet)
        pair = re.search(r"`\s*(-?[\d,]+(?:\.[\d]+)?)[^`]*`\s*/\s*`\s*(-?[\d,]+(?:\.[\d]+)?)", bullet)
        if percent is not None and pair is not None:
            left = number(pair.group(1))
            right = number(pair.group(2))
            stated_pct = number(percent.group(1))
            if left is not None and right and stated_pct is not None:
                computed = round(left / right * 100.0, 0)
                if abs(computed - stated_pct) > 0.5:
                    bad.append(
                        f"RESULTS.md headline says {left!r} of {right!r} is "
                        f"{stated_pct:g}%, but the two numbers it prints beside it "
                        f"give {computed:g}%, so the page states a ratio its own "
                        "operands do not"
                    )
        multiple = re.search(r"([\d]+(?:\.[\d]+)?)\s*×", bullet)
        arrowed = re.search(
            r"`\s*(-?[\d,]+(?:\.[\d]+)?)[^`]*`\s*(?:→|->)\s*"
            r"`\s*(-?[\d,]+(?:\.[\d]+)?)",
            bullet,
        )
        if multiple is not None and arrowed is not None:
            start = number(arrowed.group(1))
            end = number(arrowed.group(2))
            stated_multiple = number(multiple.group(1))
            if start is not None and end and stated_multiple is not None:
                computed = round(start / end, 1)
                if abs(computed - stated_multiple) > 0.05:
                    bad.append(
                        f"RESULTS.md headline says {start!r} falls to {end!r}, a "
                        f"{stated_multiple:g}x gain, but the two numbers it prints "
                        f"beside it give {computed:g}x, so the multiple the page "
                        "quotes is not the one its own operands show"
                    )
    return bad


def _probe_numbers_on_the_page_are_the_probe_it_ran_unbound(root) -> list[str]:
    """A page that quotes the hardware probe must quote the probe's own numbers.

    ``benchmarks/results/hw.json`` is what ``benchmarks/probe_hw.py`` measured on
    the box: copy and read bandwidth, the two GEMM rates, and the noise ratio
    between the strongest and weakest sample.  ``make_report.py`` copies those
    readings onto ``benchmarks/results/RESULTS.md`` -- into the probe table, into
    the note beneath it, and into the roofline sentence, which divides the read
    bandwidth by the bytes one decode step touches.  Nothing re-read the page, so
    a page written before a re-probe keeps quoting the old machine while
    ``hw.json`` states the new one, and every downstream percentage inherits a
    bandwidth the probe no longer reports.

    Read one relation per printed reading: each probe row on the page equals the
    field it names in ``hw.json``, to the precision the page prints it; the
    bandwidth repeated in the roofline sentence is the same read bandwidth; the
    noise ratio is ``gemm_noise``; and the bf16-vs-fp32 percentage is the ratio of
    the two rates ``hw.json`` records.

    Measured: 7 readings (4 probe rows, 1 noise ratio, 1 repeated bandwidth, 1
    bf16 share), all 7 round-trip to the probe's own numbers.

    Not judged: a page without the probe section, a probe file that will not
    parse, a row the page does not print, a cell holding no number, a file that
    states no bf16 rate, and a zero fp32 rate.
    """
    bad: list[str] = []
    results = Path(root) / "benchmarks" / "results"
    page = results / "RESULTS.md"
    probe = results / "hw.json"
    if not page.is_file() or not probe.is_file():
        return bad
    try:
        text = page.read_text(encoding="utf-8")
        hw = json.loads(probe.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return bad
    if not isinstance(hw, dict):
        return bad
    rows = {
        "内存拷贝带宽": "memcpy_gbs",
        "内存读带宽": "read_gbs",
        "fp32 GEMM": "matmul_gflops_fp32",
        "bf16 GEMM": "matmul_gflops_bf16",
    }

    def number(value):
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return float(value)
        return None

    def printed(cell):
        if not isinstance(cell, str):
            return None
        match = re.search(r"-?[\d,]+(?:\.[\d]+)?", cell)
        if match is None:
            return None
        try:
            return float(match.group(0).replace(",", ""))
        except ValueError:
            return None

    def decimals(cell):
        match = re.search(r"-?[\d,]+(?:\.([\d]+))?", cell or "")
        return len(match.group(1)) if match is not None and match.group(1) else 0

    if "## 3." in text:
        section = text.split("## 3.", 1)[1].split("## 4.", 1)[0]
        for line in section.splitlines():
            stripped = line.strip()
            if not stripped.startswith("|"):
                continue
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if len(cells) < 2:
                continue
            field = rows.get(cells[0])
            if field is None:
                continue
            stated = printed(cells[1])
            traced = number(hw.get(field))
            if stated is None or traced is None:
                continue
            if abs(stated - traced) > 0.5 * 10 ** -decimals(cells[1]) + 1e-9:
                bad.append(
                    f"RESULTS.md prints {cells[0]}={cells[1]!r}, but hw.json records "
                    f"{field}={traced!r}, so the page quotes a probe this box did "
                    "not run"
                )
        noise = re.search(r"max/min 为 \**([\d.]+)×", section)
        if noise is not None:
            stated = printed(noise.group(1))
            traced = number(hw.get("gemm_noise"))
            if stated is not None and traced is not None:
                if abs(stated - traced) > 0.5 * 10 ** -decimals(noise.group(1)) + 1e-9:
                    bad.append(
                        f"RESULTS.md says the fp32 GEMM max/min is {noise.group(1)}x, "
                        f"but hw.json records gemm_noise={traced!r}, so the page "
                        "describes a spread the probe did not measure"
                    )
        repeated = re.search(r"([\d,]+(?:\.[\d]+)?)\s*GB/s 读带宽", section)
        if repeated is not None:
            stated = printed(repeated.group(1))
            traced = number(hw.get("read_gbs"))
            if stated is not None and traced is not None:
                if abs(stated - traced) > 0.5 * 10 ** -decimals(repeated.group(1)) + 1e-9:
                    bad.append(
                        f"RESULTS.md estimates the roofline from {repeated.group(1)} "
                        f"GB/s, but hw.json records read_gbs={traced!r}, so the "
                        "estimate divides by a bandwidth the probe does not report"
                    )
        share = re.search(r"bf16 GEMM 只有 fp32 的 ([\d.]+)%", section)
        if share is not None:
            stated = printed(share.group(1))
            fast = number(hw.get("matmul_gflops_fp32"))
            slow = number(hw.get("matmul_gflops_bf16"))
            if stated is not None and fast and slow is not None:
                computed = round(slow / fast * 100.0, 2)
                if abs(computed - stated) > 0.005:
                    bad.append(
                        f"RESULTS.md says bf16 GEMM is {share.group(1)}% of fp32, but "
                        f"the two rates hw.json records ({slow!r} of {fast!r}) give "
                        f"{computed:g}%, so the page states a ratio its own probe "
                        "does not"
                    )
    return bad


def _results_page_environment_is_the_probe_it_ran_unbound(root) -> list[str]:
    """The page's environment section must state the machine that ran the probe.

    ``benchmarks/results/env.json`` is what ``probe_hw.py`` recorded about the box
    it measured on: the CPU model, how many physical and logical cores it has, the
    library versions, the kernel, and the thread settings.  ``make_report.py``
    copies those facts into the environment section of
    ``benchmarks/results/RESULTS.md``, and every reader who tries to reproduce a
    number starts there.  Nothing re-read the section, so a page written on one
    machine -- or edited by hand -- keeps naming a CPU, a thread count or a torch
    build the probe never saw, and a reproduction attempt starts from the wrong
    machine while ``env.json`` states the right one.

    Read one relation per printed fact: the CPU model, the physical and logical
    core counts, the torch/transformers/Python versions, the kernel string and the
    torch intra-op and inter-op thread counts printed on the page equal the fields
    ``env.json`` records; ``OMP=未设置`` is true exactly when the file records no
    ``OMP_NUM_THREADS``, and a printed OMP count is the recorded one.

    Measured: 10 facts on one page, all 10 the ones ``env.json`` records.

    Not judged: a page without the environment section, an ``env.json`` that will
    not parse or is not an object, a line the page does not print, and a field the
    file states as null that is not a thread setting.
    """
    bad: list[str] = []
    results = Path(root) / "benchmarks" / "results"
    page = results / "RESULTS.md"
    probe = results / "env.json"
    if not page.is_file() or not probe.is_file():
        return bad
    try:
        text = page.read_text(encoding="utf-8")
        env = json.loads(probe.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return bad
    if not isinstance(env, dict):
        return bad
    if "## 2." not in text:
        return bad
    section = text.split("## 2.", 1)[1].split("## 3.", 1)[0]
    cpus = env.get("cpus") if isinstance(env.get("cpus"), dict) else {}
    threads = env.get("threads") if isinstance(env.get("threads"), dict) else {}

    def as_int(value):
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.strip().isdigit():
            return int(value.strip())
        return None

    def compare(label, stated, recorded, where):
        if stated is None or recorded is None:
            return
        if stated != recorded:
            bad.append(
                f"RESULTS.md states {label}={stated!r}, but env.json records "
                f"{where}={recorded!r}, so the page describes a machine the probe "
                "did not run on"
            )

    cpu = re.search(
        r"CPU[：:]\s*([^/\n]+?)\s*/\s*(\d+)\s*物理核（(\d+)\s*逻辑核）", section
    )
    if cpu is not None:
        compare("CPU", cpu.group(1).strip(), env.get("cpu_model"), "cpu_model")
        compare("physical cores", as_int(cpu.group(2)), as_int(cpus.get("physical")),
                "cpus.physical")
        compare("logical cores", as_int(cpu.group(3)), as_int(cpus.get("logical")),
                "cpus.logical")
    stack = re.search(
        r"torch\s+(\S+)\s*/\s*transformers\s+(\S+)\s*/\s*Python\s+(\S+)\s*/\s*"
        r"kernel\s+(\S+)",
        section,
    )
    if stack is not None:
        compare("torch", stack.group(1), env.get("torch"), "torch")
        compare("transformers", stack.group(2), env.get("transformers"), "transformers")
        compare("Python", stack.group(3), env.get("python"), "python")
        compare("kernel", stack.group(4), env.get("kernel"), "kernel")
    threads_line = re.search(
        r"torch intra-op=(\d+)，inter-op=(\d+),\s*OMP=(未设置|未设|\d+)", section
    )
    if threads_line is not None:
        compare("torch intra-op", as_int(threads_line.group(1)), as_int(threads.get("torch")),
                "threads.torch")
        compare("torch inter-op", as_int(threads_line.group(2)),
                as_int(threads.get("interop")), "threads.interop")
        stated_omp = threads_line.group(3)
        recorded_omp = threads.get("OMP_NUM_THREADS")
        if stated_omp in ("未设置", "未设"):
            if recorded_omp is not None and recorded_omp != "":
                bad.append(
                    f"RESULTS.md states OMP=未设置, but env.json records "
                    f"threads.OMP_NUM_THREADS={recorded_omp!r}, so the page hides a "
                    "thread setting the probe saw"
                )
        else:
            compare("OMP_NUM_THREADS", as_int(stated_omp), as_int(recorded_omp),
                    "threads.OMP_NUM_THREADS")
    return bad


def _registry_page_summary_is_the_census_it_reports_unbound(root) -> list[str]:
    """The registry page's summary counts must be the census the registry took.

    ``benchmarks/results/GATE_REGISTRY.md`` opens with a 汇总 block: how many
    ledger entries exist, how many G4 green points may be quoted, how many were
    measured but unstable, how many recorded ``true`` while structurally
    unmeasured, how many are not assessed, how many carry metrics, how many of
    those change the verdict, how many recorded a clean gate the structure
    rejects, and how many entries disagree between their recorded and structural
    readings.  ``gate_registry.json`` is the same census in machine form, and the
    arms that read the archive read the JSON.  The page's table has an arm; the
    summary block above it did not, so the numbers a reader quotes first could
    drift while every row below them stayed right.

    Read one relation per count: each number in the summary block equals what the
    registry's own entries and ``by_status`` census give for that description.

    Measured: 9 counts over 1708 entries, all 9 re-derive from the registry.

    Not judged: a page without the summary block, a registry that will not parse
    or holds no entry list, a row the page does not print, and a cell holding no
    number.
    """
    bad: list[str] = []
    page = Path(root) / "benchmarks" / "results" / "GATE_REGISTRY.md"
    registry_path = Path(root) / "benchmarks" / "results" / "gate_registry.json"
    if not page.is_file() or not registry_path.is_file():
        return bad
    try:
        text = page.read_text(encoding="utf-8")
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return bad
    if not isinstance(registry, dict):
        return bad
    entries = registry.get("entries")
    if not isinstance(entries, list):
        return bad
    entries = [entry for entry in entries if isinstance(entry, dict)]
    by_status = registry.get("by_status") if isinstance(registry.get("by_status"), dict) else {}
    if "## 汇总" not in text:
        return bad
    block = text.split("## 汇总", 1)[1].split("\n## ", 1)[0]

    def metric_entry(entry):
        return entry.get("metrics") == "measured"

    def disagrees(entry):
        return entry.get("recorded_g4") != entry.get("structural_g4")

    census = {
        "ledger 条目总数": len(entries),
        "可引用的 G4 绿点": by_status.get("measured_clean"),
        "已实测但不稳定": by_status.get("measured_unstable"),
        "记录 true 但结构上未测": by_status.get("recorded_true_unmeasured"),
        "未评估": by_status.get("not_assessed"),
        "有 metrics 的条目": sum(1 for entry in entries if metric_entry(entry)),
        "有 metrics 却改变判定的条目": sum(
            1 for entry in entries if metric_entry(entry) and disagrees(entry)
        ),
        "true → false": sum(
            1 for entry in entries
            if entry.get("recorded_g4") is True and entry.get("structural_g4") is False
        ),
        "recorded_g4 != structural_g4 的条目": sum(1 for entry in entries if disagrees(entry)),
    }
    for line in block.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) < 2:
            continue
        label = cells[0].replace("`", "").replace("*", "")
        for name, expected in census.items():
            if not label.startswith(name):
                continue
            if not isinstance(expected, int):
                continue
            stated = re.search(r"-?\d+", cells[1].replace(",", ""))
            if stated is None:
                continue
            if int(stated.group(0)) != expected:
                bad.append(
                    f"GATE_REGISTRY.md summary states {name}={stated.group(0)}, but the "
                    f"registry's own entries give {expected}, so the page's census is "
                    "not the census beside it"
                )
            break
    return bad


def _results_page_stage_breakdown_is_the_steps_it_summed_unbound(root) -> list[str]:
    """The page's per-stage breakdown must be the step records it says it summed.

    ``RESULTS.md`` section 10 prints, for every pipeline stage, its share of the
    run and its total milliseconds, split into prefill and decode, over all the
    step records under ``raw/``; the footer names the number of steps it summed.
    The stage numbers come from ``schedule_ms`` / ``forward_ms`` /
    ``postprocess_ms`` on each step and its ``is_prefill`` flag.  Those step
    records were read by no arm: the raw-file arms read each run's ``summary``
    and ``request`` lines, so the whole of section 10 could drift while every
    per-run number stayed right, and a reader comparing stages would be reading
    a decomposition nobody recomputed.

    Read one relation per printed figure: a stage's millisecond total is the sum
    of that field over the step records of its kind, its percentage is that sum
    over the column's own total, the footer's total is the sum of the three
    stages, and the step counts in the footer label are the steps counted.

    Measured: 18 figures (8 stage/total millisecond cells, 8 shares, 2 step
    counts) over 34 raw traces and 1186 steps, all 18 re-derive.

    Not judged: a page without section 10, a table without the stage rows, a
    cell that holds no number, and an archive that holds no step record.
    """
    bad: list[str] = []
    page = Path(root) / "benchmarks" / "results" / "RESULTS.md"
    raw_dir = Path(root) / "benchmarks" / "results" / "raw"
    if not page.is_file() or not raw_dir.is_dir():
        return bad
    try:
        text = page.read_text(encoding="utf-8")
    except OSError:
        return bad
    if "## 10." not in text or "分层耗时" not in text:
        return bad
    block = text.split("## 10.", 1)[1]
    block = block.split("\n## ", 1)[0]

    stages = {"调度": "schedule_ms", "前向": "forward_ms", "后处理": "postprocess_ms"}
    sums = {kind: {field: 0.0 for field in stages.values()} for kind in ("prefill", "decode")}
    counts = {"prefill": 0, "decode": 0}
    try:
        for path in sorted(raw_dir.glob("*.jsonl")):
            with path.open(encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        record = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(record, dict) or record.get("type") != "steps":
                        continue
                    steps = record.get("steps")
                    if not isinstance(steps, list):
                        continue
                    for step in steps:
                        if not isinstance(step, dict):
                            continue
                        kind = "prefill" if step.get("is_prefill") else "decode"
                        counts[kind] += 1
                        for field in stages.values():
                            value = step.get(field)
                            if isinstance(value, (int, float)) and not isinstance(value, bool):
                                sums[kind][field] += float(value)
    except OSError:
        return bad
    if not any(counts.values()):
        return bad
    totals = {kind: sum(sums[kind].values()) for kind in sums}

    def number(cell):
        match = re.search(r"-?\d+(?:\.\d+)?", cell.replace(",", ""))
        return float(match.group()) if match else None

    def note(column, label, printed, expected, unit, rounding="tol"):
        if printed is None:
            bad.append("%s %s states no number, but the steps it summed give %s%s"
                       % (column, label, _num(expected), unit))
            return
        if rounding == "int":
            ok = printed == float(round(expected))
        elif rounding == "steps":
            ok = printed == expected
        else:
            ok = abs(printed - expected) <= 0.05
        if not ok:
            bad.append(
                "%s %s states %s%s, but the steps it summed give %s%s"
                % (column, label, _num(printed), unit, _num(expected), unit)
            )

    def _num(value):
        return ("%.1f" % value).rstrip("0").rstrip(".") if value != int(value) else str(int(value))

    seen_stage = False
    for line in block.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) < 5:
            continue
        head = cells[0]
        if head.startswith("---") or head.startswith("阶段") or not head:
            continue
        is_total = "合计" in head
        field = None
        label = head
        for token, name in stages.items():
            if token in head:
                field = name
                break
        if field is None and not is_total:
            continue
        for column, index in (("prefill", 1), ("decode", 2)):
            expected_sum = totals[column] if is_total else sums[column][field]
            expected_pct = 100.0 * expected_sum / totals[column] if totals[column] else 0.0
            note(column, label, number(cells[index]), expected_pct, "%")
        for column, index in (("prefill", 3), ("decode", 4)):
            expected_sum = totals[column] if is_total else sums[column][field]
            note(column, label, number(cells[index]), expected_sum, " ms", "int")
        seen_stage = seen_stage or field is not None
        if is_total:
            found = re.findall(r"(\d+)\s*/\s*(\d+)", head)
            if found:
                printed_prefill, printed_decode = (int(part) for part in found[0])
                note("prefill", "步数", float(printed_prefill), float(counts["prefill"]), " steps", "steps")
                note("decode", "步数", float(printed_decode), float(counts["decode"]), " steps", "steps")
    if not seen_stage:
        return bad
    return bad


def _threads_figure_plots_the_rows_it_plots_unbound(root) -> list[str]:
    """The threads figure must plot the throughput ``summary.csv`` records.

    ``figs/s1_threads.svg`` is the picture a reader takes away from the S1 scan:
    two lines (B=1 and B=8) over torch thread counts, each point a decode
    throughput in tokens per second.  The numbers behind it are the S1 rows of
    ``benchmarks/results/summary.csv``.  Every other reporting surface has an arm;
    the figures were read by none, so a regenerated summary could move while the
    picture kept drawing the old points, and the picture is what a reviewer
    compares across versions.

    Read one relation per plotted point: invert the figure's own axes (its tick
    labels fix a linear map for x and for y), turn each vertex back into
    (threads, tok/s), and hold it to the ``summary.csv`` row with that batch and
    thread count.

    Measured: 6 points (3 thread counts x 2 batches) re-derive from the CSV.

    Not judged: no figure, a figure without two labelled axes or without a
    legend, a vertex whose thread count rounds to no CSV row, and a CSV without
    S1 rows.
    """
    import csv as _csv

    bad: list[str] = []
    svg_path = Path(root) / "benchmarks" / "results" / "figs" / "s1_threads.svg"
    csv_path = Path(root) / "benchmarks" / "results" / "summary.csv"
    if not svg_path.is_file() or not csv_path.is_file():
        return bad
    try:
        svg = svg_path.read_text(encoding="utf-8")
    except OSError:
        return bad
    rows: dict = {}
    try:
        with csv_path.open(encoding="utf-8", newline="") as handle:
            for row in _csv.DictReader(handle):
                if row.get("scenario") != "S1":
                    continue
                try:
                    key = (int(row["batch"]), int(row["threads"]))
                    rows[key] = float(row["out_tok_s"])
                except (KeyError, TypeError, ValueError):
                    continue
    except OSError:
        return bad
    if not rows:
        return bad

    def _floats(pattern):
        found = []
        for match in re.finditer(pattern, svg):
            try:
                found.append(float(match.group(1)))
            except (TypeError, ValueError):
                continue
        return found

    y_ticks = []
    for match in re.finditer(
        r'<line x1="([\d.]+)" y1="([\d.]+)" x2="([\d.]+)" y2="\2" stroke="#e5e7eb"', svg
    ):
        y = float(match.group(2))
        label = re.search(
            r'<text x="[\d.]+" y="%s"[^>]*>(-?[\d.]+)</text>' % re.escape("%.1f" % (y + 4.0)), svg
        )
        if label:
            y_ticks.append((y, float(label.group(1))))
    x_ticks = []
    for match in re.finditer(r'<text x="([\d.]+)" y="314"[^>]*>(\d+)</text>', svg):
        x_ticks.append((float(match.group(1)), float(match.group(2))))
    legend = {}
    for match in re.finditer(
        r'<line x1="508"[^>]*stroke="(#[0-9a-fA-F]+)"[^>]*/>\s*'
        r'<text x="534"[^>]*>([^<]+)</text>',
        svg,
    ):
        legend[match.group(1).lower()] = match.group(2).strip()
    lines = []
    for match in re.finditer(r'<polyline points="([^"]+)"[^>]*stroke="(#[0-9a-fA-F]+)"', svg):
        lines.append((match.group(2).lower(), match.group(1)))
    if len(y_ticks) < 2 or len(x_ticks) < 2 or not lines:
        return bad
    y_ticks.sort()
    x_ticks.sort()
    (y0, v0), (y1, v1) = y_ticks[0], y_ticks[-1]
    (x0, t0), (x1, t1) = x_ticks[0], x_ticks[-1]
    if y0 == y1 or x0 == x1:
        return bad

    def value_at(y):
        return v0 + (y - y0) * (v1 - v0) / (y1 - y0)

    def threads_at(x):
        return t0 + (x - x0) * (t1 - t0) / (x1 - x0)

    for colour, points in lines:
        label = legend.get(colour)
        if not label:
            continue
        batch_text = re.search(r"\d+", label)
        if not batch_text:
            continue
        batch = int(batch_text.group())
        for pair in points.split():
            if "," not in pair:
                continue
            try:
                x_text, y_text = pair.split(",", 1)
                x, y = float(x_text), float(y_text)
            except ValueError:
                continue
            threads = int(round(threads_at(x)))
            expected = rows.get((batch, threads))
            if expected is None:
                continue
            plotted = value_at(y)
            if abs(plotted - expected) > 0.06:
                bad.append(
                    "the threads figure plots %s at %d threads as %.2f tok/s, "
                    "but summary.csv records %.3f" % (label, threads, plotted, expected)
                )
    return bad


def _results_recommendations_cite_the_measurement_unbound(root) -> list[str]:
    bad: list[str] = []
    page = root / "benchmarks/results/RESULTS.md"
    if not page.is_file():
        return []
    text = page.read_text(encoding="utf-8")
    said: dict[str, str] = {}
    for line in text.splitlines():
        hit = re.match(r"\|\s*(R\d+)\s*\|([^|]*)\|", line)
        if hit:
            said[hit.group(1)] = hit.group(2)
    if not said:
        return ["a results page states no recommendation its measurements could back"]
    absent = [rid for rid in ("R1", "R2", "R3", "R4", "R5") if rid not in said]
    if absent:
        return ["a results page no longer carries recommendation " + rid for rid in absent]

    table = root / "benchmarks/results/summary.csv"
    if not table.is_file():
        return []
    measured: dict[tuple[str, int, int, int], dict[str, str]] = {}
    with table.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            try:
                key = (
                    str(row["scenario"]),
                    int(row["threads"]),
                    int(row["batch"]),
                    int(row["prompt_len"]),
                )
            except (KeyError, TypeError, ValueError):
                continue
            measured[key] = row
    if not measured:
        return ["a recommendations section cites a measurement table with no rows"]

    def point(scenario, threads, batch, prompt_len, field):
        row = measured.get((scenario, threads, batch, prompt_len))
        if row is None:
            bad.append(
                "a recommendation cites %s / T=%d / B=%d / L=%d, which the measurement table does not hold"
                % (scenario, threads, batch, prompt_len)
            )
            return None
        try:
            return float(row[field])
        except (KeyError, TypeError, ValueError):
            bad.append(
                "the measurement row for %s / T=%d / B=%d / L=%d states no %s"
                % (scenario, threads, batch, prompt_len, field)
            )
            return None

    def graph(rid, pattern, label, places):
        cell = said.get(rid, "")
        hit = re.search(pattern, cell)
        if not hit:
            bad.append("recommendation " + rid + " no longer states " + label)
            return None
        try:
            return float(hit.group(1).replace(",", ""))
        except (TypeError, ValueError):
            bad.append("recommendation " + rid + " states " + label + " as something other than a number")
            return None

    def agrees(rid, printed, label, expected, places):
        if printed is None or expected is None:
            return
        want = round(expected, places)
        if abs(printed - want) > 5e-10:
            bad.append(
                "recommendation %s states %s = %s but the measurement it cites is %s"
                % (rid, label, ("%%.%df" % places) % printed, ("%%.%df" % places) % want)
            )

    params = re.search(r"(\d+)M 参数估算", text)
    probe = root / "benchmarks/results/hw.json"
    peak = None
    if probe.is_file():
        try:
            peak = float(json.loads(probe.read_text(encoding="utf-8"))["matmul_gflops_fp32"])
        except (KeyError, TypeError, ValueError):
            peak = None
    busiest = point("S2", 16, 8, 128, "out_tok_s")
    if params is None:
        bad.append("a results page no longer estimates the parameter count its MFU rests on")
    elif peak is None:
        bad.append("a results page states an MFU whose peak GEMM the probe does not measure")
    elif busiest is not None:
        agrees(
            "R1",
            graph("R1", r"MFU 只有\s*\**\s*([\d.]+)\s*%", "an MFU ceiling", 0),
            "the busiest MFU",
            2.0 * int(params.group(1)) * 1e6 * busiest / (peak * 1e9) * 100.0,
            1,
        )
    shortest_itl = None
    for (scenario, _threads, _batch, _prompt), row in measured.items():
        if scenario != "S3":
            continue
        try:
            value = float(row["itl_p50_ms"])
        except (KeyError, TypeError, ValueError):
            bad.append("the measurement row for S3 states no itl_p50_ms")
            return bad
        if shortest_itl is None or value < shortest_itl:
            shortest_itl = value
    agrees(
        "R1",
        graph("R1", r"ITL p50 为\s*\**\s*([\d.]+)\s*ms", "a single-stream ITL", 0),
        "the fastest single-stream ITL",
        shortest_itl,
        0,
    )

    slow = [
        point("S1", threads, 1, 128, "out_tok_s") for threads in (8, 16)
    ]
    fastest_of_small = None
    for value in slow:
        if value is None:
            continue
        if fastest_of_small is None or value > fastest_of_small:
            fastest_of_small = value
    worst = point("S1", 32, 1, 128, "out_tok_s")
    if fastest_of_small is not None and worst is not None:
        agrees(
            "R2",
            graph("R2", r"慢\s*\**\s*([\d.]+)\s*%", "a slowdown", 0),
            "the slowdown of the oversubscribed run",
            (fastest_of_small - worst) / fastest_of_small * 100.0,
            0,
        )
    busiest_cpu = None
    for (scenario, _threads, _batch, _prompt), row in measured.items():
        if scenario != "S1":
            continue
        try:
            value = float(row["cpu_util"])
        except (KeyError, TypeError, ValueError):
            bad.append("the measurement row for S1 states no cpu_util")
            return bad
        if busiest_cpu is None or value > busiest_cpu:
            busiest_cpu = value
    agrees(
        "R2",
        graph("R2", r"CPU 利用率最高\s*([\d.]+)", "a CPU utilisation", 2),
        "the busiest CPU utilisation",
        busiest_cpu,
        2,
    )

    agrees(
        "R3",
        graph("R3", r"kv_usage=([\d.]+)", "a KV occupancy", 1),
        "the KV occupancy at concurrency 8",
        point("S8", 16, 8, 512, "kv_usage_peak"),
        1,
    )
    stalled = point("S8", 16, 32, 512, "ttft_p50_ms")
    agrees(
        "R3",
        graph("R3", r"TTFT 涨到\s*([\d.]+)\s*s", "a stalled TTFT", 1),
        "the stalled TTFT in seconds",
        None if stalled is None else stalled / 1000.0,
        1,
    )

    cold = point("S6off", 16, 4, 512, "ttft_p50_ms")
    warm = point("S6on", 16, 4, 512, "ttft_p50_ms")
    agrees(
        "R4",
        graph("R4", r"TTFT\s+([\d,]+)\s*→", "a cold TTFT", 0),
        "the cold TTFT",
        cold,
        0,
    )
    agrees(
        "R4",
        graph("R4", r"TTFT\s+[\d,]+\s*→\s*([\d,]+)\s*ms", "a warm TTFT", 0),
        "the warm TTFT",
        warm,
        0,
    )
    if cold is not None and warm:
        agrees(
            "R4",
            graph("R4", r"ms\s*[（(]\s*([\d.]+)\s*[×x]", "a prefix-cache gain", 1),
            "the prefix-cache gain",
            cold / warm,
            1,
        )
    agrees(
        "R4",
        graph("R4", r"KV 占用\s*([\d.]+)\s*→", "a cold KV occupancy", 2),
        "the cold KV occupancy",
        point("S6off", 16, 4, 512, "kv_usage_peak"),
        2,
    )
    agrees(
        "R4",
        graph("R4", r"KV 占用\s*[\d.]+\s*→\s*([\d.]+)", "a warm KV occupancy", 2),
        "the warm KV occupancy",
        point("S6on", 16, 4, 512, "kv_usage_peak"),
        2,
    )

    shortest = point("S3", 16, 1, 128, "ttft_p50_ms")
    longest = point("S3", 16, 1, 2048, "ttft_p50_ms")
    agrees(
        "R5",
        graph("R5", r"L_in=128\s*→\s*([\d.]+)\s*s", "a short-prompt TTFT", 2),
        "the short-prompt TTFT in seconds",
        None if shortest is None else shortest / 1000.0,
        2,
    )
    agrees(
        "R5",
        graph("R5", r"L_in=2048\s*→\s*([\d.]+)\s*s", "a long-prompt TTFT", 2),
        "the long-prompt TTFT in seconds",
        None if longest is None else longest / 1000.0,
        2,
    )

    return bad


def _repeat_counts_are_the_runs_the_archive_holds_unbound(root) -> list[str]:
    bad: list[str] = []
    page = root / "benchmarks/results/RESULTS.md"
    if not page.is_file():
        return []
    text = page.read_text(encoding="utf-8")
    core = re.search(r"core 档 (\d+) 次", text)
    exception = re.search(r"S6/S7 是 (\d+) 次", text)
    if core is None:
        return ["a results page no longer states how often a core point is repeated"]
    if exception is None:
        return ["a results page no longer states how often the S6/S7 points are repeated"]
    probe = root / "benchmarks/results/env.json"
    if not probe.is_file():
        return []
    try:
        declared = json.loads(probe.read_text(encoding="utf-8"))["extra"]["reps"]
    except (KeyError, TypeError, ValueError):
        return ["the environment probe states no repeat count for the core tier"]
    if isinstance(declared, bool) or not isinstance(declared, int):
        return ["the environment probe states its repeat count as something other than a whole number"]
    if int(core.group(1)) != declared:
        bad.append(
            "a results page says a core point is repeated %s times but the probe it cites declares reps=%d"
            % (core.group(1), declared)
        )

    raw = root / "benchmarks/results/raw"
    if not raw.is_dir():
        return bad
    runs: dict[str, list[int]] = {}
    for path in sorted(raw.glob("*.jsonl")):
        hit = re.match(r"(.+)_r(\d+)\.jsonl$", path.name)
        if hit is None:
            continue
        runs.setdefault(hit.group(1), []).append(int(hit.group(2)))
    if not runs:
        return bad

    want = {"S1": declared, "S2": declared, "S3": declared,
            "S6on": int(exception.group(1)), "S6off": int(exception.group(1))}
    counted = 0
    for stem, indices in sorted(runs.items()):
        scenario = stem.split("_", 1)[0]
        if scenario not in want:
            continue
        counted += 1
        if len(indices) != want[scenario]:
            bad.append(
                "the archive holds %d runs of %s but the report says that point is repeated %d times"
                % (len(indices), stem, want[scenario])
            )
        elif sorted(indices) != list(range(want[scenario])):
            bad.append(
                "the runs of %s are numbered %s, which is not the run of repeats it claims"
                % (stem, ", ".join("r%d" % index for index in sorted(indices)))
            )
    if counted == 0:
        bad.append("the archive holds no run of a point whose repeat count the page states")
    return bad


def _published_standard_is_the_gate_it_enforces_unbound(root) -> list[str]:
    bad: list[str] = []
    page = root / "docs/RELEASE_STANDARD.md"
    code = root / "scripts/run_gate.py"
    if not page.is_file() or not code.is_file():
        return []
    text = page.read_text(encoding="utf-8")
    source = code.read_text(encoding="utf-8")
    accuracy_row = None
    performance_row = None
    for line in text.splitlines():
        if line.startswith("| G2 |"):
            accuracy_row = line
        elif line.startswith("| G3 |"):
            performance_row = line
    if performance_row is None:
        return ["a published standard no longer states its performance gate"]
    if accuracy_row is None:
        return ["a published standard no longer states its accuracy gate"]

    floor = re.search(r'--min-perf-index",\s*type=float,\s*default=([\d.]+)', source)
    if floor is None:
        return ["the gate no longer declares the performance index it enforces by default"]
    published_floor = re.search(r"perf_index\s*≥\s*([\d.]+)", performance_row)
    if published_floor is None:
        bad.append("a published standard no longer states the performance index the gate enforces")
    elif abs(float(published_floor.group(1)) - float(floor.group(1))) > 5e-10:
        bad.append(
            "a published standard promises perf_index >= %s but the gate enforces %s"
            % (published_floor.group(1), floor.group(1))
        )

    table = re.search(r"CASE_FLOORS\s*=\s*\{([^}]*)\}", source)
    if table is None:
        return bad + ["the gate no longer declares the per-case floors it enforces"]
    floors = {
        name: float(value)
        for name, value in re.findall(r'"(\w+)":\s*([\d.]+)', table.group(1))
    }
    for case, label in (("decode_b1", "B1/B8"), ("decode_b8", "B1/B8")):
        stated = re.search(r"B1/B8\s*≥\s*([\d.]+)×", performance_row) if case == "decode_b1" else None
        if case == "decode_b1":
            if stated is None:
                bad.append("a published standard no longer states the per-case throughput floor")
                continue
            for other in ("decode_b1", "decode_b8"):
                if other not in floors:
                    bad.append("the gate no longer declares a floor for " + other)
                elif abs(float(stated.group(1)) - floors[other]) > 5e-10:
                    bad.append(
                        "a published standard promises %s >= %sx but the gate enforces %s for %s"
                        % (label, stated.group(1), floors[other], other)
                    )
    prefill = re.search(r"prefill\s*≤\s*([\d.]+)×", performance_row)
    aside = re.search(r"（`1/([\d.]+)`）", performance_row)
    if "prefill_512" not in floors:
        bad.append("the gate no longer declares a floor for prefill_512")
    else:
        if prefill is None:
            bad.append("a published standard no longer states the prefill multiple the gate enforces")
        elif abs(float(prefill.group(1)) - round(1.0 / floors["prefill_512"], 4)) > 5e-10:
            bad.append(
                "a published standard promises prefill <= %sx but the gate's floor of %s allows %s"
                % (prefill.group(1), floors["prefill_512"], round(1.0 / floors["prefill_512"], 4))
            )
        if aside is None:
            bad.append("a published standard no longer states the prefill floor the multiple inverts")
        elif abs(float(aside.group(1)) - floors["prefill_512"]) > 5e-10:
            bad.append(
                "a published standard states a prefill floor of 1/%s but the gate enforces %s"
                % (aside.group(1), floors["prefill_512"])
            )

    golden = root / "benchmarks/golden/golden.json"
    cases = None
    if golden.is_file():
        try:
            cases = json.loads(golden.read_text(encoding="utf-8"))
        except ValueError:
            cases = None
    if not isinstance(cases, dict):
        cases = None
    stated_cases = re.search(r"golden\s*(\d+)/(\d+)", accuracy_row)
    if stated_cases is None:
        bad.append("a published standard no longer states how many golden cases must match")
    elif cases is not None:
        accuracy = cases.get("accuracy_cases")
        if isinstance(accuracy, bool) or not isinstance(accuracy, (int, list)):
            bad.append("the golden archive states its accuracy case count as something other than a count")
            accuracy = None
        elif isinstance(accuracy, list):
            accuracy = len(accuracy)
        if accuracy is None:
            pass
        elif int(stated_cases.group(1)) != accuracy or int(stated_cases.group(2)) != accuracy:
            bad.append(
                "a published standard promises golden %s/%s but the archive holds %d accuracy cases"
                % (stated_cases.group(1), stated_cases.group(2), accuracy)
            )

    counted = re.search(r"CASE_FLOORS\s*=", source)
    enumerated = re.search(r'\bCASES = \(([^)]*)\)', source)
    if counted is not None and enumerated is not None and cases is not None:
        named = [piece.strip().strip('"') for piece in enumerated.group(1).split(",") if piece.strip()]
        perf = cases.get("perf_cases")
        recorded = None
        if isinstance(perf, dict):
            recorded = sorted(perf)
            perf = len(perf)
        elif isinstance(perf, list):
            perf = len(perf)
        elif isinstance(perf, bool) or not isinstance(perf, int):
            bad.append("the golden archive states its performance case count as something other than a count")
            perf = None
        if perf is None:
            pass
        elif len(named) != perf:
            bad.append(
                "the gate measures %d performance cases but the golden archive records %d"
                % (len(named), perf)
            )
        elif sorted(named) != sorted(floors):
            bad.append(
                "the gate measures %s but only %s have a published floor"
                % (", ".join(sorted(named)), ", ".join(sorted(floors)))
            )
        elif recorded is not None and sorted(named) != recorded:
            bad.append(
                "the gate measures %s but the golden archive records %s"
                % (", ".join(sorted(named)), ", ".join(recorded))
            )
    return bad


def _version_bundle_names_itself_unbound(root) -> list[str]:
    """A version bundle's manifest must name the version it is filed under.

    ``benchmarks/results/versions/vNNN/`` is the snapshot a release is cut from:
    ``manifest.json`` inside it states ``version``, and every reader that opens a
    bundle -- the trend page, the dashboard, the compare tool -- finds it by the
    directory name.  Nothing compared the two, so a snapshot could be filed as
    ``v012`` and state ``v011`` inside, and each half would still read correctly:
    the directory would advertise a version whose manifest describes the previous
    one.  Measured: 11 bundles exist and all 11 manifests name their own
    directory.

    Not judged: a bundle without a ``manifest.json`` or with one that will not
    parse -- the snapshot arms report the bundle's shape, and a missing manifest
    is not a wrong name.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    if not versions.is_dir():
        return bad
    for path in sorted(versions.glob("v*")):
        if not path.is_dir():
            continue
        manifest = path / "manifest.json"
        if not manifest.is_file():
            continue
        try:
            doc = load(manifest)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        stated = doc.get("version")
        if not isinstance(stated, str):
            continue
        if stated.strip() != path.name:
            bad.append(
                f"versions/{path.name}/manifest.json states version {stated.strip()!r}, "
                f"which is not the bundle it sits in"
            )
    return bad


def _one_verdict_per_run_unbound(root) -> list[str]:
    """A round records one verdict, not two.

    A gate round writes ``gate.json``; a tooling round writes ``no_gate.json`` in
    the same place.  Every arm that reads a verdict reads one of the two and
    nothing compared the two files' existence, so a directory could hold both --
    a round that ran the gate and a round that says no gate was run, side by side,
    each internally well formed and each cited by a different reader.  Measured:
    1460 round directories exist and none of them holds both files.

    Not judged: the 42 directories that hold neither file -- they are record sets
    that predate the two files (comparison and attempt records), and absence is
    the schema before the vocabulary, not a contradiction.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.iterdir()):
        if not path.is_dir():
            continue
        gated = (path / "gate.json").is_file()
        skipped = (path / "no_gate.json").is_file()
        if gated and skipped:
            bad.append(
                f"gates/{path.name}: holds both gate.json and no_gate.json -- one "
                f"round cannot have run the gate and recorded that it ran none"
            )
    return bad


def _no_gate_verdict_excludes_acceptance_unbound(root) -> list[str]:
    """A round that skipped the gate cannot be a round the ledger accepted.

    ``no_gate.json`` is the artifact a tooling round writes in place of a gate
    verdict, and ``decision: rejected`` in ``benchmarks/ledger/<run>.json`` is the
    only place the round's outcome is recorded.  The arms that read the ledger
    decision never compared it with the verdict artifact beside it, so a run that
    wrote "no gate was run" could still be filed as an accepted performance win in
    every view built on rows -- the dashboard would count it, the trend line would
    draw it, and the artifact itself would say the measurement never happened.
    Measured: 1384 rounds carry a ``no_gate.json`` and a ledger row, and all 1384
    rows record a decision other than ``accepted``.

    Not judged: a ``no_gate.json`` with no ledger row (the ledger arms report the
    row side), a row without a ``decision``, and the 34 older artifact-round rows
    that state no ``kind`` -- this arm reads the decision, not the vocabulary.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    ledger = Path(root) / "benchmarks" / "ledger"
    for path in sorted(gates.glob("*/no_gate.json")):
        run = path.parent.name
        row_path = ledger / f"{run}.json"
        if not row_path.is_file():
            continue
        row = load(row_path)
        if not isinstance(row, dict):
            continue
        if row.get("decision") != "accepted":
            continue
        bad.append(
            f"gates/{run}/no_gate.json records that no gate was run, but the ledger "
            f"row for {run} records decision 'accepted': a skipped measurement is "
            f"filed as an accepted win"
        )
    return bad


def _gate_run_id_matches_cycle_unbound(root) -> list[str]:
    """A record that states both a cycle and a run id must state one round.

    Gate documents name their round twice: ``cycle`` and ``run_id``.  The arms
    that read the record read the cycle against the directory and read the
    ``pytest.json`` run id against its own directory -- nothing compared the two
    fields *inside* one document, so a record could state cycle ``210438`` and
    run id ``205053`` and every reader would follow whichever field it happened
    to read.  Measured: 623 record documents whose ``cycle`` names their directory also
    carry a ``run_id``, and in all 622 the two agree.

    Not judged: a document missing either field, documents whose ``cycle`` does
    not name their directory (the cycle-field arm reports those), and the
    ``comparison.json`` attempt records, which stamp ``run_id`` with the wall-clock
    time of the attempt (``20261219-050904`` in ``050019``) by design -- reading
    them would report a schema the archive never had.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    kinds = {"no_gate.json", "gate.json", "pytest.json", "proposals.json", "proposals_decision.json"}
    for path in sorted(gates.glob("*/*.json")):
        if path.name not in kinds:
            continue
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        cycle = doc.get("cycle")
        run_id = doc.get("run_id")
        if not isinstance(cycle, str) or not isinstance(run_id, str):
            continue
        directory = path.parent.name
        if cycle.strip() != directory or not run_id.strip():
            continue
        if run_id.strip() == cycle.strip():
            continue
        bad.append(
            f"gates/{directory}/{path.name} states cycle {cycle.strip()!r} but run_id "
            f"{run_id.strip()!r}: the two names of the round disagree inside one record"
        )
    return bad


def _published_stamp_ids_full_unbound(root) -> list[str]:
    """A publish stamp's commit and tree must be full object names.

    ``pytest.json`` carries a ``published`` block written by
    ``prelease_publish.py``: ``final_head``, ``final_tree`` and the
    ``contract`` that says how to read them.  The arms that read the stamp read
    the contract and the refs; none checked that the two ids it names are object
    names at all, so a stamp could carry ``f33758b`` or ``"HEAD"`` and still be
    quoted as the tree the run published.  Measured: 315 stamps carry a
    ``final_head`` and 315 a ``final_tree``, and every one of the 630 is a full
    forty-character lowercase hex object name.

    Not judged: a stamp that omits an id (one block carries no contract and no
    ids at all), and whether the ids name objects this clone happens to have --
    the run-tree-sha arm already anchors the commit to a ref.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    full = re.compile(r"[0-9a-f]{40}")
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        stamp = doc.get("published")
        if not isinstance(stamp, dict):
            continue
        for field in ("final_head", "final_tree"):
            if field not in stamp:
                continue
            value = stamp.get(field)
            if isinstance(value, str) and full.fullmatch(value):
                continue
            bad.append(
                f"gates/{path.parent.name}/pytest.json publishes {field}={value!r}: a publish stamp "
                f"must name a full forty-character object id, not an abbreviation this reader "
                f"cannot resolve"
            )
    return bad


def _proposals_ids_unique_unbound(root) -> list[str]:
    """A record's proposals must each carry their own id.

    ``proposals.json`` is the lane record: every entry states an ``id`` and the
    decision that follows approves one of them by that id.  The arms that read
    the proposal file read the approval and the landed files; none checked that
    the ids it approves can be told apart, so a lane could file two proposals
    under one id and the decision's approval would name both -- the record would
    say which id it took but not which proposal.
    Measured: 161 records list at least one string id and in all 161 the ids
    within a record are distinct.

    Not judged: an entry without a string id (older lanes wrote bare claim
    objects), an empty proposal list, and the ids of one record against another
    (proposal ids are only unique within their own round).
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/proposals.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        proposals = doc.get("proposals")
        if not isinstance(proposals, list):
            continue
        ids = [
            entry["id"].strip()
            for entry in proposals
            if isinstance(entry, dict) and isinstance(entry.get("id"), str) and entry["id"].strip()
        ]
        seen: set[str] = set()
        repeated: list[str] = []
        for name in ids:
            if name in seen and name not in repeated:
                repeated.append(name)
            seen.add(name)
        if not repeated:
            continue
        bad.append(
            f"gates/{path.parent.name}/proposals.json files {len(ids)} id(s) but repeats "
            f"{', '.join(repeated[:3])}: the approval cannot name one proposal"
        )
    return bad


def _gate_cycle_field_identity_unbound(root) -> list[str]:
    """A gate document must state the cycle whose directory holds it.

    Every record in ``gates/`` carries a ``cycle`` field, and the archive files it
    under ``gates/<cycle>/``; every reader that walks the gate directories takes
    the directory name as the cycle and the row's own ``cycle`` as the same run.
    Nothing compared the two, so a document copied into another cycle's folder --
    or a folder renamed -- leaves the record stating one cycle and living in
    another, and both the directory walk and the row lookup still resolve.
    Measured: 2548 documents in the gate directories state a ``cycle`` string and
    in all 2548 it equals the directory name.

    Not judged: a document with no ``cycle`` string, and the directory name
    itself (an empty or odd directory is a different arm's concern).
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/*.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        cycle = doc.get("cycle")
        if not isinstance(cycle, str) or not cycle.strip():
            continue
        directory = path.parent.name
        if cycle.strip() == directory:
            continue
        bad.append(
            f"gates/{directory}/{path.name} states cycle {cycle.strip()!r}: the document is filed "
            f"under {directory!r}, so the cycle it names is not the one that holds it"
        )
    return bad


def _pytest_run_id_identity_unbound(root) -> list[str]:
    """A pytest record must name the run whose directory holds it.

    ``pytest.json`` carries a ``run_id`` and is filed under ``gates/<run>/``; the
    archive resolves a record by its directory, and the ledger resolves it by the
    id inside.  The arms that read the record read its counts, its files and its
    published stamp -- none compared the id it states with the directory it sits
    in, so a record could be copied into another run's directory (or keep the id
    of the run it was cloned from) and both citations would still resolve.
    Measured: 208 records state a run id and in all 208 it equals the directory
    name; older sibling documents in the same directories do use other ids
    (``comparison.json`` files carry ``20261203-005207``-style stamps), which is
    why the arm reads only ``pytest.json``.

    Not judged: a record with no ``run_id`` string (the older shapes), and every
    other document in the gate directories.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        run_id = doc.get("run_id")
        if not isinstance(run_id, str) or not run_id.strip():
            continue
        directory = path.parent.name
        if run_id.strip() == directory:
            continue
        bad.append(
            f"gates/{directory}/pytest.json states run_id {run_id.strip()!r}: the record is filed "
            f"under {directory!r}, so the id it names is not the run it belongs to"
        )
    return bad


def _pytest_command_scope_agreement_unbound(root) -> list[str]:
    """A record's command must expand the scope file the record cites.

    ``pytest.json`` states what it ran twice: ``command`` is the shell line that
    produced the counts and ``scope_file`` is the list the record says it
    covered.  The arms that read the command only check that it expands *a* list
    -- ``$(cat ...)`` -- and the arms that read ``scope_file`` only compare it to
    ``files``; nothing tied the command's list to the cited one, so a record
    could cite one scope and report counts from another.  Measured: 40 records
    carry both a ``scope_file`` and a command that expands a list, and in all 40
    the two name the same path.

    Not judged: a record with no ``scope_file``, with no ``command``, or whose
    command does not expand a list at all (the older shapes), and any spelling
    difference a normalisation erases (``./x`` vs ``x``).
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    pattern = re.compile(r"cat\s+(\S+?)\)")
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        command = doc.get("command")
        scope = doc.get("scope_file")
        if not isinstance(command, str) or not isinstance(scope, str) or not scope.strip():
            continue
        match = pattern.search(command)
        if match is None:
            continue
        expanded = os.path.normpath(match.group(1)).replace(os.sep, "/")
        cited = os.path.normpath(scope.strip()).replace(os.sep, "/")
        if expanded == cited:
            continue
        bad.append(
            f"gates/{path.parent.name}/pytest.json ran over {match.group(1)!r} but cites "
            f"scope_file {scope.strip()!r}: the counts came from a list the record does not name"
        )
    return bad


def _pytest_suite_shrink_unbound(root) -> list[str]:
    """A record whose suite shrank cannot certify the run it claims.

    Every ``pytest.json`` states the suite it ran twice: ``baseline.passed`` is
    the count the previous slice measured and ``passed`` is the count this round
    published.  The arms that read these counts read each one against a floor or
    a prediction, never against the other, so a round could delete test modules
    and still report a green slice -- the record would say the suite has fewer
    tests than the baseline it was compared to and nothing would object.
    Measured: 38 records carry both counts, 36 grew and 2 held the same count;
    none of them shrank.

    Not judged: a count that is absent or not a number, and equality -- a slice
    may re-measure the same suite without adding a module.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        baseline = doc.get("baseline")
        if not isinstance(baseline, dict):
            continue
        was = baseline.get("passed")
        now = doc.get("passed")
        if isinstance(was, bool) or isinstance(now, bool):
            continue
        if not isinstance(was, int) or not isinstance(now, int):
            continue
        if now >= was:
            continue
        bad.append(
            f"gates/{path.parent.name}/pytest.json reports {now} passed but its baseline was "
            f"{was}: the suite shrank by {was - now}"
        )
    return bad


def _pytest_scope_file_agreement_unbound(root) -> list[str]:
    """A pytest scope list must cover exactly the scope file the record cites.

    A newer ``pytest.json`` names the scope it ran twice: once as ``scope_file``
    (the list the command expanded) and once as ``files`` (the paths it says it
    covered).  The arms that read the record read its counts and, since this
    session, that ``files`` resolves -- none compared the two statements, so a
    record could cite a scope file and list a different (or truncated) set and
    still count as evidence for the suite it claims.  Measured: 24 records carry
    both and in all 24 the two name the same set of files; five of them list the
    paths in a different order, which is a spelling, not a disagreement.

    Not judged: a record without a ``files`` list or without a ``scope_file``
    string, a scope file that is not readable on this machine (the paths point
    into /tmp, so absence is expected and is not a violation), and the order of
    either side.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        files = doc.get("files")
        scope = doc.get("scope_file")
        if not isinstance(files, list) or not files or not isinstance(scope, str) or not scope.strip():
            continue
        scope_path = Path(scope.strip())
        if not scope_path.is_absolute():
            scope_path = Path(root) / scope_path
        try:
            if not scope_path.is_file():
                continue
            lines = [line.strip() for line in scope_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        except OSError:
            continue
        listed = {os.path.normpath(str(entry)).replace(os.sep, "/") for entry in files if isinstance(entry, str)}
        recorded = {os.path.normpath(line).replace(os.sep, "/") for line in lines}
        if listed == recorded:
            continue
        only_list = sorted(listed - recorded)
        only_file = sorted(recorded - listed)
        bad.append(
            f"gates/{path.parent.name}/pytest.json lists {len(listed)} files but the scope file "
            f"{scope.strip()!r} names {len(recorded)}; only in files={only_list[:3]}, only in the "
            f"scope file={only_file[:3]}"
        )
    return bad


def _regenerated_artifacts_unbound(root) -> list[str]:
    """A record that says publish regenerates files must name files the tree has.

    ``regenerated_artifacts_by_publish`` is the record's own statement of what
    its publish step rewrites: the registry, the trend page and the dashboard
    bundle.  Nothing read the list, so a record could name a file that was later
    renamed or deleted -- or name the same file twice -- and the claim that the
    run left those artifacts fresh would stand on a path nobody can open.
    Measured: 250 records cite a non-empty list, 2346 entries in all, and every
    entry is a string, resolves to a path in the tree, and appears once.

    Not judged: the 1159 records that carry no list (the field is not universal),
    and an entry that is absolute or escapes the tree -- reported as outside the
    tree rather than skipped, since the record is still naming a file.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    base = Path(root)
    records = sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json")))
    for path in records:
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        named = doc.get("regenerated_artifacts_by_publish")
        if not isinstance(named, list) or not named:
            continue
        label = f"gates/{path.parent.name}/{path.name}"
        seen: set[str] = set()
        for entry in named:
            if not isinstance(entry, str) or not entry.strip():
                bad.append(f"{label} names a regenerated artifact that is not a path: {_text(entry)}")
                continue
            raw = entry.strip()
            norm = os.path.normpath(raw).replace(os.sep, "/")
            if os.path.isabs(raw) or norm.startswith("../"):
                bad.append(f"{label} names a regenerated artifact outside the tree: {raw!r}")
                continue
            if norm in seen:
                bad.append(f"{label} names {norm!r} twice, so one rewrite is counted as two artifacts")
                continue
            seen.add(norm)
            if not (base / norm).is_file():
                bad.append(f"{label} names the regenerated artifact {norm!r}, which is not a file in the tree")
    return bad


def _pytest_scope_files_unbound(root) -> list[str]:
    """A cited test scope must name files the tree still has, once each.

    ``pytest.json`` is the artifact E0-E3 count, and the newer records list the
    scope they ran under ``files``.  The arms that read it read the command, the
    predicted/baseline pair and the published stamp -- nothing resolved the list,
    so a record could cite a file that was later deleted or renamed, or cite one
    twice, and the count would still be read as evidence for a suite nobody can
    reproduce.  Measured: 22 artifacts carry a non-empty ``files`` list, 2761
    entries in all, and every entry resolves to a file in the tree and appears
    once.

    Not judged: the 1382 ``pytest.json`` files that carry no ``files`` list (the
    field is new, and an absence is not a citation), and an entry that is not a
    string -- reported as not-a-path rather than skipped, since the record is
    still claiming a scope.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    base = Path(root)
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        files = doc.get("files")
        if not isinstance(files, list) or not files:
            continue
        label = f"gates/{path.parent.name}/pytest.json"
        seen: set[str] = set()
        for entry in files:
            if not isinstance(entry, str) or not entry.strip():
                bad.append(f"{label} cites a scope entry that is not a path: {_text(entry)}")
                continue
            norm = os.path.normpath(entry.strip()).replace(os.sep, "/")
            if norm.startswith("../") or os.path.isabs(entry.strip()):
                bad.append(f"{label} cites a scope path outside the tree: {entry!r}")
                continue
            if norm in seen:
                bad.append(f"{label} cites {norm!r} twice, so one file is counted as two runs")
                continue
            seen.add(norm)
            if not (base / norm).is_file():
                bad.append(f"{label} cites {norm!r}, which is not a file in the tree")
    return bad


def _gate_round_design_unbound(root) -> list[str]:
    """A four-round gate must balance both orders against both start orders.

    Each round record names the case order (``ABBA`` or ``BAAB``) and which arm
    went first (``baseline-first`` or ``candidate-first``), which is the design
    that cancels a systematic bias between the arms.  The arms that read round
    records read their case ratios, their number and their index; nothing read
    the design itself, so a gate whose four rounds all ran the same schedule
    would still pass every other check while its median is one-sided.

    Measured: 74 archived gates record four rounds with both fields, and all 74
    cover the 2x2 exactly once -- 74 rounds for each of the four combinations,
    so every gate balances the schedule rather than repeating one corner.

    Not judged: a gate without exactly four round records, a round whose fields
    are absent or are not strings, and a gate with no rounds at all.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    orders = ("ABBA", "BAAB")
    starts = ("baseline-first", "candidate-first")
    wanted = {(order, start) for order in orders for start in starts}
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        rounds = doc.get("rounds")
        if not isinstance(rounds, list) or len(rounds) != 4:
            continue
        if not all(isinstance(round_, dict) for round_ in rounds):
            continue
        pairs = []
        complete = True
        for round_ in rounds:
            order = round_.get("order")
            start = round_.get("start_order")
            if not isinstance(order, str) or not isinstance(start, str):
                complete = False
                break
            pairs.append((order, start))
        if not complete:
            continue
        seen = set(pairs)
        if seen == wanted:
            continue
        bad.append(
            f"gates/{path.parent.name}/comparison.json records four rounds whose "
            f"order/start pairs are {sorted(seen)}, not the 2x2 design once each"
        )
    return bad


def _row_after_gate_completion_unbound(root) -> list[str]:
    """A ledger row must be written after the gate it records has finished.

    ``comparison.json`` dates itself at the start of the gate and states how long
    the gate took, so its end is ``created_at + duration_s``; the ledger row is
    dated separately when the cycle is recorded.  No arm read the two together,
    so a row could be dated before the gate it summarises had finished -- a
    record written from a result that did not exist yet, and the archive would
    present it as an ordinary entry.

    Measured: 74 archived rows are dated after their gate's end, with the
    closest at 054005 finishing 248.31 s after its start and the row landing
    9.69 s later -- no pair leans on the rounding.

    Not judged: a gate with no row, a gate without both timestamps or without a
    numeric ``duration_s``, a timestamp that does not parse or carries no
    offset, and a pair whose zones disagree -- silence is not a violation.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad

    def instant(text):
        if not isinstance(text, str) or not text.strip():
            return None
        value = text.strip()
        if len(value) > 5 and value[-5] in "+-" and value[-4:].isdigit():
            value = f"{value[:-2]}:{value[-2:]}"
        try:
            return datetime.fromisoformat(value)
        except (TypeError, ValueError):
            return None

    for path in sorted(gates.glob("*/comparison.json")):
        run = path.parent.name
        row_path = Path(root) / "benchmarks" / "ledger" / f"{run}.json"
        if not row_path.is_file():
            continue
        doc = load(path)
        row = load(row_path)
        if not isinstance(doc, dict) or not isinstance(row, dict):
            continue
        started = instant(doc.get("created_at"))
        recorded = instant(row.get("created_at"))
        duration = doc.get("duration_s")
        if started is None or recorded is None:
            continue
        if isinstance(duration, bool) or not isinstance(duration, (int, float)):
            continue
        finished = started + timedelta(seconds=float(duration))
        if (finished.tzinfo is None) != (recorded.tzinfo is None):
            continue
        if recorded >= finished:
            continue
        bad.append(
            f"gates/{run}: the gate started at {doc.get('created_at')} and took "
            f"{float(duration)}s, but its ledger row is dated "
            f"{row.get('created_at')} -- before the gate finished"
        )
    return bad


def _gate_accuracy_duration_unbound(root) -> list[str]:
    """A gate's accuracy pass must fit inside the duration it reports.

    ``comparison.json`` records one ``duration_s`` for the whole gate and the
    accuracy block records its own.  No arm read either number, so a file could
    report a gate that took ten seconds beside an accuracy pass that took four
    minutes -- the headline duration then describes a run that never happened,
    and the 12/12 sits outside the time it claims.

    Measured: 72 archived gates record both numbers and all 72 fit -- the
    accuracy pass is at most 6.2% of the total (the tightest is 061001 at
    10.47 s of 193.07 s), so the relation holds with a wide margin rather than
    by a hair.

    Not judged: a gate whose accuracy block is missing or is not an object, and
    either side where the number is absent or is not a real number -- silence
    is not a violation.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        accuracy = doc.get("accuracy")
        if not isinstance(accuracy, dict):
            continue
        total = doc.get("duration_s")
        certified = accuracy.get("duration_s")
        if isinstance(total, bool) or isinstance(certified, bool):
            continue
        if not isinstance(total, (int, float)) or not isinstance(certified, (int, float)):
            continue
        if certified <= float(total):
            continue
        bad.append(
            f"gates/{path.parent.name}/comparison.json reports the gate taking "
            f"{float(total)}s, but its accuracy pass alone took {float(certified)}s"
        )
    return bad


def _gate_argv_model_unbound(root) -> list[str]:
    """The checkpoint a gate's command names must be the one it timed.

    ``provenance.argv`` is the recorded invocation and ``model`` is the
    checkpoint the timed path loaded.  The argv arm reads the flags that shape
    the run -- rounds, reps, accuracy, consistency, sentinel cases -- and the
    identity arms read ``model`` against the accuracy half, but nothing read
    ``--model`` itself, so a gate can record the command that loaded one
    checkpoint while timing and publishing another.

    Measured: 63 archived gates name ``--model`` on the command line and all 63
    agree with their ``model`` field.

    Not judged: a gate with no argv, a command that does not pass ``--model``
    (the flag has a default, so silence is not disagreement), and any side
    where the value is absent or not a string.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        provenance = doc.get("provenance")
        if not isinstance(provenance, dict):
            continue
        argv = provenance.get("argv")
        if isinstance(argv, str):
            argv = argv.split()
        if not isinstance(argv, list) or not argv:
            continue
        timed = doc.get("model")
        if not isinstance(timed, str):
            continue
        named = None
        for index, token in enumerate(argv):
            if not isinstance(token, str):
                continue
            if token == "--model" and index + 1 < len(argv):
                named = argv[index + 1]
            elif token.startswith("--model="):
                named = token.split("=", 1)[1]
        if not isinstance(named, str) or named == timed:
            continue
        bad.append(
            f"gates/{path.parent.name}/comparison.json records a command that "
            f"loads {named}, but it timed {timed}"
        )
    return bad


def _ledger_gate_model_echo_unbound(root) -> list[str]:
    """The ledger row must echo the engine its gate measured.

    A gate's ``comparison.json`` names the checkpoint twice, and the
    ``_gate_model_identity_unbound`` arm keeps those two halves honest.  The
    ledger row states the same pair again -- ``model.path`` and
    ``model.sha256`` -- as the cycle's own summary of what it measured, and no
    arm read the row's copy.  A row can therefore publish the digest of a
    different checkpoint than the gate beside it certifies while both files
    stay internally consistent, and the published record then names weights the
    run never loaded.

    Measured: 63 archived cycles state a model path and a sha256 in both the row
    and the gate's accuracy block, and all 63 pairs agree on both.

    Not judged: a row with no ``model`` block or no gate beside it, and either
    side where the value is absent or not a string -- silence is not
    disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        run = path.parent.name
        row_path = Path(root) / "benchmarks" / "ledger" / f"{run}.json"
        if not row_path.is_file():
            continue
        doc = load(path)
        row = load(row_path)
        if not isinstance(doc, dict) or not isinstance(row, dict):
            continue
        accuracy = doc.get("accuracy")
        model = row.get("model")
        if not isinstance(accuracy, dict) or not isinstance(model, dict):
            continue
        echoed_path = model.get("path")
        timed = doc.get("model")
        if (isinstance(echoed_path, str) and isinstance(timed, str)
                and echoed_path != timed):
            bad.append(
                f"gates/{run}/comparison.json times {timed}, but its ledger row "
                f"records {echoed_path}"
            )
        echoed_sha = model.get("sha256")
        certified = accuracy.get("model_sha256")
        if (isinstance(echoed_sha, str) and isinstance(certified, str)
                and echoed_sha != certified):
            bad.append(
                f"gates/{run}/comparison.json certifies weights {certified}, but "
                f"its ledger row records {echoed_sha}"
            )
    return bad


def _gate_golden_set_unbound(root) -> list[str]:
    """A gate must certify the golden set the tree actually holds.

    ``comparison.json``'s accuracy block records ``golden_sha256`` -- the digest
    of the expected outputs the run was scored against.  Every arm that reads the
    block reads its counts, its model and its commit; nothing compared the digest
    with ``benchmarks/golden/golden.json`` itself, so the golden file can be
    edited after a gate ran and the gate still certifies a set that no longer
    exists -- its 12/12 then describes answers nothing scored.

    Measured: 72 archived gates record a digest, the tree holds one golden file,
    and all 72 digests are that file's bytes (654aaf2a...).

    Not judged: a gate whose accuracy block records no ``golden_sha256`` or
    records something that is not a string -- silence, not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    golden = Path(root) / "benchmarks" / "golden" / "golden.json"
    if not golden.is_file():
        return bad
    digest = hashlib.sha256(golden.read_bytes()).hexdigest()
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        accuracy = doc.get("accuracy")
        if not isinstance(accuracy, dict):
            continue
        certified = accuracy.get("golden_sha256")
        if not isinstance(certified, str) or certified == digest:
            continue
        bad.append(
            f"gates/{path.parent.name}/comparison.json certifies golden set "
            f"{certified}, but benchmarks/golden/golden.json is {digest}"
        )
    return bad


def _gate_commit_identity_unbound(root) -> list[str]:
    """A gate's accuracy block must certify the commit its perf block timed.

    ``comparison.json`` names the candidate twice: ``candidate`` for the timed
    path and the accuracy block's ``git_commit`` / ``git_branch`` for the run
    that certified the output.  The weights arm reads the model sha256; nothing
    read the tree those weights were loaded from, so a file can time commit A and
    certify commit B with the same checkpoint and every other arm stays green --
    the ratios then describe a tree the certified output never came from.

    Measured: 72 archived gates record both sides, and all 72 agree on the commit
    sha and on the branch.

    Not judged: a gate missing either half, and any side where the value is
    absent or not a string -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        candidate = doc.get("candidate")
        accuracy = doc.get("accuracy")
        if not isinstance(candidate, dict) or not isinstance(accuracy, dict):
            continue
        name = f"gates/{path.parent.name}/comparison.json"
        timed = candidate.get("sha")
        certified = accuracy.get("git_commit")
        if isinstance(timed, str) and isinstance(certified, str) and timed != certified:
            bad.append(
                f"{name}: it times commit {timed}, but its accuracy block "
                f"certifies {certified}"
            )
        timed_branch = candidate.get("branch")
        certified_branch = accuracy.get("git_branch")
        if (isinstance(timed_branch, str) and isinstance(certified_branch, str)
                and timed_branch != certified_branch):
            bad.append(
                f"{name}: it times branch {timed_branch}, but its accuracy block "
                f"certifies {certified_branch}"
            )
    return bad


def _pytest_predicted_baseline_unbound(root) -> list[str]:
    """A round cannot predict a smaller suite than the baseline it quotes.

    ``pytest.json`` records two suite sizes: the ``baseline`` the round started
    from and the ``predicted`` count it expects once its own tests land.  The
    arms that open these fields read the post-publish counts and the timed-path
    claim; nothing compared the prediction with the baseline it grew from, so an
    artifact can quote a baseline of 1800 and a prediction of 1790 and every
    other check still passes -- a round that shrinks the suite it inherits.

    Measured: 30 archived artifacts record both counts, and all 30 predict at
    least the baseline (28 grow, 2 predict exactly the baseline because they
    added no test).

    Not judged: an artifact missing either block, a block that is not a mapping,
    and a count that is absent or not an integer -- a round older than the
    prediction field has nothing to compare.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/pytest.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        baseline = doc.get("baseline")
        predicted = doc.get("predicted")
        if not isinstance(baseline, dict) or not isinstance(predicted, dict):
            continue
        started = baseline.get("passed")
        expected = predicted.get("passed")
        if (isinstance(started, int) and not isinstance(started, bool)
                and isinstance(expected, int) and not isinstance(expected, bool)
                and expected < started):
            bad.append(
                f"gates/{path.parent.name}/pytest.json predicts {expected} passing "
                f"tests from a baseline of {started}"
            )
    return bad


def _gate_argv_script_unbound(root) -> list[str]:
    """The script a gate says it ran must still be on the tree.

    ``provenance.argv`` opens with the entry point that produced the gate, so a
    reviewer can re-run the round from the recorded command.  The other argv arm
    reads the flags against the config; nothing read the program itself, so a
    scope that names a script later renamed or dropped leaves an artifact whose
    command cannot start -- every flag still agrees with every field.

    Measured: 65 archived gates record a repo-relative ``.py`` entry point, and
    all 65 are still on the tree.

    Not judged: a gate with no argv or an empty one, an entry point that is an
    absolute path or has no ``.py`` suffix (``python`` itself, a shell builtin),
    and a value that is not a string.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    base = Path(root)
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        provenance = doc.get("provenance") if isinstance(doc, dict) else None
        if not isinstance(provenance, dict):
            continue
        argv = provenance.get("argv")
        if isinstance(argv, str):
            argv = argv.split()
        if not isinstance(argv, list) or not argv:
            continue
        entry = argv[0]
        if not isinstance(entry, str) or not entry.endswith(".py") or entry.startswith("/"):
            continue
        if ".." in Path(entry).parts:
            continue
        if not (base / entry).is_file():
            bad.append(
                f"gates/{path.parent.name}/comparison.json records a command that "
                f"starts {entry}, which is not on the tree"
            )
    return bad


def _gate_model_identity_unbound(root) -> list[str]:
    """A gate's two halves must have measured the same engine.

    ``comparison.json`` carries the model twice: once for the timed path and
    once inside the accuracy block that certifies the output.  Nothing compared
    them until this arm, so a file could time one checkpoint and certify another
    and still pass every shape check -- the sha256 of the weights it names is the
    whole identity of what was measured.

    Measured: 72 archived gates record both a model path and a model sha256 in
    each half, and all 72 pairs agree on both -- a single engine per run.

    Not judged: a gate missing either half (older schema), and any side where
    the value is absent or not a string -- silence is not disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        if not isinstance(doc, dict):
            continue
        accuracy = doc.get("accuracy")
        if not isinstance(accuracy, dict):
            continue
        name = f"gates/{path.parent.name}/comparison.json"
        measured = doc.get("model")
        certified = accuracy.get("model")
        if isinstance(measured, str) and isinstance(certified, str) and measured != certified:
            bad.append(
                f"{name}: it times {measured}, but its accuracy block certifies "
                f"{certified}"
            )
        measured_sha = doc.get("model_sha256")
        certified_sha = accuracy.get("model_sha256")
        if (isinstance(measured_sha, str) and isinstance(certified_sha, str)
                and measured_sha != certified_sha):
            bad.append(
                f"{name}: its timed weights hash to {measured_sha}, but its "
                f"accuracy block certifies {certified_sha}"
            )
    return bad


def _gate_argv_config_unbound(root) -> list[str]:
    """The command line a gate records must produce the config it records.

    ``provenance.argv`` is the one field in ``comparison.json`` that says how the
    measurement was *invoked*; ``config`` says what it *was*.  Nothing compared
    them until this arm.  Every other field of the config is judged against the
    engine's contract -- four rounds, eight threads, prefix cache off -- but a
    file whose command asked for two rounds and whose config records four passes
    both checks while the two statements disagree about the same run.

    Measured: 65 archived gates record an argv, and all 65 agree with their own
    config on all four points -- ``--rounds``, ``--accuracy`` against
    ``config.accuracy``, ``--no-consistency`` against an absent
    ``config.consistency``, and ``--sentinel-cases`` against
    ``config.sentinel_cases``.

    Not judged: a gate with no argv (older schema), an argv that is neither a
    string nor a list, a config that is not a mapping, and any point where only
    one side states a value -- a missing flag or a missing field is silence, not
    a contradiction.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for path in sorted(gates.glob("*/comparison.json")):
        doc = load(path)
        provenance = doc.get("provenance") if isinstance(doc, dict) else None
        if not isinstance(provenance, dict):
            continue
        argv = provenance.get("argv")
        if isinstance(argv, str):
            argv = argv.split()
        if not isinstance(argv, list) or not argv:
            continue
        config = doc.get("config")
        if not isinstance(config, dict):
            continue
        args = [str(item) for item in argv]
        name = f"gates/{path.parent.name}/comparison.json"

        def value(flag):
            if flag in args:
                position = args.index(flag)
                if position + 1 < len(args):
                    return args[position + 1]
            return None

        rounds = value("--rounds")
        configured_rounds = config.get("rounds")
        if (rounds is not None and isinstance(configured_rounds, int)
                and not isinstance(configured_rounds, bool)
                and rounds != str(configured_rounds)):
            bad.append(
                f"{name}: its command asks for --rounds {rounds}, but it records "
                f"config.rounds {configured_rounds}"
            )

        reps = value("--reps")
        configured_reps = config.get("reps")
        if (reps is not None and isinstance(configured_reps, int)
                and not isinstance(configured_reps, bool)
                and reps != str(configured_reps)):
            bad.append(
                f"{name}: its command asks for --reps {reps}, but it records "
                f"config.reps {configured_reps}"
            )

        asked_accuracy = "--accuracy" in args
        recorded_accuracy = config.get("accuracy")
        if isinstance(recorded_accuracy, bool) and asked_accuracy != recorded_accuracy:
            bad.append(
                f"{name}: its command "
                f"{'asks for' if asked_accuracy else 'does not ask for'} "
                f"--accuracy, but it records config.accuracy {recorded_accuracy}"
            )

        disabled_consistency = "--no-consistency" in args
        recorded_consistency = config.get("consistency")
        if disabled_consistency and isinstance(recorded_consistency, dict):
            bad.append(
                f"{name}: its command asks for --no-consistency, but it records "
                f"a consistency rule"
            )

        asked_sentinel = "--sentinel-cases" in args
        recorded_sentinel = config.get("sentinel_cases")
        if isinstance(recorded_sentinel, list) and asked_sentinel != bool(recorded_sentinel):
            bad.append(
                f"{name}: its command "
                f"{'asks for' if asked_sentinel else 'does not ask for'} "
                f"--sentinel-cases, but it records "
                f"{len(recorded_sentinel)} sentinel case(s)"
            )
    return bad


def _accuracy_gate_claim_unbound(root) -> list[str]:
    """A row that ticks the accuracy gate must carry a full accuracy block.

    The row's ``gates`` mapping is the round's own checklist: ``G2_accuracy``
    true says the accuracy gate was run and cleared.  The ``accuracy`` block
    beside it is the evidence for that tick -- and the arms that read the block
    only bind its numbers to each other.  A row can tick the gate while its block
    records a partial run, or none at all, and both fields read fine alone: the
    checklist says "cleared", the block says nothing about how much was cleared.

    Measured: 124 rows tick ``G2_accuracy``, and every one states a full block
    (``exact`` equal to ``total``, both positive integers).

    Not judged: a row that does not tick the gate, a tick that is not ``True``
    (``None`` and ``False`` both say "not cleared"), and a row with no ``gates``
    mapping at all.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    if not ledger.is_dir():
        return bad
    for row_path in sorted(ledger.glob("*.json")):
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        gates = row.get("gates")
        if not isinstance(gates, dict) or gates.get("G2_accuracy") is not True:
            continue
        run = row_path.stem
        accuracy = row.get("accuracy")
        if not isinstance(accuracy, dict):
            bad.append(f"{run}: ticks G2_accuracy but states no accuracy block")
            continue
        exact, total = accuracy.get("exact"), accuracy.get("total")
        for value in (exact, total):
            if isinstance(value, bool) or not isinstance(value, int):
                break
        else:
            if exact == total and exact > 0:
                continue
            bad.append(f"{run}: ticks G2_accuracy but states {exact}/{total} cases")
            continue
        bad.append(f"{run}: ticks G2_accuracy but its accuracy block is not two counts")
    return bad


def _artifact_suite_citation_scope_unbound(root) -> list[str]:
    """The suite an artifact cites must be the one in its own run directory.

    The artifact quotes counts it took from a ``pytest.json``, and the arm that
    binds the quote resolves whatever path the citation names.  Nothing asked
    *whose* record it is: a round citing another round's suite quotes another
    round's numbers as its own evidence, and both files read correctly -- the
    quote matches the record, it is simply the wrong record.

    Measured: 1104 artifacts cite a suite, and every one resolves into the
    artifact's own run directory (two cite the bare ``pytest.json``, which
    resolves beside them).

    Not judged: an artifact with no citation, a citation that names no file, and
    a suite in a subdirectory of the same run directory.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for artifact in sorted(gates.glob("*/no_gate.json")) + sorted(gates.glob("*/gate.json")):
        run = artifact.parent.name
        try:
            record = load(artifact)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        suite = record.get("test_suite")
        if not isinstance(suite, dict):
            continue
        cited = suite.get("artifact")
        if not isinstance(cited, str) or not cited.strip():
            continue
        target = Path(cited.strip())
        candidates = [target] if target.is_absolute() else [
            artifact.parent / target, Path(root) / target]
        resolved = next((c for c in candidates if c.is_file()), None)
        if resolved is None:
            continue
        try:
            resolved = resolved.resolve()
            here = artifact.parent.resolve()
        except OSError:
            continue
        if resolved.parent != here and here not in resolved.parents:
            bad.append(f"{run}: {artifact.name} cites a suite outside its own "
                       f"run directory: {cited.strip()}")
    return bad


def _row_agent_agreement_unbound(root) -> list[str]:
    """The ledger row names the same agent as the artifact it cites.

    Both the row and the gate artifact record which lane ran the round.  The
    artifact's ``agent`` is what the reader of the evidence sees; the row's is
    what the archive attributes the work to -- it is the field every later census
    groups by.  Nothing compared them: the row arms read decision, counts and
    identifiers, the artifact arms read receipts and verdicts.

    Measured: 444 rows and their artifact both name an agent, and every pair
    agrees.  A row that names one lane while its own artifact names another
    attributes the round to the wrong worker, and both files read fine alone.

    Not judged: a side that states nothing (an empty string or a missing field
    asserts no attribution), and a run with no artifact in its directory.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    ledger = Path(root) / "benchmarks" / "ledger"
    for row_path in sorted(ledger.glob("*.json")):
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        stated = row.get("agent")
        if not isinstance(stated, str) or not stated.strip():
            continue
        run = row_path.stem
        artifact_path = None
        for name in ("no_gate.json", "gate.json"):
            if (gates / run / name).is_file():
                artifact_path = gates / run / name
                break
        if artifact_path is None:
            continue
        try:
            artifact = load(artifact_path)
        except (OSError, ValueError):
            continue
        if not isinstance(artifact, dict):
            continue
        written = artifact.get("agent")
        if not isinstance(written, str) or not written.strip():
            continue
        if stated.strip() != written.strip():
            bad.append(f"{run}: row names agent {stated.strip()!r} but its "
                       f"{artifact_path.name} names {written.strip()!r}")
    return bad


def _record_branch_agreement_unbound(root) -> list[str]:
    """A round's records must all name one branch.

    A run directory holds three records that each name the branch the round ran
    on: the proposal list, the decision, and the gate artifact.  The branch name
    is how the evidence is found again -- it is the only handle a reader has on
    the commits, and the ledger row repeats it.  The identifier arm already binds
    ``cycle`` and ``run_id`` to the directory name, but nothing ever read
    ``branch``: a directory whose decision names one branch and whose artifact
    names another describes work on two different lines, and each file reads
    correctly on its own.

    Measured: 691 run directories hold two or more of those three records and
    state a branch, and every directory names one branch.

    Not judged: a value that is not a non-empty string, a directory with fewer
    than two records that state one, and ``pytest.json`` -- its ``branch`` is a
    different question (3 of the 31 that state one say ``prerelease``, the branch
    the suite finally ran on after the cherry-pick), so folding it in would judge
    a field that does not mean what the other three mean.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    if not gates.is_dir():
        return bad
    for run_dir in sorted(gates.iterdir()):
        if not run_dir.is_dir():
            continue
        stated: dict[str, str] = {}
        for name in ("proposals.json", "proposals_decision.json",
                     "no_gate.json", "gate.json"):
            path = run_dir / name
            if not path.is_file():
                continue
            try:
                record = load(path)
            except (OSError, ValueError):
                continue
            if not isinstance(record, dict):
                continue
            branch = record.get("branch")
            if not isinstance(branch, str) or not branch.strip():
                continue
            stated[name] = branch.strip()
        if len(stated) < 2:
            continue
        distinct = sorted(set(stated.values()))
        if len(distinct) == 1:
            continue
        named = ", ".join(f"{name} names {value!r}"
                          for name, value in sorted(stated.items()))
        bad.append(f"{run_dir.name}: one round, more than one branch: {named}")
    return bad


def _timed_path_proof_b8_unbound(root) -> list[str]:
    """The B8 a round quotes must be the B8 its own timing proof holds.

    ``timed_path_proof.json`` is the record that the round did or did not touch
    the timed roots, and it stamps the B8 figure it stands on -- either measured
    that round or reused from the last public median, and its note says which.
    The artifact stamps the same figure as the number the round quotes.  Nothing
    put the two side by side.  A round quoting a B8 its own proof does not hold
    reports a number whose stated provenance is a document that says something
    else, and both documents read fine alone.

    Measured: 213 run directories hold a proof that states the figure beside an
    artifact that states it too, and every pair agrees.

    Not judged: a proof that states no figure (the release-safety rounds record a
    note instead), a directory with no gate artifact, and a figure that is absent
    or not a number.  The tolerance is float noise: every honest pair is equal.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for proof_path in sorted(gates.glob("*/timed_path_proof.json")):
        try:
            proof = load(proof_path)
        except (OSError, ValueError):
            continue
        if not isinstance(proof, dict):
            continue
        quoted = proof.get("b8_tok_s")
        if isinstance(quoted, bool) or not isinstance(quoted, (int, float)):
            continue
        run = proof_path.parent.name
        artifact_path = None
        for name in ("no_gate.json", "gate.json"):
            if (proof_path.parent / name).is_file():
                artifact_path = proof_path.parent / name
                break
        if artifact_path is None:
            continue
        try:
            artifact = load(artifact_path)
        except (OSError, ValueError):
            continue
        if not isinstance(artifact, dict):
            continue
        reported = artifact.get("b8_tok_s")
        if isinstance(reported, bool) or not isinstance(reported, (int, float)):
            continue
        if abs(float(quoted) - float(reported)) > 1e-9:
            bad.append(f"{run}: {artifact_path.name} quotes b8_tok_s={reported:g} "
                       f"but its own timing proof holds {quoted:g}")
    return bad


def _approval_agreement_unbound(root) -> list[str]:
    """A verdict and the decision it executes must record the same approval.

    ``no_gate.json``/``gate.json`` and ``proposals_decision.json`` sit in the same
    directory and both stamp ``tl_approval``: the decision records what the TL
    approved, and the verdict repeats it as the authority it ran under.  Nothing
    read the two together.  A verdict naming a different approval than its own
    decision is a round running under an authorization the decision did not give
    -- and each file reads fine on its own, which is why the disagreement is the
    only thing that shows it.

    Measured: 63 directories state the field on both sides, and every pair names
    the same approval.

    Not judged: either side stating nothing, or stating something that is not a
    string -- 454 artifacts never name an approval and they predate the field.
    Surrounding space is not a disagreement.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for verdict in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        decision_path = verdict.parent / "proposals_decision.json"
        if not decision_path.exists():
            continue
        try:
            record = load(verdict)
            decision = load(decision_path)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict) or not isinstance(decision, dict):
            continue
        stated = record.get("tl_approval")
        decided = decision.get("tl_approval")
        if not isinstance(stated, str) or not isinstance(decided, str):
            continue
        if not stated.strip() or not decided.strip():
            continue
        if stated.strip() != decided.strip():
            bad.append(f"{verdict.parent.name}: {verdict.name} ran under "
                       f"{stated.strip()!r}, but its own decision records "
                       f"{decided.strip()!r}")
    return bad


ARTIFACT_KINDS = {"no_gate.json": "no_gate", "gate.json": "gate", "pytest.json": "pytest"}


def _artifact_kind_unbound(root) -> list[str]:
    """An artifact's ``kind`` must name the file it is written into.

    A run directory holds three fixed names and each one means a role: the gate
    verdict, the tooling verdict, the suite.  ``kind`` restates that role inside
    the file, and a reader who dispatches on it -- a dashboard, a report, a
    person -- has no other way to know a ``no_gate.json`` that says ``gate`` is
    not a gate.  Nothing compared the two.

    Measured: 2666 files carry one of the three names across 1377 directories;
    1375 state a ``kind`` and every one of them names its own file.

    Not judged: the 1291 older artifacts that state no ``kind`` at all.  A file
    that does not describe itself is not describing itself wrongly.  A ``kind``
    that is not a string cannot name a role, as is a file that does not parse.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for name, expected in ARTIFACT_KINDS.items():
        for artifact in sorted(gates.glob(f"*/{name}")):
            try:
                record = load(artifact)
            except (OSError, ValueError):
                continue
            if not isinstance(record, dict):
                continue
            if "kind" not in record:
                continue
            kind = record["kind"]
            if not isinstance(kind, str):
                bad.append(f"{artifact.parent.name}: {name} kind is not a name "
                           f"({type(kind).__name__}: {_text(kind)})")
                continue
            if kind.strip() != expected:
                bad.append(f"{artifact.parent.name}: {name} says kind {kind!r}, "
                           f"but the file's name means {expected!r}")
    return bad


ACCURACY_CASES = 12


def _accuracy_case_count_unbound(root) -> list[str]:
    """An accuracy block must measure the twelve cases the gate fixes.

    ``_artifact_pass_accuracy_unbound`` holds a declared pass to ``exact ==
    total`` -- which is satisfied by a round that measured three cases and got
    all three.  The release standard fixes the case set at twelve, and the two
    numbers in the block say how many were measured, so the count itself is
    checkable and nothing checked it.

    Measured: 71 artifacts and 129 rows state a ``total``; every one of them says
    12.  The archive agrees with the rule today.

    Not judged: an ``accuracy`` block that is not a mapping, and a ``total`` that
    is absent or not a number -- 452 artifacts and 1245 rows carry the block with
    no count inside it, and a block without a count is not a smaller sweep, it is
    a block that did not say.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for artifact in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        try:
            record = load(artifact)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        block = record.get("accuracy")
        if not isinstance(block, dict):
            continue
        total = block.get("total")
        if isinstance(total, bool) or not isinstance(total, (int, float)):
            continue
        if float(total) != ACCURACY_CASES:
            bad.append(
                f"{artifact.parent.name}: {artifact.name} states accuracy over "
                f"{total:g} cases, not the {ACCURACY_CASES} the gate fixes"
            )
    for path in sorted((Path(root) / "benchmarks" / "ledger").glob("*.json")):
        try:
            row = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        block = row.get("accuracy")
        if not isinstance(block, dict):
            continue
        total = block.get("total")
        if isinstance(total, bool) or not isinstance(total, (int, float)):
            continue
        if float(total) != ACCURACY_CASES:
            bad.append(
                f"{path.stem}: the ledger row states accuracy over {total:g} cases, "
                f"not the {ACCURACY_CASES} the gate fixes"
            )
    return bad


SUITE_COUNT_KEYS = ("passed", "failed", "errors", "skipped", "baseline")


def _row_suite_artifact_unbound(root) -> list[str]:
    """A row's suite counts must be the counts of the file it cites.

    ``test_suite`` is how a row answers "did the suite stay green": it names the
    ``pytest.json`` of its round and repeats the numbers.  Nothing compared the
    two, so a row could claim 848 passed while its own artifact recorded four
    failures -- the reader that trusted the row and the reader that trusted the
    artifact would have disagreed about the same round.

    Measured: 47 rows cite a suite artifact, every citation resolves, and every
    one of them repeats its artifact's ``passed``/``failed``/``errors``/
    ``skipped``/``baseline`` exactly.  The archive agrees with the rule today.

    Not judged: rows without ``test_suite`` (1362 -- the field is new), a
    non-string ``artifact``, an artifact whose body is not a mapping, and a
    count that only one of the two files states.  Absence is not a number.
    """
    bad: list[str] = []
    base = Path(root)
    for path in sorted((base / "benchmarks" / "ledger").glob("*.json")):
        try:
            row = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        suite = row.get("test_suite")
        if not isinstance(suite, dict):
            continue
        cited = suite.get("artifact")
        if not isinstance(cited, str) or not cited:
            continue
        target = base / cited
        if not target.is_file():
            bad.append(f"{path.stem}: test_suite cites {cited}, which is not in the archive")
            continue
        try:
            artifact = load(target)
        except (OSError, ValueError):
            continue
        if not isinstance(artifact, dict):
            continue
        for key in SUITE_COUNT_KEYS:
            claimed = suite.get(key)
            recorded = artifact.get(key)
            numbers = [v for v in (claimed, recorded)
                       if isinstance(v, (int, float)) and not isinstance(v, bool)]
            if len(numbers) != 2:
                continue
            if float(claimed) != float(recorded):
                bad.append(
                    f"{path.stem}: test_suite {key}={claimed} but {cited} records "
                    f"{key}={recorded}"
                )
    return bad


VERSION_MANIFEST_METRIC_TOL = 1e-9


def _version_manifest_metric_unbound(root) -> list[str]:
    """A version snapshot must publish the number its own row published.

    ``benchmarks/results/versions/vNNN/manifest.json`` is the release: it is the
    file every later reader quotes when it says how much a release was worth.
    The reader already holds a bundle to its slot name, to a canonically accepted
    run, and to the re-derived cumulative chain -- but never to the row's own
    ``perf_index``, so a snapshot could publish a headline its ledger row does
    not support while the product it multiplies stayed correct.

    Measured: 11 manifests, every one stating exactly its row's ``perf_index``
    (equal to the last bit, not merely close).  The tolerance is 1e-9, which is
    the float noise a re-serialised number can pick up, not a rounding licence.

    Not judged: a manifest without a numeric ``perf_index``, a manifest whose
    ``run_id`` has no row (the accepted-run rule already reports that), and a
    row without a numeric index.  Absence is not a number.
    """
    bad: list[str] = []
    versions = Path(root) / "benchmarks" / "results" / "versions"
    ledger = Path(root) / "benchmarks" / "ledger"
    for manifest_path in sorted(versions.glob("v*/manifest.json")):
        try:
            manifest = load(manifest_path)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict):
            continue
        run = manifest.get("run_id")
        if not isinstance(run, str) or not run:
            continue
        row_path = ledger / f"{run}.json"
        if not row_path.exists():
            continue
        try:
            row = load(row_path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        published = manifest.get("perf_index")
        recorded = row.get("perf_index")
        numeric = [v for v in (published, recorded)
                   if isinstance(v, (int, float)) and not isinstance(v, bool)]
        if len(numeric) != 2:
            continue
        if abs(float(published) - float(recorded)) > VERSION_MANIFEST_METRIC_TOL:
            bad.append(
                f"versions/{manifest_path.parent.name}: manifest perf_index "
                f"{float(published):.6f} != the row {run} recorded "
                f"{float(recorded):.6f}"
            )
    return bad


def _no_gate_verdict_unbound(root) -> list[str]:
    """A round that ran no gate cannot declare that something passed.

    ``no_gate.json`` is the artifact of a round that measured nothing: no timed
    comparison, no accuracy sweep, nothing to pass.  Its ``passed`` field is
    therefore always ``false`` -- 1297 of them -- and the two artifacts in the
    archive that say ``true`` are both ``gate.json`` files, where a pass means
    something.  Nothing read the pairing: a no-gate artifact could have declared
    a pass and every reader would have had to guess whether the verdict referred
    to the gate, the suite, or the round.

    Measured: 1297 ``no_gate`` artifacts, none claims a pass.  The rule is one
    clause: a file named ``no_gate.json`` must not carry ``passed: true``.

    Not judged: the field absent (older artifacts), the field non-boolean, and
    every ``gate.json`` -- what a gate artifact's verdict means is a different
    question with its own arms (``_artifact_verdict_metric_unbound`` and
    ``_artifact_pass_accuracy_unbound``), and this round does not re-judge it.
    """
    bad: list[str] = []
    for artifact in sorted((Path(root) / "benchmarks" / "results" / "gates").glob("*/no_gate.json")):
        try:
            record = load(artifact)
        except (OSError, ValueError):
            continue
        if isinstance(record, dict) and record.get("passed") is True:
            bad.append(
                f"{artifact.parent.name}: no_gate.json declares passed=true, but the "
                "round ran no gate to pass"
            )
    return bad


def _gate_performance_metric_unbound(root) -> list[str]:
    """A row that claims it cleared the performance gate must clear the bar.

    ``gates.G3_performance`` is the row's own assertion that the timed comparison
    beat the 1.03 bar, and ``perf_index`` in the same file is the number it beat
    it with.  Only *accepted* rows were ever read -- the verifier demanded the
    flag be true on a merge and never asked what the flag means when a row sets
    it: a rejected round could publish ``G3_performance: true`` beside an index
    under the bar and every reader would believe whichever of the two it wanted.

    Measured: 1303 rows state a boolean flag and a numeric index; 11 set it true,
    every one of them above the bar (the closest is 081008 at 1.0352 and the
    highest is 031005 at 1.2776).  The archive agrees with the rule today.

    The rule is one direction only, exactly as on the artifact side: ``false``
    is never evidence about the number -- a round rejected for accuracy or a
    clause while its index cleared the bar still records ``false`` elsewhere --
    so only ``true`` under the bar is a contradiction.  Rows without the flag,
    with a non-boolean spelling, without ``gates``, or without a numeric index
    are not judged: absence is not a claim.
    """
    bad: list[str] = []
    for path in sorted((Path(root) / "benchmarks" / "ledger").glob("*.json")):
        try:
            row = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        gates = row.get("gates")
        index = row.get("perf_index")
        if not isinstance(gates, dict):
            continue
        if gates.get("G3_performance") is not True:
            continue
        if isinstance(index, bool) or not isinstance(index, (int, float)):
            continue
        if float(index) < GATE_PERF_BAR:
            bad.append(
                f"{path.stem}: G3_performance is true beside perf_index "
                f"{float(index):.6f}, under the {GATE_PERF_BAR} bar"
            )
    return bad


PERF_INDEX_ARITHMETIC_TOL = 1e-3


def _perf_index_arithmetic_unbound(root) -> list[str]:
    """A row's ``perf_index`` must be the geometric mean of its own three ratios.

    The whole bar is judged on one number, and that number is defined as the cube
    root of the product of the three case ratios.  The row that states the index
    also states the bytes-per-second it was computed from -- ``metrics.<case>.
    baseline.primary_tok_s`` and ``metrics.<case>.candidate.primary_tok_s`` -- so
    the arithmetic is checkable from the file itself, and nothing checked it: a
    row could publish an index that no combination of its own three measurements
    produces, and every reader would take the verdict side of the file.

    Measured: 93 rows carry all three cases and an index; all 93 agree with the
    geometric mean of their own ratios to within 2.2e-4 (the largest, 022341, is
    off by 2.2e-4 because the published index is the median of the per-round
    ratios while ``primary_tok_s`` is the median of the per-round values -- a
    legitimate difference, not a contradiction).  The tolerance is 1e-3, four and
    a half times the largest honest gap.

    Not judged: rows whose ``metrics`` is null or empty (1302 of 1406 -- most
    rounds record a verdict without the raw pairs), rows missing one of the
    three cases (11), rows whose tokens-per-second are absent, non-numeric, or
    paired with a non-positive baseline, and rows with no numeric ``perf_index``.
    Absence is not arithmetic.
    """
    bad: list[str] = []
    cases = ("decode_b1", "decode_b8", "prefill_512")
    for path in sorted((Path(root) / "benchmarks" / "ledger").glob("*.json")):
        try:
            row = load(path)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        index = row.get("perf_index")
        metrics = row.get("metrics")
        if isinstance(index, bool) or not isinstance(index, (int, float)):
            continue
        if not isinstance(metrics, dict):
            continue
        ratios: dict[str, float] = {}
        for case in cases:
            block = metrics.get(case)
            if not isinstance(block, dict):
                break
            base = block.get("baseline")
            cand = block.get("candidate")
            if not isinstance(base, dict) or not isinstance(cand, dict):
                break
            low = base.get("primary_tok_s")
            high = cand.get("primary_tok_s")
            numeric = [v for v in (low, high)
                       if isinstance(v, (int, float)) and not isinstance(v, bool)]
            if len(numeric) != 2 or low <= 0:
                break
            ratios[case] = high / low
        if len(ratios) != 3:
            continue
        mean = (ratios["decode_b1"] * ratios["decode_b8"] * ratios["prefill_512"]) ** (1.0 / 3.0)
        if abs(float(index) - mean) > PERF_INDEX_ARITHMETIC_TOL:
            bad.append(
                f"{path.stem}: perf_index {float(index):.6f} is not the geometric mean of "
                f"its own three case ratios ({mean:.6f}, off by {abs(float(index) - mean):.2e})"
            )
    return bad


GATE_PERF_BAR = 1.03


def _artifact_verdict_metric_unbound(root) -> list[str]:
    """A gate that says it passed must publish a metric that clears the bar.

    ``passed`` is the artifact's own verdict and ``perf_index`` is the number it
    passed on; both sit in the same file and nothing read them together.  An
    artifact could therefore declare success beside a sub-bar measurement and
    every reader would take whichever of the two it happened to want.

    Measured: 1249 artifacts state a boolean verdict and a numeric index --
    1215 ``no_gate`` rejections below the bar, 30 ``gate`` rejections below it,
    and exactly 2 that declare a pass, both well above 1.03 (210135 at 1.0311
    and 215701 at 1.0609 were rejected beside indices that cleared it, which is
    a rejection for another reason -- accuracy or a clause -- so ``false`` is
    never evidence about the number and is not judged).

    So the rule is one direction only: ``true`` beside a number under the bar.
    A missing or non-numeric index is not judged either -- the artifact either
    states the measurement or it does not.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for artifact in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        run = artifact.parent.name
        try:
            record = load(artifact)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        if record.get("passed") is not True:
            continue
        stated = record.get("perf_index")
        if isinstance(stated, bool) or not isinstance(stated, (int, float)):
            continue
        if stated < GATE_PERF_BAR:
            bad.append(f"{run}: {artifact.name} declares passed=true beside "
                       f"perf_index={stated} under the {GATE_PERF_BAR} bar")
    return bad


BRANCH_GRANDFATHERED = frozenset({"023003", "102101"})


def _branch_names_own_run(run: str, branch: str) -> bool:
    """Does ``branch`` denote ``run``?

    The archive's spelling is ``bench-dev-improved-<run>-agent1``, and one round
    put its retry suffix last (``143001-r2`` recorded as
    ``bench-dev-improved-143001-agent1-r2``), which still denotes the same run:
    the round is the one whose retry counter moved, not a different round.
    """
    if run in branch:
        return True
    head, _, tail = run.rpartition("-")
    if head and tail[:1] == "r" and tail[1:].isdigit():
        return head in branch and f"-agent1-{tail}" in branch
    return False


def _artifact_branch_unbound(root) -> list[str]:
    """An artifact's branch must be the branch its own run was cut from.

    ``no_gate.branch`` / ``gate.branch`` is the branch the round built on, and
    the artifact sits in that round's directory: the two answer "which round was
    this?" and no arm compared them.  Measured: 1292 artifacts stamp a branch,
    none stamps a non-string, and 1289 of them name their own run; two name a
    different one (``023003`` leaves the slot empty, ``102101`` names
    ``100430``) and are grandfathered as measured drift rather than laundered.

    Not judged: 25 artifacts predate the field.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for artifact in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        run = artifact.parent.name
        if run in BRANCH_GRANDFATHERED:
            continue
        try:
            record = load(artifact)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        branch = record.get("branch")
        if branch is None:
            continue
        if not isinstance(branch, str):
            bad.append(f"{run}: {artifact.name} branch is not a branch name "
                       f"({type(branch).__name__}: {_text(branch)})")
            continue
        if not _branch_names_own_run(run, branch):
            bad.append(f"{run}: {artifact.name} records branch {branch!r}, which "
                       f"does not denote this run")
    return bad


SUITE_COUNT_GRANDFATHERED = frozenset({"001511", "010139", "214206"})


def _artifact_suite_counts_unbound(root) -> list[str]:
    """The suite numbers an artifact quotes must be the ones its pytest.json holds.

    The row's own arithmetic is checked against the row; the artifact quotes the
    same four counts (``passed``/``failed``/``errors``/``skipped``) from the
    suite it cites, and nothing compared the quote with the file.  Measured over
    the 1050 artifacts where both sides state an integer for the same key: 1047
    agree on every key and three say ``passed: 0`` against a suite that passed
    hundreds (``001511``, ``010139``, ``214206``), which are grandfathered as
    measured drift.

    Not judged: artifacts that keep a boolean where the file keeps a count (a
    "did it pass" flag, not a lower number) and artifacts that state no count at
    all.  Those answer a different question, and coercing ``True`` to 1 would
    invent a defect the writer never claimed.

    ``baseline`` joined the quote later: the artifact repeats the suite size the
    round was measured against, which is the number its delta is a delta against.
    Measured over the 476 artifacts whose citation resolves and where both sides
    state an integer: all 476 say the same baseline.  The 635 that state none on
    either side are not judged -- the early rounds wrote no baseline at all, on
    both sides equally.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for artifact in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        run = artifact.parent.name
        if run in SUITE_COUNT_GRANDFATHERED:
            continue
        try:
            record = load(artifact)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        suite = record.get("test_suite")
        if not isinstance(suite, dict):
            continue
        cited = suite.get("artifact")
        if not isinstance(cited, str) or not cited.strip():
            continue
        path = Path(cited)
        resolved = next((c for c in ([path] if path.is_absolute()
                                     else [artifact.parent / path, Path(root) / path])
                         if c.exists()), None)
        if resolved is None:
            continue
        try:
            held = load(resolved)
        except (OSError, ValueError):
            continue
        if not isinstance(held, dict):
            continue
        for key in ("passed", "failed", "errors", "skipped", "baseline"):
            quoted, actual = suite.get(key), held.get(key)
            if isinstance(quoted, bool) or isinstance(actual, bool):
                continue
            if not isinstance(quoted, int) or not isinstance(actual, int):
                continue
            if quoted != actual:
                bad.append(f"{run}: {artifact.name} quotes {key}={quoted} but its "
                           f"cited suite holds {key}={actual}")
    return bad


def _artifact_verdict_unbound(root, entries) -> list[str]:
    """The artifact's own verdict must agree with the verdict published beside it.

    ``gates/<run>/no_gate.json`` and ``gate.json`` each carry a ``decision``, and
    the ledger row for the same run carries another.  No reader compared the two:
    the artifact arms read the receipt half of the file, the ledger arms read the
    row, and nothing put the two verdicts side by side.  They are not the same
    vocabulary -- the artifact says whether the gate passed, the row says how the
    cycle ended (``accepted``/``rejected``/``timeout``/``inconclusive``/
    ``skipped``) -- but they overlap in the only two places where a disagreement
    would mean the record contradicts itself:

    - an artifact that says ``passed`` for a run whose row is not ``accepted``;
    - an artifact whose verdict is ``rejected`` for a run whose row is
      ``accepted`` (the two ``passed`` artifacts, 000402 and 000703, both sit
      beside an accepted row).

    The rest of the cross-tab is a vocabulary difference, not a defect, and it is
    measured rather than assumed: 33 artifacts say ``rejected`` beside a row that
    says ``timeout`` and 3 beside ``inconclusive``, because a timed-out cycle's
    gate did reject -- the words answer different questions.  Sixteen artifacts
    append prose to the verdict (``rejected (gate-inert tooling landing, no gate
    burned)``), so the head word is what is read, and the suffix is left as the
    author's note.  Fourteen carry no decision at all and are not judged, nor are
    artifacts with no row (the row is where a published verdict lives).
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for artifact in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        run = artifact.parent.name
        row = entries.get(run)
        if not isinstance(row, dict):
            continue
        try:
            record = load(artifact)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        verdict = record.get("decision")
        if verdict is None:
            continue
        if not isinstance(verdict, str):
            bad.append(f"{run}: artifact decision is not a string "
                       f"({type(verdict).__name__}: {_text(verdict)})")
            continue
        head = verdict.strip().split(" ")[0].strip("(),;:")
        decision = row.get("decision")
        if head == "passed" and decision != "accepted":
            bad.append(f"{run}: artifact says passed but its ledger row says "
                       f"{decision!r}")
        elif head == "rejected" and decision == "accepted":
            bad.append(f"{run}: artifact says rejected but its ledger row says "
                       f"accepted")
        elif head not in ("passed", "rejected"):
            bad.append(f"{run}: artifact decision {verdict!r} is neither passed "
                       f"nor rejected")
    return bad


GATE_ARTIFACT_GRANDFATHERED = frozenset({"124848", "130141"})


def _gate_artifact_unbound(root, entries) -> list[str]:
    """The row's pointer to its own evidence must still resolve.

    ``gate_artifact`` is how every row names the file that proves it: 1292 rows
    cite a path under ``benchmarks/results/gates/``, one cites the same tree by
    absolute path, 95 predate the field, and exactly two cite ``/tmp``
    (124848, 130141).  Until now the field was only read on *accepted* rows,
    where ``_accepted_test_evidence_unbound`` follows it to ``pytest.json`` --
    every rejected row's citation has been pointing at something nobody checks.
    A ledger whose evidence pointer can dangle is a ledger that cannot be read
    back, and the two ``/tmp`` rows are the proof: their target is long gone.

    The rule is resolution, not formatting: a cited path is read relative to the
    archive and must exist.  An absolute path is accepted if it resolves inside
    the archive (203837 cites the repo by absolute path; /home/lucasbai is an
    alias of /data/home/lucasbai here, so both sides are resolved before the
    containment test).  A path that resolves outside it is not this archive's
    evidence even if the file happens to exist.

    The two ``/tmp`` rows are grandfathered by run id, and they are the reason
    the convention exists: both predate the rule that gate artifacts are written
    under ``benchmarks/results/gates/``, and both are ``rejected`` rounds whose
    numbers were already published.  Deleting the citation would rewrite the
    row; the honest record is the citation plus this note.  Absence is not
    judged -- 95 rows are older than the field.
    """
    bad: list[str] = []
    base = Path(root).resolve()
    for run, row in sorted(entries.items()):
        if not isinstance(row, dict) or "gate_artifact" not in row:
            continue
        cited = row.get("gate_artifact")
        if cited is None:
            continue
        if not isinstance(cited, str):
            bad.append(f"{run}: gate_artifact is not a path string "
                       f"({type(cited).__name__}: {_text(cited)})")
            continue
        if not cited.strip():
            bad.append(f"{run}: gate_artifact is blank, so it cites no evidence")
            continue
        if run in GATE_ARTIFACT_GRANDFATHERED:
            continue
        cited_path = Path(cited)
        target = (cited_path if cited_path.is_absolute() else base / cited_path)
        try:
            resolved = target.resolve()
            resolved.relative_to(base)
        except (OSError, RuntimeError, ValueError):
            bad.append(f"{run}: gate_artifact {cited!r} resolves outside the "
                       f"archive, so it is not this archive's evidence")
            continue
        if not resolved.is_file():
            bad.append(f"{run}: gate_artifact {cited!r} does not exist, so the "
                       f"row's evidence pointer dangles")
    return bad


def _artifact_approval_verb_unbound(root) -> list[str]:
    """``tl_approved`` is the boolean half of the receipt beside it.

    A gate artifact records the approval twice: ``tl_approved`` (a boolean) and
    ``tl_approval`` (the receipt, ``APPROVED:<proposal>``).  The readers in this
    file all read the *receipt* -- its id, its binding to the decision file, its
    signoff sibling -- and none reads the boolean, so the two halves of one
    statement were never compared: an artifact could say ``tl_approved: false``
    while carrying ``APPROVED:something``, or ``true`` while carrying no
    receipt at all, and every arm would stay green.

    The archive is already of one mind here, which is why the rule is free: 428
    artifacts carry ``tl_approved: true`` and every one of them carries an
    ``APPROVED:<id>`` receipt; exactly one carries ``false`` (130438, the
    all-lanes-NO_ADMISSIBLE round) and it carries no approval at all.  So the
    rule is agreement, not presence: judge an artifact only when it states the
    boolean, and require the receipt to agree with it.

    Seven artifacts spell the absent boolean as ``"tl_approved": null``
    (134526/140945/143347/145117/151224/153501/164800); a null is the second
    spelling of absent, exactly as with the ledger's ``kind``, and reading it as
    a malformed boolean would red seven well-formed artifacts.

    The 92 artifacts that carry a receipt and no boolean are not judged.  They
    hold three things in that slot: 76 real approval receipts, two verdict
    spellings, and -- this is the part worth naming rather than hiding -- seven
    that carry ``SIGNED:<run>-<slug>``, a *signoff* receipt sitting in the
    approval slot (175339, 180643, 182416, 183626, 185431, 192243, 200739).
    All seven are on 2026-12-01 between 18:06 and 20:32, one contiguous run of
    cycles, and every neighbouring cycle before and after writes the signoff to
    ``tl_signoff`` and the approval to ``tl_approval``.  That is one writer-era,
    not a convention, so a slot-typing rule would have to carve out an epoch --
    the failure §7.552.1 names.  The window is dated here instead, and waiting
    for a boolean on those seven is what keeps them out of this arm's scope: a
    boolean rule written now would silently accept the wrong document in the
    slot, so the rule states that it does not read that case.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for artifact in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        run = artifact.parent.name
        try:
            record = load(artifact)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict) or "tl_approved" not in record:
            continue
        approved = record.get("tl_approved")
        if approved is None:
            continue
        if not isinstance(approved, bool):
            bad.append(f"{run}: tl_approved is not a boolean "
                       f"({type(approved).__name__}: {_text(approved)})")
            continue
        receipt = record.get("tl_approval")
        names = _approval_id_of(receipt) if isinstance(receipt, str) else None
        if approved and not (names or "").strip():
            bad.append(f"{run}: tl_approved is true but its tl_approval "
                       f"({_text(receipt)}) is not an APPROVED:<proposal> receipt")
        if not approved and names:
            bad.append(f"{run}: tl_approved is false but its tl_approval names "
                       f"{names!r}")
    return bad


LEDGER_KINDS = frozenset({"no_gate", "gate_comparison"})


def _ledger_kind_unbound(root, entries) -> list[str]:
    """A row's ``kind`` is a claim about which artifact its run wrote.

    ``kind`` sorts the archive: 1244 rows say ``no_gate`` and 65 say
    ``gate_comparison``; 79 predate the field and carry neither.  Nothing reads
    it -- the evidence walk keys off ``gate_artifact`` and the file that
    happens to exist, so a row could be labelled one thing and its run's
    directory could hold the other, and both readers would stay green.  The
    two spellings also have to be exactly these two: ``gate`` is the file name,
    not a row kind, and a third spelling would silently fall out of every count
    that groups by this field.

    The archive agrees with itself today, which is why the rule costs nothing:
    all 1244 ``no_gate`` rows have ``no_gate.json`` and none has ``gate.json``;
    all 65 ``gate_comparison`` rows have no ``no_gate.json`` (34 have
    ``gate.json``, 31 have neither, because their directory was never kept).
    So the rule is written as a contradiction check, not as a presence check:
    a row that says ``no_gate`` must not sit beside a merged ``gate.json``,
    and a row that says ``gate_comparison`` must not sit beside a
    ``no_gate.json`` -- each is the other one's counterexample.

    The 79 rows with no ``kind`` are not judged, and neither are the four that
    spell absence as ``"kind": null`` (153245/160143/172712/183422): the field
    is either there or it is not, and a null is the second spelling of the
    first.  They span the whole archive -- this is the schema before the field,
    not one era -- so "must carry a kind" would red 79 well-formed rows.
    """
    bad: list[str] = []
    gates = Path(root) / "benchmarks" / "results" / "gates"
    for run, row in sorted(entries.items()):
        if not isinstance(row, dict) or "kind" not in row:
            continue
        kind = row.get("kind")
        if kind is None:
            continue
        if not isinstance(kind, str):
            bad.append(f"{run}: kind is not a string "
                       f"({type(kind).__name__}: {_text(kind)})")
            continue
        if kind not in LEDGER_KINDS:
            bad.append(f"{run}: kind {kind!r} is not one of "
                       f"{sorted(LEDGER_KINDS)}")
            continue
        directory = gates / run
        no_gate = (directory / "no_gate.json").exists()
        gate = (directory / "gate.json").exists()
        if kind == "no_gate" and gate:
            bad.append(f"{run}: row says no_gate but its directory holds "
                       f"gate.json, the artifact of a merged run")
        if kind == "gate_comparison" and no_gate:
            bad.append(f"{run}: row says gate_comparison but its directory "
                       f"holds no_gate.json, the artifact of an unmerged run")
    return bad


RUNBOOK_HEADING = re.compile(r"^#{2,6}\s*(?:§\s*)?([0-9]+(?:\.[0-9]+)+)\s", re.M)
ERRATA_SECTION_REF = re.compile(r"(?:§\s*|section\s+)([0-9]+(?:\.[0-9]+)+)")


def _errata_unbound(root) -> list[str]:
    """An errata entry is a claim of falsity, and it must be readable as one.

    ``errata`` is the archive's own correction-of-record field: it exists so a
    published row can carry "this sentence was false" without rewriting the
    sentence (the archive is append-only, and the trend keeps its history).
    Three rows carry it in four entries, and no reader opened the field at all:
    ``check_evidence`` has no keyword for it and neither does this file.  A
    correction no reader can parse is a comment.

    The contract read here is the one the four entries already keep:

    - an entry is an object carrying ``target``, ``claim`` and ``defect`` as
      non-empty text -- what it corrects, what was claimed, what is wrong;
    - ``defect`` is read as text, and its *wording* is not judged: 122003's
      first entry refutes its claim with a file count and a grep result and
      never uses the word "false", so a rule demanding that word would red a
      real correction -- exactly the false-positive shape the readers in this
      file keep having to back out of.  What the entry is for is left to its
      author; what it must be is parseable;
    - ``supersedes_not_rewrites``, when present, must be truthy -- the two
      spellings in the archive are ``true`` and a sentence saying so, and both
      mean the historical text stands;
    - a runbook section cited by number (``§7.446`` or ``section 7.446``) must
      exist as a heading.  The correction is the one place a reader is sent to
      another document by number, so the number has to be resolvable; the
      runbook numbers headings in two schemes (``### 7.N`` and ``## §7.N``),
      both of which this accepts.

    Nothing here judges whether the correction is *right* -- that is the
    author's claim, and the four entries are its record.
    """
    bad: list[str] = []
    ledger = Path(root) / "benchmarks" / "ledger"
    runbook = Path(root) / "docs" / "CYCLE_RUNBOOK.md"
    try:
        headings = set(RUNBOOK_HEADING.findall(runbook.read_text(encoding="utf-8")))
    except OSError:
        headings = set()
    for path in sorted(ledger.glob("*.json")):
        run = path.stem
        try:
            row = load(path)
        except (OSError, ValueError):
            continue
        errata = row.get("errata")
        if errata is None:
            continue
        if not isinstance(errata, list):
            bad.append(f"{run}: errata is not a list "
                       f"({type(errata).__name__}: {_text(errata)})")
            continue
        for index, entry in enumerate(errata):
            where = f"{run}: errata[{index}]"
            if not isinstance(entry, dict):
                bad.append(f"{where} is not an object "
                           f"({type(entry).__name__}: {_text(entry)})")
                continue
            missing = [key for key in ("target", "claim", "defect")
                       if not isinstance(entry.get(key), str)
                       or not entry[key].strip()]
            if missing:
                bad.append(f"{where} does not carry {missing} as non-empty text, "
                           f"so the correction cannot be told from a note")
                continue
            if "supersedes_not_rewrites" in entry:
                if not entry["supersedes_not_rewrites"]:
                    bad.append(f"{where} supersedes_not_rewrites is falsy, which "
                               f"would mean the quoted text was rewritten")
            cited = ERRATA_SECTION_REF.findall(
                " ".join(str(entry[key]) for key in ("target", "claim", "defect")))
            for number in cited:
                if number not in headings:
                    bad.append(f"{where} cites runbook section {number}, which no "
                               f"heading carries")
    return bad


def _accepted_signoff_unbound(cycles, entries) -> list[str]:
    """G5: the receipt on an accepted row must name that row's own proposal.

    ``G5_review`` is a boolean the row asserts about itself, and until this
    check nothing on the release path re-derived it: this file re-derives
    ``G1_tests`` from ``pytest.json`` and ``G2``/``G3``/``perf_index`` from the
    row's own numbers, and ``_accepted_test_evidence_unbound`` exists because
    "the row's own assertion is not evidence".  The same argument applies to the
    signature, and the writer already implements the rule
    (``record_ledger.signoff_format_error``: ``SIGNED:<this proposal_id>``); it
    is simply never replayed by a reader, so a row whose receipt is ``"yes"``,
    or names a sibling proposal, keeps satisfying the release gate.  Replaying
    the writer's own function keeps one definition of the contract instead of
    two that can drift.
    """
    from scripts.record_ledger import signoff_format_error  # the writer's own rule

    bad: list[str] = []
    for cycle in cycles:
        if cycle["decision"] != "accepted":
            continue
        run = cycle["run_id"]
        if run in SIGNOFF_GRANDFATHERED:
            continue
        row = entries.get(run) or {}
        proposal = row.get("proposal_id")
        proposal = proposal if isinstance(proposal, str) else ""
        signoff = row.get("tl_signoff")
        if not isinstance(signoff, str):
            # ``signoff_format_error`` calls ``.strip()``; a hand-edited row can
            # carry a number, a list or null here.  An unreadable receipt is not
            # a signature, so report it rather than crash the diagnostic.
            bad.append(f"{run}: G5_review receipt is not a string "
                       f"({type(signoff).__name__}: {signoff!r})")
            continue
        error = signoff_format_error(signoff, proposal)
        if error:
            bad.append(f"{run}: {error}")
    return bad


def load(src: "str | Path") -> dict:
    """Parse JSON from a path or ``git show`` output; {} when unusable.

    Every input of the release verifier goes through this one reader, and every
    caller does ``.get()`` on what it returns.  A document can be valid JSON and
    still be the wrong shape -- ``[]``, ``[1]``, ``"x"``, ``3``, ``null`` -- and
    that is exactly the corruption ``ledger_integrity`` refuses as a list-shaped
    row.  Returning it verbatim used to raise ``AttributeError`` three call
    sites later, which aborted main() before it printed the report, i.e. the
    go/no-go signal for a push became an unhandled crash with no verdict.  Bad
    shape is a reported problem, not a reason to lose the report.
    """
    try:
        data = json.loads(src.read_text(encoding="utf-8") if isinstance(src, Path) else src)
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        # Undecodable bytes are a parse failure like any other: the verifier
        # must report them, not die with a traceback before printing a verdict.
        return {}
    return data if isinstance(data, dict) else {}

def git(root: Path, *args: str) -> tuple[int, str]:
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    return proc.returncode, proc.stdout.strip()

def _close(left, right) -> bool:
    """Compare two chain values without pretending floats are exact."""
    if isinstance(left, bool) or isinstance(right, bool):
        return False
    try:
        a, b = float(left), float(right)
    except (TypeError, ValueError):
        return False
    return math.isfinite(a) and math.isfinite(b) and math.isclose(
        a, b, rel_tol=1e-9, abs_tol=1e-12)

def _text(value) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return repr(value)
    return repr(float(value))

def _index_from_ratios(cases: dict) -> "float | None":
    """Re-derive ``perf_index`` the way the gate measured it.

    ``run_gate.py:250`` writes ``(r_b1 * r_b8 * r_pre) ** (1/3)`` into the row and
    ``RELEASE_STANDARD.md:205`` documents that as the definition; the chain, the
    dashboard headline and every bundle are built from it.  ``None`` means the row
    cannot be verified -- an accepted row with no derivable ratio set is refused
    rather than given the benefit of the doubt.
    """
    ratios = []
    for case in CASES:
        record = cases.get(case) or {}
        ratios.append(record.get("ratio"))
    if any(r is None for r in ratios):
        return None
    product = 1.0
    for r in ratios:
        product *= r
    return product ** (1.0 / 3.0)

def main() -> int:
    ap = argparse.ArgumentParser(description="assert the publish actually landed")
    ap.add_argument("--run-id", default="")
    ap.add_argument("--ref", default="origin/prerelease")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    args = ap.parse_args()
    root = Path(args.root).resolve()
    ledger, versions = root / "benchmarks/ledger", root / "benchmarks/results/versions"
    entries = {p.stem: load(p) for p in sorted(ledger.glob("*.json"))}
    run_id = args.run_id or max(entries, key=lambda k: entries[k].get("created_at") or "", default="")
    e = entries.get(run_id) or {}
    g = e.get("gates") if isinstance(e.get("gates"), dict) else {}
    dirs = len(list(versions.glob("v*/manifest.json")))

    # Canonical re-derivation.  ``load_cycles`` is the only supported input to
    # ``accepted_cycle``: raw ledger rows do not carry the flattened case block,
    # so feeding them would measure 0/8 accepted.
    # A corrupt row is a reported problem, not a reason to abort this
    # diagnostic: it must still emit its JSON report and exit 1.  (The three
    # artifact writers abort instead -- they would otherwise publish the hole.)
    integrity_problem = ""
    try:
        cycles = load_cycles(ledger)
    except LedgerIntegrityError as exc:
        cycles = []
        integrity_problem = f"{exc} (missing or unparseable)"
    accepted = sum(1 for c in cycles if c["accepted"])
    accepted_ids = [c["run_id"] for c in cycles if c["accepted"]]
    accepted_set = set(accepted_ids)
    by_run = {c["run_id"]: c for c in cycles}
    chain = cycles[-1]["cumulative"] if cycles else 1.0
    bogus = [c["run_id"] for c in cycles
             if c["decision"] == "accepted" and not c["accepted"]]
    bad_gates: list[str] = []
    for cycle in cycles:
        if cycle["decision"] != "accepted":
            continue
        gates = cycle["gates"] if isinstance(cycle["gates"], dict) else {}
        for name in ("G2_accuracy", "G3_performance"):
            if gates.get(name) is not True:
                bad_gates.append(f"{cycle['run_id']}: {name}={gates.get(name)!r}")
    bad_test_evidence = _accepted_without_test_evidence(cycles)
    # The chain multiplies ``perf_index``; the row's own metrics are the only
    # evidence that number was measured rather than typed, and no artifact
    # disagrees with it as long as they were all regenerated from it.
    bad_index: list[str] = []
    for cycle in cycles:
        if not cycle["accepted"]:
            continue
        cases = cycle["cases"] if isinstance(cycle["cases"], dict) else {}
        derived = _index_from_ratios(cases)
        if derived is None:
            bad_index.append(f"{cycle['run_id']}: no derivable b1/b8/prefill ratio "
                             f"block to re-derive perf_index from")
        elif not _close(cycle["perf_index"], derived):
            bad_index.append(f"{cycle['run_id']}: perf_index {_text(cycle['perf_index'])} "
                             f"!= {_text(derived)} re-derived from its own metrics")

    # ``G2_accuracy`` is a boolean the row asserts about itself; the evidence
    # behind it is the row's ``accuracy`` block, and a *clean sweep* is the only
    # outcome the standard accepts.  Trusting ``passed`` alone let a re-published
    # row recording 11/12 exact keep multiplying the chain and ship in a bundle
    # labelled with its own exact/total -- no other check reads those two numbers.
    bad_accuracy: list[str] = []
    for cycle in cycles:
        if not cycle["accepted"]:
            continue
        accuracy = cycle["accuracy"] if isinstance(cycle["accuracy"], dict) else {}
        exact, total = accuracy.get("exact"), accuracy.get("total")
        if (isinstance(exact, bool) or isinstance(total, bool)
                or not isinstance(exact, int) or not isinstance(total, int)):
            bad_accuracy.append(f"{cycle['run_id']}: accuracy exact/total are not case "
                                f"counts ({_text(exact)}/{_text(total)})")
        elif total <= 0 or exact != total:
            bad_accuracy.append(f"{cycle['run_id']}: accuracy {exact}/{total} exact is "
                                f"not a clean sweep while G2_accuracy is true")

    bad_test_anchor = _accepted_test_evidence_unbound(cycles, entries, root)
    bad_signoff = _accepted_signoff_unbound(cycles, entries)
    bad_timed = _timed_path_contradiction(entries)
    bad_approval = _accepted_approval_unbound(cycles, entries)
    bad_tlid = _tl_proposal_unbound(entries)
    bad_artifact_tlid = _artifact_tl_proposal_unbound(root)
    bad_decision_receipt = _decision_self_receipt_unbound(root)
    bad_errata = _errata_unbound(root)
    bad_kind = _ledger_kind_unbound(root, entries)
    bad_approval_verb = _artifact_approval_verb_unbound(root)
    bad_gate_artifact = _gate_artifact_unbound(root, entries)
    bad_artifact_verdict = _artifact_verdict_unbound(root, entries)
    bad_artifact_id = _artifact_identifier_unbound(root)
    bad_suite_citation = _artifact_suite_citation_unbound(root)
    bad_branch = _artifact_branch_unbound(root)
    bad_suite_counts = _artifact_suite_counts_unbound(root)
    bad_record_id = _record_identifier_unbound(root)
    bad_membership = _decision_membership_unbound(root)
    bad_metric = _artifact_metric_unbound(root)
    bad_verdict_metric = _artifact_verdict_metric_unbound(root)
    bad_pass_accuracy = _artifact_pass_accuracy_unbound(root)
    bad_single_approval = _proposals_single_approval_unbound(root)
    bad_both_verdicts = _gate_artifacts_both_unbound(root)
    bad_scope = _approved_scope_unbound(root)
    bad_proposal_ids = _proposal_ids_unique_unbound(root)
    bad_main_touched = _main_touched_unbound(root)
    bad_perf_arithmetic = _perf_index_arithmetic_unbound(root)
    bad_gate_perf_metric = _gate_performance_metric_unbound(root)
    bad_no_gate_verdict = _no_gate_verdict_unbound(root)
    bad_version_metric = _version_manifest_metric_unbound(root)
    bad_row_suite = _row_suite_artifact_unbound(root)
    bad_accuracy_cases = _accuracy_case_count_unbound(root)
    bad_artifact_kind = _artifact_kind_unbound(root)
    bad_approval_agreement = _approval_agreement_unbound(root)
    bad_accuracy_verdict = _accuracy_verdict_arithmetic_unbound(root)
    bad_perf_agreement = _perf_index_row_agreement_unbound(root)
    bad_row_kind = _row_kind_agreement_unbound(root)
    bad_row_identity = _row_run_id_names_its_file_unbound(root)
    bad_pass_agreement = _accuracy_pass_token_agreement_unbound(root)
    bad_document_cycle = _gate_document_cycle_unbound(root)
    bad_case_list = _accuracy_case_list_unbound(root)
    bad_suite_quote = _suite_quote_agreement_unbound(root)
    bad_proof_b8 = _timed_path_proof_b8_unbound(root)
    bad_branch_agreement = _record_branch_agreement_unbound(root)
    bad_row_agent = _row_agent_agreement_unbound(root)
    bad_citation_scope = _artifact_suite_citation_scope_unbound(root)
    bad_accuracy_claim = _accuracy_gate_claim_unbound(root)
    bad_runbook_run = _runbook_section_run_unbound(root)
    bad_verdict = _verdict_agreement_unbound(root)
    bad_timed_claim = _timed_path_claim_agreement_unbound(root)
    bad_record_name = _record_run_name_unbound(root)
    bad_gate_value = _gate_tick_value_unbound(root)
    bad_runbook_commit = _runbook_commit_touch_unbound(root)
    bad_metric_spread = _metric_spread_unbound(root)
    bad_perf_ratios = _perf_index_ratios_unbound(root)
    bad_ttft_summary = _ttft_summary_unbound(root)
    bad_agreement_ratio = _accuracy_agreement_ratio_unbound(root)
    bad_trend_chain = _trend_chain_unbound(root)
    bad_metrics_csv = _metrics_csv_manifest_unbound(root)
    bad_runbook_counts = _runbook_suite_count_unbound(root)
    bad_runbook_clocks = _runbook_clock_claim_unbound(root)
    bad_versions_index = _versions_index_manifest_unbound(root)
    bad_trend_rows = _perf_trend_row_unbound(root)
    bad_board_cycles = _dashboard_cycle_unbound(root)
    bad_trend_summary = _trend_summary_unbound(root)
    bad_version_readme = _version_readme_unbound(root)
    bad_gate_registry = _gate_registry_tally_unbound(root)
    bad_live_cycles = _live_cycles_entry_unbound(root)
    bad_ledger_index = _ledger_index_run_list_unbound(root)
    bad_version_snapshot = _version_ledger_snapshot_unbound(root)
    bad_page_census = _dashboard_page_census_unbound(root)
    bad_board_versions = _dashboard_version_list_unbound(root)
    bad_g4_invariant = _registry_g4_invariant_unbound(root)
    bad_proposals_header = _proposals_header_unbound(root)
    bad_gate_dir_identity = _gate_dir_run_identity_unbound(root)
    bad_trend_figure = _perf_trend_figure_unbound(root)
    bad_registry_reading = _registry_entry_reading_unbound(root)
    bad_registry_table = _gate_registry_md_table_unbound(root)
    bad_runbook_sequence = _runbook_heading_sequence_unbound(root)
    bad_scripts_define_once = _scripts_define_once_unbound(root)
    bad_runbook_start_clock = _runbook_start_clock_unbound(root)
    bad_gate_scope_files_exist = _gate_scope_files_exist_unbound(root)
    bad_row_changed_files_gate_dir = _row_changed_files_gate_dir_unbound(root)
    bad_gate_config_bar = _gate_config_bar_unbound(root)
    bad_gate_round_records = _gate_round_records_unbound(root)
    bad_gate_round_index = _gate_round_index_arithmetic_unbound(root)
    bad_gate_verdict_reason = _gate_verdict_reason_unbound(root)
    bad_pytest_command_scope = _pytest_command_scope_unbound(root)
    bad_gate_config_rounds = _gate_config_rounds_unbound(root)
    bad_gate_factor_is_the_product_of_its_own_ratios = _gate_factor_is_the_product_of_its_own_ratios_unbound(root)
    bad_gate_accuracy_is_the_artifact_it_carries = _gate_accuracy_is_the_artifact_it_carries_unbound(root)
    bad_gate_round_factor_is_the_product_of_its_case_ratios = _gate_round_factor_is_the_product_of_its_case_ratios_unbound(root)
    bad_gate_baseline_is_a_commit_its_candidate_builds_on = _gate_baseline_is_a_commit_its_candidate_builds_on_unbound(root)
    bad_gate_warmup_fields = _gate_warmup_fields_unbound(root)
    bad_gate_run_id_matches_cycle = _gate_run_id_matches_cycle_unbound(root)
    bad_no_gate_verdict_excludes_acceptance = _no_gate_verdict_excludes_acceptance_unbound(root)
    bad_one_verdict_per_run = _one_verdict_per_run_unbound(root)
    bad_version_bundle_names_itself = _version_bundle_names_itself_unbound(root)
    bad_no_empty_round_directory = _no_empty_round_directory_unbound(root)
    bad_version_index_names_live_bundles = _version_index_names_live_bundles_unbound(root)
    bad_version_index_echoes_manifest_run = _version_index_echoes_manifest_run_unbound(root)
    bad_version_bundle_is_an_accepted_round = _version_bundle_is_an_accepted_round_unbound(root)
    bad_version_index_echoes_manifest_factor = _version_index_echoes_manifest_factor_unbound(root)
    bad_version_index_latest_is_the_newest = _version_index_latest_is_the_newest_unbound(root)
    bad_version_index_cumulative_is_the_product = _version_index_cumulative_is_the_product_unbound(root)
    bad_dashboard_versions_echo_the_index = _dashboard_versions_echo_the_index_unbound(root)
    bad_dashboard_summary_names_the_latest_release = _dashboard_summary_names_the_latest_release_unbound(root)
    bad_gate_registry_totals_its_entries = _gate_registry_totals_its_entries_unbound(root)
    bad_ledger_index_covers_the_ledger = _ledger_index_covers_the_ledger_unbound(root)
    bad_dashboard_cycles_echo_the_ledger = _dashboard_cycles_echo_the_ledger_unbound(root)
    bad_gate_registry_summary_matches_its_status_table = _gate_registry_summary_matches_its_status_table_unbound(root)
    bad_version_index_echoes_the_row_timestamp = _version_index_echoes_the_row_timestamp_unbound(root)
    bad_version_candidate_sha_is_the_measured_commit = _version_candidate_sha_is_the_measured_commit_unbound(root)
    bad_dashboard_cumulative_is_the_product_of_its_chain = _dashboard_cumulative_is_the_product_of_its_chain_unbound(root)
    bad_dashboard_point_sequence_is_numbered_and_unique = _dashboard_point_sequence_is_numbered_and_unique_unbound(root)
    bad_regenerated_boards_are_stamped_after_the_rows_they_summarize = _regenerated_boards_are_stamped_after_the_rows_they_summarize_unbound(root)
    bad_publish_stamps_declare_their_contract_and_refs = _publish_stamps_declare_their_contract_and_refs_unbound(root)
    bad_runbook_headings_are_distinct_and_in_order = _runbook_headings_are_distinct_and_in_order_unbound(root)
    bad_trend_page_figures_resolve = _trend_page_figures_resolve_unbound(root)
    bad_runbook_sections_name_a_filed_cycle = _runbook_sections_name_a_filed_cycle_unbound(root)
    bad_round_restates_the_suite_its_artifact_records = _round_restates_the_suite_its_artifact_records_unbound(root)
    bad_version_trend_page_ends_at_the_release_it_records = _version_trend_page_ends_at_the_release_it_records_unbound(root)
    bad_version_bundle_metrics_table_names_its_cases = _version_bundle_metrics_table_names_its_cases_unbound(root)
    bad_version_bundle_page_names_the_release_it_draws = _version_bundle_page_names_the_release_it_draws_unbound(root)
    bad_version_trend_points_are_rounds_the_ledger_agrees_with = _version_trend_points_are_rounds_the_ledger_agrees_with_unbound(root)
    bad_version_trend_cumulative_is_the_product_of_its_accepted_points = _version_trend_cumulative_is_the_product_of_its_accepted_points_unbound(root)
    bad_version_bundle_states_the_bar_its_trend_page_plots = _version_bundle_states_the_bar_its_trend_page_plots_unbound(root)
    bad_version_bundle_states_the_accuracy_its_round_recorded = _version_bundle_states_the_accuracy_its_round_recorded_unbound(root)
    bad_version_bundle_metrics_table_repeats_its_manifest_numbers = _version_bundle_metrics_table_repeats_its_manifest_numbers_unbound(root)
    bad_version_bundle_contract_is_the_one_its_round_ran = _version_bundle_contract_is_the_one_its_round_ran_unbound(root)
    bad_version_bundle_reason_is_the_reason_its_row_filed = _version_bundle_reason_is_the_reason_its_row_filed_unbound(root)
    bad_dashboard_summary_reads_the_bundle_it_names = _dashboard_summary_reads_the_bundle_it_names_unbound(root)
    bad_version_bundle_proposal_is_the_one_its_round_filed = _version_bundle_proposal_is_the_one_its_round_filed_unbound(root)
    bad_version_baseline_is_a_commit_its_candidate_builds_on = _version_baseline_is_a_commit_its_candidate_builds_on_unbound(root)
    bad_version_bundle_cases_are_the_cases_its_round_measured = _version_bundle_cases_are_the_cases_its_round_measured_unbound(root)
    bad_version_bundle_case_readings_are_the_gates_own = _version_bundle_case_readings_are_the_gates_own_unbound(root)
    bad_version_bundle_ratios_are_the_gates_own = _version_bundle_ratios_are_the_gates_own_unbound(root)
    bad_version_bundle_factor_is_the_gates_own = _version_bundle_factor_is_the_gates_own_unbound(root)
    bad_version_baseline_is_the_sha_its_gate_measured = _version_baseline_is_the_sha_its_gate_measured_unbound(root)
    bad_gate_round_count_is_its_own_round_records = _gate_round_count_is_its_own_round_records_unbound(root)
    bad_gate_accuracy_verdict_is_recomputable_from_its_own_tokens = _gate_accuracy_verdict_is_recomputable_from_its_own_tokens_unbound(root)
    bad_gate_accuracy_cases_are_the_golden_sets_own = _gate_accuracy_cases_are_the_golden_sets_own_unbound(root)
    bad_gate_embedded_accuracy_cases_are_the_archived_ones = _gate_embedded_accuracy_cases_are_the_archived_ones_unbound(root)
    bad_gate_case_ratio_is_the_quotient_beside_it = _gate_case_ratio_is_the_quotient_beside_it_unbound(root)
    bad_gate_accuracy_sidecar_names_its_own_candidate = _gate_accuracy_sidecar_names_its_own_candidate_unbound(root)
    bad_pytest_raw_summary_is_the_counts_it_records = _pytest_raw_summary_is_the_counts_it_records_unbound(root)
    bad_timing_proof_is_filed_under_the_round_it_names = _timing_proof_is_filed_under_the_round_it_names_unbound(root)
    bad_verdict_pytest_pointer_is_the_record_beside_it = _verdict_pytest_pointer_is_the_record_beside_it_unbound(root)
    bad_raw_sample_throughput_is_its_own_tokens_over_wall = _raw_sample_throughput_is_its_own_tokens_over_wall_unbound(root)
    bad_gate_ttft_is_the_middle_of_the_archived_samples = _gate_ttft_is_the_middle_of_the_archived_samples_unbound(root)
    bad_gate_out_tok_s_is_the_middle_of_the_archived_samples = _gate_out_tok_s_is_the_middle_of_the_archived_samples_unbound(root)
    bad_gate_primary_tok_s_is_the_middle_of_its_own_series = _gate_primary_tok_s_is_the_middle_of_its_own_series_unbound(root)
    bad_gate_config_is_the_rows_config = _gate_config_is_the_rows_config_unbound(root)
    bad_gate_ttft_values_are_the_archived_series = _gate_ttft_values_are_the_archived_series_unbound(root)
    bad_raw_sample_percentiles_are_ordered = _raw_sample_percentiles_are_ordered_unbound(root)
    bad_raw_sample_decode_rate_clears_its_end_to_end_rate = _raw_sample_decode_rate_clears_its_end_to_end_rate_unbound(root)
    bad_gate_ttft_values_are_the_rows_series = _gate_ttft_values_are_the_rows_series_unbound(root)
    bad_raw_sample_resource_readings_are_in_their_domain = _raw_sample_resource_readings_are_in_their_domain_unbound(root)
    bad_gate_metrics_cover_the_cases_it_was_configured_for = _gate_metrics_cover_the_cases_it_was_configured_for_unbound(root)
    bad_raw_sample_end_to_end_clears_its_first_token = _raw_sample_end_to_end_clears_its_first_token_unbound(root)
    bad_raw_sample_interval_is_recorded_exactly_when_it_has_one = _raw_sample_interval_is_recorded_exactly_when_it_has_one_unbound(root)
    bad_gate_case_measures_both_sides_the_same_number_of_times = _gate_case_measures_both_sides_the_same_number_of_times_unbound(root)
    bad_gate_measures_every_case_the_same_number_of_times = _gate_measures_every_case_the_same_number_of_times_unbound(root)
    bad_gate_throughput_is_the_rows_throughput = _gate_throughput_is_the_rows_throughput_unbound(root)
    bad_gate_duration_is_the_rows_duration = _gate_duration_is_the_rows_duration_unbound(root)
    bad_gate_accuracy_files_one_case_record_per_case_it_counts = _gate_accuracy_files_one_case_record_per_case_it_counts_unbound(root)
    bad_gate_ttft_median_is_the_rows_median = _gate_ttft_median_is_the_rows_median_unbound(root)
    bad_gate_primary_rate_is_the_rows_primary_rate = _gate_primary_rate_is_the_rows_primary_rate_unbound(root)
    bad_gate_repetition_count_is_the_rows_repetition_count = _gate_repetition_count_is_the_rows_repetition_count_unbound(root)
    bad_gate_decode_rate_is_the_rows_decode_rate = _gate_decode_rate_is_the_rows_decode_rate_unbound(root)
    bad_gate_ttft_spread_is_the_rows_spread = _gate_ttft_spread_is_the_rows_spread_unbound(root)
    bad_gate_load_average_is_a_reading_the_machine_can_have = _gate_load_average_is_a_reading_the_machine_can_have_unbound(root)
    bad_row_cannot_predate_the_gate_it_files = _row_cannot_predate_the_gate_it_files_unbound(root)
    bad_gate_cannot_finish_before_the_round_its_name_names = _gate_cannot_finish_before_the_round_its_name_names_unbound(root)
    bad_gate_artifact_names_the_rows_own_round = _gate_artifact_names_the_rows_own_round_unbound(root)
    bad_gate_series_is_one_value_per_repetition = _gate_series_is_one_value_per_repetition_unbound(root)
    bad_gate_provenance_is_a_reading_the_machine_can_have = _gate_provenance_is_a_reading_the_machine_can_have_unbound(root)
    bad_gate_pass_cannot_be_measured_on_a_dirty_tree = _gate_pass_cannot_be_measured_on_a_dirty_tree_unbound(root)
    bad_gate_baseline_worktree_is_not_the_candidate_tree = _gate_baseline_worktree_is_not_the_candidate_tree_unbound(root)
    bad_gate_candidate_repo_is_the_archive_it_is_filed_in = _gate_candidate_repo_is_the_archive_it_is_filed_in_unbound(root)
    bad_gate_candidate_branch_denotes_its_run = _gate_candidate_branch_denotes_its_run_unbound(root)
    bad_gate_samples_meet_the_floor_config_declares = _gate_samples_meet_the_floor_config_declares_unbound(root)
    bad_gate_accuracy_reports_no_invalid_tokens = _gate_accuracy_reports_no_invalid_tokens_unbound(root)
    bad_gate_consistency_rule_is_the_one_its_bar_enforces = _gate_consistency_rule_is_the_one_its_bar_enforces_unbound(root)
    bad_gate_sentinel_bounds_can_still_catch_something = _gate_sentinel_bounds_can_still_catch_something_unbound(root)
    bad_proposal_id_is_its_own_in_its_file = _proposal_id_is_its_own_in_its_file_unbound(root)
    bad_runbook_numbering_is_append_only = _runbook_numbering_is_append_only_unbound(root)
    bad_gate_accuracy_pass_begins_after_the_timing_it_judges = _gate_accuracy_pass_begins_after_the_timing_it_judges_unbound(root)
    bad_gate_rounds_balance_the_position_they_run_in = _gate_rounds_balance_the_position_they_run_in_unbound(root)
    bad_verdict_proposals_record_is_the_file_beside_it = _verdict_proposals_record_is_the_file_beside_it_unbound(root)
    bad_published_stamp_tree_is_the_tree_its_commit_carries = _published_stamp_tree_is_the_tree_its_commit_carries_unbound(root)
    bad_publish_stamp_refs_contain_the_commit_they_publish = _publish_stamp_refs_contain_the_commit_they_publish_unbound(root)
    bad_decision_landed_commit_is_a_commit_the_archive_holds = _decision_landed_commit_is_a_commit_the_archive_holds_unbound(root)
    bad_round_files_one_verdict_not_two = _round_files_one_verdict_not_two_unbound(root)
    bad_no_gate_round_files_no_measurement = _no_gate_round_files_no_measurement_unbound(root)
    bad_gate_round_files_the_measurement_it_judged = _gate_round_files_the_measurement_it_judged_unbound(root)
    bad_retries_are_numbered_from_two_without_gaps = _retries_are_numbered_from_two_without_gaps_unbound(root)
    bad_changed_files_are_repo_relative_paths = _changed_files_are_repo_relative_paths_unbound(root)
    bad_gate_flags_name_the_standard_checks = _gate_flags_name_the_standard_checks_unbound(root)
    bad_gate_round_verdict_is_the_measurement_beside_it = _gate_round_verdict_is_the_measurement_beside_it_unbound(root)
    bad_gate_round_accuracy_is_the_measurement_beside_it = _gate_round_accuracy_is_the_measurement_beside_it_unbound(root)
    bad_gate_round_measures_the_base_it_branched_from = _gate_round_measures_the_base_it_branched_from_unbound(root)
    bad_pytest_scope_file_names_its_own_round = _pytest_scope_file_names_its_own_round_unbound(root)
    bad_row_base_sha_is_the_base_its_verdict_names = _row_base_sha_is_the_base_its_verdict_names_unbound(root)
    bad_pytest_passed_is_not_below_its_own_baseline = _pytest_passed_is_not_below_its_own_baseline_unbound(root)
    bad_decision_does_not_both_approve_and_reject_a_proposal = _decision_does_not_both_approve_and_reject_a_proposal_unbound(root)
    bad_pytest_run_id_is_the_round_its_verdict_names = _pytest_run_id_is_the_round_its_verdict_names_unbound(root)
    bad_artifact_cycle_and_run_id_name_the_same_round = _artifact_cycle_and_run_id_name_the_same_round_unbound(root)
    bad_ledger_created_at_falls_inside_its_round = _ledger_created_at_falls_inside_its_round_unbound(root)
    bad_ledger_row_cites_a_receipt_from_its_own_round = _ledger_row_cites_a_receipt_from_its_own_round_unbound(root)
    bad_ledger_row_suite_matches_the_record_beside_its_receipt = _ledger_row_suite_matches_the_record_beside_its_receipt_unbound(root)
    bad_runbook_section_names_the_suite_it_measured = _runbook_section_names_the_suite_it_measured_unbound(root)
    bad_artifact_passed_matches_its_own_verdict = _artifact_passed_matches_its_own_verdict_unbound(root)
    bad_ledger_decision_names_the_receipt_kind = _ledger_decision_names_the_receipt_kind_unbound(root)
    bad_proposal_timed_claim_matches_its_own_files = _proposal_timed_claim_matches_its_own_files_unbound(root)
    bad_decision_lane_count_counts_its_filed_ids = _decision_lane_count_counts_its_filed_ids_unbound(root)
    bad_pytest_file_count_is_a_slice_the_tree_holds = _pytest_file_count_is_a_slice_the_tree_holds_unbound(root)
    bad_proposal_files_are_unique = _proposal_files_are_unique_unbound(root)
    bad_ledger_changed_files_are_unique = _ledger_changed_files_are_unique_unbound(root)
    bad_artifact_changed_files_are_unique = _artifact_changed_files_are_unique_unbound(root)
    bad_receipt_failure_reasons_are_unique = _receipt_failure_reasons_are_unique_unbound(root)
    bad_decision_filed_ids_are_unique = _decision_filed_ids_are_unique_unbound(root)
    bad_row_proposal_record_is_the_filing_of_its_own_round = _row_proposal_record_is_the_filing_of_its_own_round_unbound(root)
    bad_runbook_section_carries_prose = _runbook_section_carries_prose_unbound(root)
    bad_pytest_file_names_its_own_round = _pytest_file_names_its_own_round_unbound(root)
    bad_pytest_command_runs_pytest_or_says_it_did_not = _pytest_command_runs_pytest_or_says_it_did_not_unbound(root)
    bad_artifact_filed_ids_are_unique = _artifact_filed_ids_are_unique_unbound(root)
    bad_decision_base_sha_is_the_base_its_row_registers = _decision_base_sha_is_the_base_its_row_registers_unbound(root)
    bad_pytest_scope_file_is_outside_the_tree = _pytest_scope_file_is_outside_the_tree_unbound(root)
    bad_published_tree_is_the_tree_of_its_head = _published_tree_is_the_tree_of_its_head_unbound(root)
    bad_published_refs_contain_the_head_they_name = _published_refs_contain_the_head_they_name_unbound(root)
    bad_every_arm_is_computed_and_reported = _every_arm_is_computed_and_reported_unbound(root)
    bad_row_names_its_round_the_same_way_twice = _row_names_its_round_the_same_way_twice_unbound(root)
    bad_decision_rejections_are_filings_of_its_round = _decision_rejections_are_filings_of_its_round_unbound(root)
    bad_round_changes_only_the_files_its_proposal_declared = _round_changes_only_the_files_its_proposal_declared_unbound(root)
    bad_row_names_the_proposal_its_decision_approved = _row_names_the_proposal_its_decision_approved_unbound(root)
    bad_landed_files_are_the_files_its_proposal_filed = _landed_files_are_the_files_its_proposal_filed_unbound(root)
    bad_row_branch_denotes_its_round = _row_branch_denotes_its_round_unbound(root)
    bad_base_sha_is_a_commit_the_archive_holds = _base_sha_is_a_commit_the_archive_holds_unbound(root)
    bad_accuracy_receipt_names_artifacts_the_archive_holds = _accuracy_receipt_names_artifacts_the_archive_holds_unbound(root)
    bad_decision_base_is_the_base_its_round_was_cut_from = _decision_base_is_the_base_its_round_was_cut_from_unbound(root)
    bad_verdict_suite_is_the_record_beside_it = _verdict_suite_is_the_record_beside_it_unbound(root)
    bad_file_lists_name_each_file_once = _file_lists_name_each_file_once_unbound(root)
    bad_verdict_filed_ids_are_the_decisions_filed_ids = _verdict_filed_ids_are_the_decisions_filed_ids_unbound(root)
    bad_gate_dirs_are_rows_the_ledger_files = _gate_dirs_are_rows_the_ledger_files_unbound(root)
    bad_gate_receipts_parse_as_objects = _gate_receipts_parse_as_objects_unbound(root)
    bad_receipt_perf_index_is_the_rows = _receipt_perf_index_is_the_rows_unbound(root)
    bad_receipt_failure_reasons_are_the_rows = _receipt_failure_reasons_are_the_rows_unbound(root)
    bad_row_suite_is_the_verdict_beside_its_receipt = _row_suite_is_the_verdict_beside_its_receipt_unbound(root)
    bad_verdict_changed_files_are_the_rows = _verdict_changed_files_are_the_rows_unbound(root)
    bad_pytest_scope_names_its_own_round = _pytest_scope_names_its_own_round_unbound(root)
    bad_verdict_base_sha_is_the_rows = _verdict_base_sha_is_the_rows_unbound(root)
    bad_pytest_command_reads_the_scope_it_cites = _pytest_command_reads_the_scope_it_cites_unbound(root)
    bad_verdict_branch_is_the_rows = _verdict_branch_is_the_rows_unbound(root)
    bad_receipt_base_sha_is_the_decision_beside_it = _receipt_base_sha_is_the_decision_beside_it_unbound(root)
    bad_decision_branch_is_the_proposals_it_files = _decision_branch_is_the_proposals_it_files_unbound(root)
    bad_pytest_baseline_is_a_suite_the_archive_recorded = _pytest_baseline_is_a_suite_the_archive_recorded_unbound(root)
    bad_filing_branch_is_the_receipt_beside_it = _filing_branch_is_the_receipt_beside_it_unbound(root)
    bad_decision_branch_is_the_receipt_beside_it = _decision_branch_is_the_receipt_beside_it_unbound(root)
    bad_receipt_changed_files_are_the_rows = _receipt_changed_files_are_the_rows_unbound(root)
    bad_decision_lane_count_is_the_proposals_it_files = _decision_lane_count_is_the_proposals_it_files_unbound(root)
    bad_row_proposal_id_is_one_the_decision_filed = _row_proposal_id_is_one_the_decision_filed_unbound(root)
    bad_runbook_sections_are_numbered_once_and_in_order = _runbook_sections_are_numbered_once_and_in_order_unbound(root)
    bad_landed_files_are_files_the_row_changed = _landed_files_are_files_the_row_changed_unbound(root)
    bad_pytest_baseline_files_are_the_previous_round_suite = _pytest_baseline_files_are_the_previous_round_suite_unbound(root)
    bad_decision_files_the_proposals_the_round_wrote = _decision_files_the_proposals_the_round_wrote_unbound(root)
    bad_decision_approves_a_proposal_it_files = _decision_approves_a_proposal_it_files_unbound(root)
    bad_receipt_files_the_proposals_the_round_wrote = _receipt_files_the_proposals_the_round_wrote_unbound(root)
    bad_receipt_approves_the_proposal_its_decision_approved = _receipt_approves_the_proposal_its_decision_approved_unbound(root)
    bad_test_flag_is_the_verdict_its_own_suite_records = _test_flag_is_the_verdict_its_own_suite_records_unbound(root)
    bad_accuracy_flag_is_the_verdict_its_own_block_records = _accuracy_flag_is_the_verdict_its_own_block_records_unbound(root)
    bad_pytest_suite_size_is_the_counts_it_reports = _pytest_suite_size_is_the_counts_it_reports_unbound(root)
    bad_pytest_new_tests_are_the_growth_it_reports = _pytest_new_tests_are_the_growth_it_reports_unbound(root)
    bad_quoted_result_line_is_the_passed_count_beside_it = _quoted_result_line_is_the_passed_count_beside_it_unbound(root)
    bad_receipt_suite_size_is_the_counts_it_reports = _receipt_suite_size_is_the_counts_it_reports_unbound(root)
    bad_branch_inventory_has_code_is_the_files_it_lists = _branch_inventory_has_code_is_the_files_it_lists_unbound(root)
    bad_branch_inventory_code_files_are_among_the_files_it_lists = _branch_inventory_code_files_are_among_the_files_it_lists_unbound(root)
    bad_branch_inventory_echo_is_the_ledger_row_it_quotes = _branch_inventory_echo_is_the_ledger_row_it_quotes_unbound(root)
    bad_raw_record_is_the_run_its_filename_names = _raw_record_is_the_run_its_filename_names_unbound(root)
    bad_summary_row_is_one_run_its_columns_describe = _summary_row_is_one_run_its_columns_describe_unbound(root)
    bad_results_row_is_a_run_the_raw_archive_holds = _results_row_is_a_run_the_raw_archive_holds_unbound(root)
    bad_rejection_names_a_proposal_the_round_filed = _rejection_names_a_proposal_the_round_filed_unbound(root)
    bad_results_row_identity_is_the_run_it_summarizes = _results_row_identity_is_the_run_it_summarizes_unbound(root)
    bad_results_row_counts_are_the_numbers_its_traces_state = _results_row_counts_are_the_numbers_its_traces_state_unbound(root)
    bad_registry_digest_is_the_archive_it_pins = _registry_digest_is_the_archive_it_pins_unbound(root)
    bad_dashboard_delta_is_the_ratio_beside_it = _dashboard_delta_is_the_ratio_of_the_numbers_beside_it_unbound(root)
    bad_results_page_table_is_the_row_it_prints = _results_page_table_is_the_row_it_prints_unbound(root)
    bad_results_page_headline_is_the_row_it_names = _results_page_headline_is_the_row_it_names_unbound(root)
    bad_probe_numbers_on_the_page = _probe_numbers_on_the_page_are_the_probe_it_ran_unbound(root)
    bad_results_page_environment = _results_page_environment_is_the_probe_it_ran_unbound(root)
    bad_registry_page_summary = _registry_page_summary_is_the_census_it_reports_unbound(root)
    bad_results_page_stage_breakdown = _results_page_stage_breakdown_is_the_steps_it_summed_unbound(root)
    bad_threads_figure_plots_its_rows = _threads_figure_plots_the_rows_it_plots_unbound(root)
    bad_recommendations_cite_their_measurement = _results_recommendations_cite_the_measurement_unbound(root)
    bad_repeat_counts_are_the_runs_the_archive_holds = _repeat_counts_are_the_runs_the_archive_holds_unbound(root)
    bad_published_standard_is_the_gate = _published_standard_is_the_gate_it_enforces_unbound(root)
    bad_version_bundle_lists_only_files_it_holds = _version_bundle_lists_only_files_it_holds_unbound(root)
    bad_version_baseline_ref_is_the_prerelease = _version_baseline_ref_is_the_prerelease_unbound(root)
    bad_version_snapshot_follows_the_release_it_records = _version_snapshot_follows_the_release_it_records_unbound(root)
    bad_landed_files_are_declared_by_the_round = _landed_files_are_declared_by_the_round_unbound(root)
    bad_version_index_is_stamped_after_its_entries = _version_index_is_stamped_after_its_entries_unbound(root)
    bad_version_index_chain_is_dated_in_rank_order = _version_index_chain_is_dated_in_rank_order_unbound(root)
    bad_version_index_label_is_its_rank = _version_index_label_is_its_rank_unbound(root)
    bad_published_stamp_ids_full = _published_stamp_ids_full_unbound(root)
    bad_proposals_ids_unique = _proposals_ids_unique_unbound(root)
    bad_gate_cycle_field_identity = _gate_cycle_field_identity_unbound(root)
    bad_pytest_run_id_identity = _pytest_run_id_identity_unbound(root)
    bad_pytest_command_scope_agreement = _pytest_command_scope_agreement_unbound(root)
    bad_pytest_suite_shrink = _pytest_suite_shrink_unbound(root)
    bad_pytest_scope_file_agreement = _pytest_scope_file_agreement_unbound(root)
    bad_regenerated_artifacts = _regenerated_artifacts_unbound(root)
    bad_pytest_scope_files = _pytest_scope_files_unbound(root)
    bad_gate_round_design = _gate_round_design_unbound(root)
    bad_row_after_gate_completion = _row_after_gate_completion_unbound(root)
    bad_gate_accuracy_duration = _gate_accuracy_duration_unbound(root)
    bad_gate_argv_model = _gate_argv_model_unbound(root)
    bad_ledger_gate_model_echo = _ledger_gate_model_echo_unbound(root)
    bad_gate_golden_set = _gate_golden_set_unbound(root)
    bad_gate_commit_identity = _gate_commit_identity_unbound(root)
    bad_pytest_predicted_baseline = _pytest_predicted_baseline_unbound(root)
    bad_gate_argv_script = _gate_argv_script_unbound(root)
    bad_gate_model_identity = _gate_model_identity_unbound(root)
    bad_gate_argv_config = _gate_argv_config_unbound(root)
    bad_proposal_outcome = _proposal_outcome_word_unbound(root)

    summary = (load(root / "benchmarks/results/dashboard/dashboard.json").get("summary") or {})
    printed = summary.get("accepted")
    printed_chain = summary.get("cumulative")

    bundles = []
    for path in sorted(versions.glob("v*/manifest.json")):
        manifest = load(path)
        bundles.append((path.parent.name, manifest.get("run_id"), manifest))

    code, tree = git(root, "ls-tree", "--name-only", args.ref, "benchmarks/ledger/")
    remote = (load(git(root, "show", f"{args.ref}:benchmarks/results/dashboard/dashboard.json")[1])
              .get("summary") or {}).get("accepted")
    ahead = int(git(root, "rev-list", "--count", f"origin/main..{args.ref}")[1] or 0)
    checks = [
        (bool(entries), "benchmarks/ledger is empty"),
        (bool(e), f"benchmarks/ledger/{run_id}.json missing or unparseable"),
        (e.get("schema_version") == 1, f"{run_id}: schema_version != 1"),
        (e.get("run_id") == run_id, f"{run_id}: run_id != file name"),
        (e.get("decision") in DECISIONS, f"{run_id}: decision outside enum"),
        (not (GATES - set(g)), f"{run_id}: gates missing {sorted(GATES - set(g))}"),
        (isinstance(e.get("accuracy"), dict), f"{run_id}: accuracy block missing"),
        (printed == dirs, f"dashboard accepted={printed} != {dirs} versions/v*/ dirs"),
        (printed == accepted, f"dashboard accepted={printed} != {accepted} accepted ledger cycles"),
        (not integrity_problem, integrity_problem),
        (not bogus, f"accepted rows fail canonical accepted_cycle(): {bogus}"),
        (not bad_gates, "gate not true on an accepted row: " + "; ".join(bad_gates)),
        (not bad_test_evidence, "accepted row without a green unit-test gate: "
                                + "; ".join(bad_test_evidence)),
        (not bad_test_anchor, "accepted row's G1_tests cannot be re-derived from its "
                              "pytest.json: " + "; ".join(bad_test_anchor)),
        (not bad_index, "perf_index disagrees with the row's own metrics: "
                        + "; ".join(bad_index)),
        (not bad_accuracy, "accuracy block is not a clean sweep: "
                           + "; ".join(bad_accuracy)),
        (not bad_artifact_tlid, "gate artifact's approval receipt names a proposal "
                                "its own decision file never approved: "
                                + "; ".join(bad_artifact_tlid)),
        (not bad_decision_receipt, "decision file's own approval receipt does not "
                                   "name the proposal its approved block names: "
                                   + "; ".join(bad_decision_receipt)),
        (not bad_artifact_id, "gate artifact names a run that is not its own "
                               "directory: " + "; ".join(bad_artifact_id)),
        (not bad_suite_citation, "gate artifact cites a test suite outside its own "
                                 "run directory: " + "; ".join(bad_suite_citation)),
        (not bad_branch, "gate artifact records a branch that is not its own "
                         "run's: " + "; ".join(bad_branch)),
        (not bad_suite_counts, "gate artifact quotes suite numbers its own cited "
                               "pytest.json does not hold: "
                               + "; ".join(bad_suite_counts)),
        (not bad_record_id, "a run's suite or proposal record names a run that is "
                            "not its own directory: " + "; ".join(bad_record_id)),
        (not bad_membership, "a decision names a proposal its own proposals file "
                             "never lists: " + "; ".join(bad_membership)),
        (not bad_main_touched, "a record claims main was touched: "
                               + "; ".join(bad_main_touched)),
        (not bad_perf_arithmetic, "perf_index disagrees with its own components: "
                                   + "; ".join(bad_perf_arithmetic)),
        (not bad_gate_perf_metric, "a row claims the performance gate cleared under "
                                     "the bar: " + "; ".join(bad_gate_perf_metric)),
        (not bad_no_gate_verdict, "a no-gate artifact declares a pass: "
                                   + "; ".join(bad_no_gate_verdict)),
        (not bad_version_metric, "a version snapshot publishes a number its row does "
                                  "not support: " + "; ".join(bad_version_metric)),
        (not bad_row_suite, "a row's suite counts are not its artifact's: "
                             + "; ".join(bad_row_suite)),
        (not bad_accuracy_cases, "an accuracy block measures a case set the gate "
                                  "does not fix: " + "; ".join(bad_accuracy_cases)),
        (not bad_artifact_kind, "an artifact's kind is not the role its file "
                                 "name means: " + "; ".join(bad_artifact_kind)),
        (not bad_approval_agreement, "a verdict names a different approval than "
                                      "its own decision: " + "; ".join(bad_approval_agreement)),
        (not bad_accuracy_verdict, "an accuracy block fails beside a full sweep: "
                                    + "; ".join(bad_accuracy_verdict)),
        (not bad_perf_agreement, "a row and its artifact state different perf "
                                   "indices: " + "; ".join(bad_perf_agreement)),
        (not bad_row_kind, "a ledger row files the round as a different kind "
                            "than its artifact: " + "; ".join(bad_row_kind)),
        (not bad_row_identity, "a ledger row's run_id is not the file it lives "
                               "in: " + "; ".join(bad_row_identity)),
        (not bad_pass_agreement, "an accuracy block passes beside less than "
                                  "unanimous token agreement: "
                                  + "; ".join(bad_pass_agreement)),
        (not bad_document_cycle, "a document under a run directory names a "
                                  "different run: " + "; ".join(bad_document_cycle)),
        (not bad_case_list, "an accuracy block's cases do not add up to the "
                             "sweep it reports: " + "; ".join(bad_case_list)),
        (not bad_suite_quote, "a decision quotes a suite result the record it "
                              "cites does not report: " + "; ".join(bad_suite_quote)),
        (not bad_proof_b8, "a round quotes a B8 its own timing proof does not "
                            "hold: " + "; ".join(bad_proof_b8)),
        (not bad_branch_agreement, "a round's records name different branches: "
                                    + "; ".join(bad_branch_agreement)),
        (not bad_row_agent, "a row names a different agent than its artifact: "
                            + "; ".join(bad_row_agent)),
        (not bad_citation_scope, "an artifact cites a suite outside its own run "
                                  "directory: " + "; ".join(bad_citation_scope)),
        (not bad_accuracy_claim, "a row ticks the accuracy gate without a full "
                                 "block: " + "; ".join(bad_accuracy_claim)),
        (not bad_runbook_run, "a runbook section names a round the archive does "
                              "not record: " + "; ".join(bad_runbook_run)),
        (not bad_verdict, "a round's artifact and its ledger row state different "
                          "verdicts: " + "; ".join(bad_verdict)),
        (not bad_timed_claim, "a round's artifact and its ledger row disagree on "
                              "whether timed files moved: " + "; ".join(bad_timed_claim)),
        (not bad_record_name, "a round's record names a different round than its "
                              "directory: " + "; ".join(bad_record_name)),
        (not bad_gate_value, "a gate tick is not a boolean: "
                             + "; ".join(bad_gate_value)),
        (not bad_runbook_commit, "a runbook section credits a commit that did not "
                                 "touch its round's files: " + "; ".join(bad_runbook_commit)),
        (not bad_metric_spread, "a metrics block's count or cv does not follow from "
                                "the values it lists: " + "; ".join(bad_metric_spread)),
        (not bad_perf_ratios, "a headline perf_index does not follow from the "
                               "case ratios beside it: " + "; ".join(bad_perf_ratios)),
        (not bad_ttft_summary, "a case block's ttft summary does not follow from "
                               "the ttft values it lists: " + "; ".join(bad_ttft_summary)),
        (not bad_agreement_ratio, "a row's token_agreement is not the ratio its "
                                  "case counts give: " + "; ".join(bad_agreement_ratio)),
        (not bad_trend_chain, "a version bundle's trend chain is not the product "
                              "of the rounds it lists: " + "; ".join(bad_trend_chain)),
        (not bad_metrics_csv, "a version bundle's numbers table is not its "
                              "manifest rounded: " + "; ".join(bad_metrics_csv)),
        (not bad_runbook_counts, "a runbook section's suite counts are not its "
                                 "run's counts: " + "; ".join(bad_runbook_counts)),
        (not bad_runbook_clocks, "a runbook section's stated clock does not pass "
                                 "its own box: " + "; ".join(bad_runbook_clocks)),
        (not bad_versions_index, "a version index entry is not its own manifest's "
                                 "entry: " + "; ".join(bad_versions_index)),
        (not bad_trend_rows, "a row of the trend table is not the ledger row it "
                              "names: " + "; ".join(bad_trend_rows)),
        (not bad_board_cycles, "a cycle the board plots is not the ledger row it "
                                "names: " + "; ".join(bad_board_cycles)),
        (not bad_trend_summary, "the trend page's summary is not the archive's "
                                "numbers: " + "; ".join(bad_trend_summary)),
        (not bad_version_readme, "a version README is not its own manifest's page: "
                                 + "; ".join(bad_version_readme)),
        (not bad_gate_registry, "the gate registry does not count the ledger rows it "
                                "lists: " + "; ".join(bad_gate_registry)),
        (not bad_live_cycles, "the dashboard's live data is not the ledger row it plots: "
                               + "; ".join(bad_live_cycles)),
        (not bad_ledger_index, "the run index does not list the archive's rows in its "
                                "own order: " + "; ".join(bad_ledger_index)),
        (not bad_version_snapshot, "a version bundle does not freeze its own row: "
                                   + "; ".join(bad_version_snapshot)),
        (not bad_page_census, "the static dashboard does not headline the archive's "
                              "census: " + "; ".join(bad_page_census)),
        (not bad_board_versions, "the board's version list is not the bundles' own "
                                 "manifests: " + "; ".join(bad_board_versions)),
        (not bad_g4_invariant, "the registry's G4 invariant does not hold on the archive "
                               "it claims: " + "; ".join(bad_g4_invariant)),
        (not bad_proposals_header, "a gate proposal header is not the archive's "
                                   "row: " + "; ".join(bad_proposals_header)),
        (not bad_gate_dir_identity, "a gate round's artifacts do not name its own "
                                    "run: " + "; ".join(bad_gate_dir_identity)),
        (not bad_trend_figure, "the committed trend figure is not the archive's rows: "
                                + "; ".join(bad_trend_figure)),
        (not bad_registry_reading, "a registry entry's own reading is not its row's: "
                                    + "; ".join(bad_registry_reading)),
        (not bad_registry_table, "the registry page's table is not the registry's "
                                 "entries: " + "; ".join(bad_registry_table)),
        (not bad_runbook_sequence, "the runbook numbers its sections in a different order than it lists them: " + "; ".join(bad_runbook_sequence)),
        (not bad_scripts_define_once, "a script defines the same function more than once, so the earlier definition never runs: " + "; ".join(bad_scripts_define_once)),
        (not bad_proposal_outcome, "a proposal states an outcome the decision file does not record: " + "; ".join(bad_proposal_outcome)),
        (not bad_runbook_start_clock,
         "a runbook section's stated start is not the clock its run id names: "
         + "; ".join(bad_runbook_start_clock)),
        (not bad_gate_scope_files_exist,
         "a gate directory recorded a scope that names a file not on the tree: "
         + "; ".join(bad_gate_scope_files_exist)),
        (not bad_row_changed_files_gate_dir,
         "a ledger row names a gate directory of another run in changed_files: "
         + "; ".join(bad_row_changed_files_gate_dir)),
        (not bad_gate_config_bar,
         "a gate directory records a configuration the engine does not run: "
         + "; ".join(bad_gate_config_bar)),
        (not bad_gate_round_records,
         "a gate directory records rounds other than the ones it configured: "
         + "; ".join(bad_gate_round_records)),
        (not bad_gate_round_index,
         "a gate round states an index its own ratios do not produce: "
         + "; ".join(bad_gate_round_index)),
        (not bad_gate_verdict_reason,
         "a gate directory's verdict disagrees with its own failure reasons: "
         + "; ".join(bad_gate_verdict_reason)),
        (not bad_pytest_command_scope,
         "a pytest artifact is not commanded against the scope it names: "
         + "; ".join(bad_pytest_command_scope)),
        (not bad_gate_config_rounds,
         "a gate declares rounds other than the four its bar is sized for: "
         + "; ".join(bad_gate_config_rounds)),
        (not bad_gate_factor_is_the_product_of_its_own_ratios,
         "a gate states a factor its own case ratios do not multiply to: "
         + "; ".join(bad_gate_factor_is_the_product_of_its_own_ratios)),
        (not bad_gate_accuracy_is_the_artifact_it_carries,
         "a gate carries an accuracy block its own artifact does not record: "
         + "; ".join(bad_gate_accuracy_is_the_artifact_it_carries)),
        (not bad_gate_round_factor_is_the_product_of_its_case_ratios,
         "a gate round states a factor its own case ratios do not multiply to: "
         + "; ".join(bad_gate_round_factor_is_the_product_of_its_case_ratios)),
        (not bad_gate_baseline_is_a_commit_its_candidate_builds_on,
         "a gate divides a candidate by a baseline it does not build on: "
         + "; ".join(bad_gate_baseline_is_a_commit_its_candidate_builds_on)),
        (not bad_gate_warmup_fields,
         "a gate declares only part of its warm-up contract: "
         + "; ".join(bad_gate_warmup_fields)),
        (not bad_gate_golden_set,
         "a gate certifies a golden set the tree does not hold: "
         + "; ".join(bad_gate_golden_set)),
        (not bad_gate_commit_identity,
         "a gate certifies a different commit than it timed: "
         + "; ".join(bad_gate_commit_identity)),
        (not bad_pytest_predicted_baseline,
         "a pytest artifact predicts fewer passing tests than the baseline it quotes: "
         + "; ".join(bad_pytest_predicted_baseline)),
        (not bad_gate_argv_script,
         "a gate's recorded command names a script the repository no longer has: "
         + "; ".join(bad_gate_argv_script)),
        (not bad_gate_model_identity,
         "a gate measured two different models in one run: "
         + "; ".join(bad_gate_model_identity)),
        (not bad_ledger_gate_model_echo,
         "a ledger row names a different model than its gate measured: "
         + "; ".join(bad_ledger_gate_model_echo)),
        (not bad_gate_run_id_matches_cycle,
         "a gate record states two different rounds for one run: "
         + "; ".join(bad_gate_run_id_matches_cycle)),
        (not bad_no_gate_verdict_excludes_acceptance,
         "a round that recorded no gate is filed as accepted: "
         + "; ".join(bad_no_gate_verdict_excludes_acceptance)),
        (not bad_one_verdict_per_run,
         "a round directory holds two contradictory verdicts: "
         + "; ".join(bad_one_verdict_per_run)),
        (not bad_version_bundle_names_itself,
         "a version snapshot states a version other than its own: "
         + "; ".join(bad_version_bundle_names_itself)),
        (not bad_no_empty_round_directory,
         "a round directory the archive names holds no record: "
         + "; ".join(bad_no_empty_round_directory)),
        (not bad_version_index_names_live_bundles,
         "the version index names a bundle the archive does not have: "
         + "; ".join(bad_version_index_names_live_bundles)),
        (not bad_version_index_echoes_manifest_run,
         "a version is credited to a different round than its bundle names: "
         + "; ".join(bad_version_index_echoes_manifest_run)),
        (not bad_version_bundle_is_an_accepted_round,
         "a version snapshot is cut from a round that is not accepted: "
         + "; ".join(bad_version_bundle_is_an_accepted_round)),
        (not bad_version_index_echoes_manifest_factor,
         "the version index quotes a factor its bundle did not measure: "
         + "; ".join(bad_version_index_echoes_manifest_factor)),
        (not bad_version_index_latest_is_the_newest,
         "the version index's latest is not the newest version it lists: "
         + "; ".join(bad_version_index_latest_is_the_newest)),
        (not bad_version_index_cumulative_is_the_product,
         "a version's cumulative factor is not the product of the factors before it: "
         + "; ".join(bad_version_index_cumulative_is_the_product)),
        (not bad_dashboard_versions_echo_the_index,
         "the dashboard's version table does not echo the version index: "
         + "; ".join(bad_dashboard_versions_echo_the_index)),
        (not bad_dashboard_summary_names_the_latest_release,
         "the dashboard headline does not name the newest release in the index: "
         + "; ".join(bad_dashboard_summary_names_the_latest_release)),
        (not bad_gate_registry_totals_its_entries,
         "the gate registry's totals do not equal the entries it lists: "
         + "; ".join(bad_gate_registry_totals_its_entries)),
        (not bad_ledger_index_covers_the_ledger,
         "the dashboard's cycle index and the ledger disagree about which cycles exist: "
         + "; ".join(bad_ledger_index_covers_the_ledger)),
        (not bad_dashboard_cycles_echo_the_ledger,
         "a point on the dashboard's trend series disagrees with the ledger row it names: "
         + "; ".join(bad_dashboard_cycles_echo_the_ledger)),
        (not bad_gate_registry_summary_matches_its_status_table,
         "the gate registry's summary and its status table state different counts: "
         + "; ".join(bad_gate_registry_summary_matches_its_status_table)),
        (not bad_version_index_echoes_the_row_timestamp,
         "a version is dated differently in the index than in its ledger row: "
         + "; ".join(bad_version_index_echoes_the_row_timestamp)),
        (not bad_version_candidate_sha_is_the_measured_commit,
         "a version's published commit is not the commit its round measured: "
         + "; ".join(bad_version_candidate_sha_is_the_measured_commit)),
        (not bad_dashboard_cumulative_is_the_product_of_its_chain,
         "the trend board's running product is not the product of its own points: "
         + "; ".join(bad_dashboard_cumulative_is_the_product_of_its_chain)),
        (not bad_dashboard_point_sequence_is_numbered_and_unique,
         "the trend board's points are not one numbered pass over distinct cycles: "
         + "; ".join(bad_dashboard_point_sequence_is_numbered_and_unique)),
        (not bad_regenerated_boards_are_stamped_after_the_rows_they_summarize,
         "a regenerated board is stamped before the ledger row it summarizes: "
         + "; ".join(bad_regenerated_boards_are_stamped_after_the_rows_they_summarize)),
        (not bad_publish_stamps_declare_their_contract_and_refs,
         "a publish stamp does not declare a contract a reader implements or a full ref: "
         + "; ".join(bad_publish_stamps_declare_their_contract_and_refs)),
        (not bad_runbook_headings_are_distinct_and_in_order,
         "the runbook numbers a section twice or out of order: "
         + "; ".join(bad_runbook_headings_are_distinct_and_in_order)),
        (not bad_trend_page_figures_resolve,
         "the trend page links a figure that is not on disk: "
         + "; ".join(bad_trend_page_figures_resolve)),
        (not bad_runbook_sections_name_a_filed_cycle,
         "a runbook section names a cycle with no ledger row: "
         + "; ".join(bad_runbook_sections_name_a_filed_cycle)),
        (not bad_round_restates_the_suite_its_artifact_records,
         "a round states suite counts its own report does not record: "
         + "; ".join(bad_round_restates_the_suite_its_artifact_records)),
        (not bad_version_trend_page_ends_at_the_release_it_records,
         "a bundle's trend page does not end at the release it records: "
         + "; ".join(bad_version_trend_page_ends_at_the_release_it_records)),
        (not bad_version_bundle_metrics_table_names_its_cases,
         "a bundle's metrics table does not carry the cases its manifest names: "
         + "; ".join(bad_version_bundle_metrics_table_names_its_cases)),
        (not bad_version_bundle_page_names_the_release_it_draws,
         "a bundle's page does not name the release it was drawn for: "
         + "; ".join(bad_version_bundle_page_names_the_release_it_draws)),
        (not bad_version_trend_points_are_rounds_the_ledger_agrees_with,
         "a bundle plots a point its ledger row does not agree with: "
         + "; ".join(bad_version_trend_points_are_rounds_the_ledger_agrees_with)),
        (not bad_version_trend_cumulative_is_the_product_of_its_accepted_points,
         "a bundle prints a cumulative no sequence of its own points reaches: "
         + "; ".join(bad_version_trend_cumulative_is_the_product_of_its_accepted_points)),
        (not bad_version_bundle_states_the_bar_its_trend_page_plots,
         "a bundle does not state the bar its own page draws: "
         + "; ".join(bad_version_bundle_states_the_bar_its_trend_page_plots)),
        (not bad_version_bundle_states_the_accuracy_its_round_recorded,
         "a bundle advertises an accuracy its own row did not count: "
         + "; ".join(bad_version_bundle_states_the_accuracy_its_round_recorded)),
        (not bad_version_bundle_metrics_table_repeats_its_manifest_numbers,
         "a bundle's metrics table prints a number its manifest does not hold: "
         + "; ".join(bad_version_bundle_metrics_table_repeats_its_manifest_numbers)),
        (not bad_version_bundle_contract_is_the_one_its_round_ran,
         "a bundle measures under a contract its own round did not run: "
         + "; ".join(bad_version_bundle_contract_is_the_one_its_round_ran)),
        (not bad_version_bundle_reason_is_the_reason_its_row_filed,
         "a bundle states a reason its own row never filed: "
         + "; ".join(bad_version_bundle_reason_is_the_reason_its_row_filed)),
        (not bad_dashboard_summary_reads_the_bundle_it_names,
         "the board prints a headline its own latest bundle does not hold: "
         + "; ".join(bad_dashboard_summary_reads_the_bundle_it_names)),
        (not bad_version_bundle_proposal_is_the_one_its_round_filed,
         "a bundle names a proposal its own row never filed: "
         + "; ".join(bad_version_bundle_proposal_is_the_one_its_round_filed)),
        (not bad_version_baseline_is_a_commit_its_candidate_builds_on,
         "a bundle divides a candidate by a baseline it does not build on: "
         + "; ".join(bad_version_baseline_is_a_commit_its_candidate_builds_on)),
        (not bad_version_bundle_cases_are_the_cases_its_round_measured,
         "a bundle reports cases its own round did not measure: "
         + "; ".join(bad_version_bundle_cases_are_the_cases_its_round_measured)),
        (not bad_version_bundle_case_readings_are_the_gates_own,
         "a bundle states a case reading its own gate did not record: "
         + "; ".join(bad_version_bundle_case_readings_are_the_gates_own)),
        (not bad_version_bundle_ratios_are_the_gates_own,
         "a bundle states a case ratio its own gate did not record: "
         + "; ".join(bad_version_bundle_ratios_are_the_gates_own)),
        (not bad_version_bundle_factor_is_the_gates_own,
         "a bundle states a factor its own gate did not compute: "
         + "; ".join(bad_version_bundle_factor_is_the_gates_own)),
        (not bad_version_baseline_is_the_sha_its_gate_measured,
         "a bundle states a baseline its own gate did not measure against: "
         + "; ".join(bad_version_baseline_is_the_sha_its_gate_measured)),
        (not bad_gate_round_count_is_its_own_round_records,
         "a gate archives a different number of rounds than it declares: "
         + "; ".join(bad_gate_round_count_is_its_own_round_records)),
        (not bad_gate_accuracy_verdict_is_recomputable_from_its_own_tokens,
         "an accuracy artifact's verdict is not what its own tokens produce: "
         + "; ".join(bad_gate_accuracy_verdict_is_recomputable_from_its_own_tokens)),
        (not bad_gate_accuracy_cases_are_the_golden_sets_own,
         "an accuracy artifact scores cases the golden set does not hold: "
         + "; ".join(bad_gate_accuracy_cases_are_the_golden_sets_own)),
        (not bad_gate_embedded_accuracy_cases_are_the_archived_ones,
         "a gate embeds accuracy cases its own run did not archive: "
         + "; ".join(bad_gate_embedded_accuracy_cases_are_the_archived_ones)),
        (not bad_gate_case_ratio_is_the_quotient_beside_it,
         "a gate states a case ratio its own readings do not produce: "
         + "; ".join(bad_gate_case_ratio_is_the_quotient_beside_it)),
        (not bad_gate_accuracy_sidecar_names_its_own_candidate,
         "a gate's archived accuracy run names a different tree than the gate timed: "
         + "; ".join(bad_gate_accuracy_sidecar_names_its_own_candidate)),
        (not bad_pytest_raw_summary_is_the_counts_it_records,
         "a pytest record quotes a summary its own counts do not produce: "
         + "; ".join(bad_pytest_raw_summary_is_the_counts_it_records)),
        (not bad_timing_proof_is_filed_under_the_round_it_names,
         "a timing proof names a round other than the one it is filed under: "
         + "; ".join(bad_timing_proof_is_filed_under_the_round_it_names)),
        (not bad_verdict_pytest_pointer_is_the_record_beside_it,
         "a verdict points at pytest evidence that is not the record beside it: "
         + "; ".join(bad_verdict_pytest_pointer_is_the_record_beside_it)),
        (not bad_raw_sample_throughput_is_its_own_tokens_over_wall,
         "a raw sample states a throughput or latency its own fields do not produce: "
         + "; ".join(bad_raw_sample_throughput_is_its_own_tokens_over_wall)),
        (not bad_gate_ttft_is_the_middle_of_the_archived_samples,
         "a gate's published ttft is not the middle of the samples it archived: "
         + "; ".join(bad_gate_ttft_is_the_middle_of_the_archived_samples)),
        (not bad_gate_out_tok_s_is_the_middle_of_the_archived_samples,
         "a gate's published sample throughput is not the middle of the samples it archived: "
         + "; ".join(bad_gate_out_tok_s_is_the_middle_of_the_archived_samples)),
        (not bad_gate_primary_tok_s_is_the_middle_of_its_own_series,
         "a gate's headline throughput is not the middle of the series it prints: "
         + "; ".join(bad_gate_primary_tok_s_is_the_middle_of_its_own_series)),
        (not bad_gate_config_is_the_rows_config,
         "a gate's config is not the config its ledger row files: "
         + "; ".join(bad_gate_config_is_the_rows_config)),
        (not bad_gate_ttft_values_are_the_archived_series,
         "a gate's ttft series is not the series it archived: "
         + "; ".join(bad_gate_ttft_values_are_the_archived_series)),
        (not bad_raw_sample_percentiles_are_ordered,
         "a raw sample's 99th percentile is below its own median: "
         + "; ".join(bad_raw_sample_percentiles_are_ordered)),
        (not bad_raw_sample_decode_rate_clears_its_end_to_end_rate,
         "a raw sample's decode rate is below its end-to-end rate: "
         + "; ".join(bad_raw_sample_decode_rate_clears_its_end_to_end_rate)),
        (not bad_gate_ttft_values_are_the_rows_series,
         "a gate's ttft series is not the series its ledger row files: "
         + "; ".join(bad_gate_ttft_values_are_the_rows_series)),
        (not bad_raw_sample_resource_readings_are_in_their_domain,
         "a raw sample's resource reading is outside its own domain: "
         + "; ".join(bad_raw_sample_resource_readings_are_in_their_domain)),
        (not bad_gate_metrics_cover_the_cases_it_was_configured_for,
         "a gate's measured cases are not the cases it configured: "
         + "; ".join(bad_gate_metrics_cover_the_cases_it_was_configured_for)),
        (not bad_raw_sample_end_to_end_clears_its_first_token,
         "a raw sample finishes before its own first token: "
         + "; ".join(bad_raw_sample_end_to_end_clears_its_first_token)),
        (not bad_raw_sample_interval_is_recorded_exactly_when_it_has_one,
         "a raw sample files a per-token interval it cannot have measured: "
         + "; ".join(bad_raw_sample_interval_is_recorded_exactly_when_it_has_one)),
        (not bad_gate_case_measures_both_sides_the_same_number_of_times,
         "a gate summarizes its two sides over different populations: "
         + "; ".join(bad_gate_case_measures_both_sides_the_same_number_of_times)),
        (not bad_gate_measures_every_case_the_same_number_of_times,
         "a gate summarizes its cases over unequal populations: "
         + "; ".join(bad_gate_measures_every_case_the_same_number_of_times)),
        (not bad_gate_throughput_is_the_rows_throughput,
         "a gate's throughput is not the throughput its ledger row files: "
         + "; ".join(bad_gate_throughput_is_the_rows_throughput)),
        (not bad_gate_duration_is_the_rows_duration,
         "a gate's duration is not the duration its ledger row files: "
         + "; ".join(bad_gate_duration_is_the_rows_duration)),
        (not bad_gate_accuracy_files_one_case_record_per_case_it_counts,
         "a gate counts an accuracy case it files no record for: "
         + "; ".join(bad_gate_accuracy_files_one_case_record_per_case_it_counts)),
        (not bad_gate_ttft_median_is_the_rows_median,
         "a gate's median first-token wait is not the median its ledger row files: "
         + "; ".join(bad_gate_ttft_median_is_the_rows_median)),
        (not bad_gate_primary_rate_is_the_rows_primary_rate,
         "a gate's primary throughput is not the throughput its ledger row files: "
         + "; ".join(bad_gate_primary_rate_is_the_rows_primary_rate)),
        (not bad_gate_repetition_count_is_the_rows_repetition_count,
         "a gate's repetition count is not the count its ledger row files: "
         + "; ".join(bad_gate_repetition_count_is_the_rows_repetition_count)),
        (not bad_gate_decode_rate_is_the_rows_decode_rate,
         "a gate's decode rate is not the rate its ledger row files: "
         + "; ".join(bad_gate_decode_rate_is_the_rows_decode_rate)),
        (not bad_gate_ttft_spread_is_the_rows_spread,
         "a gate's first-token spread is not the spread its ledger row files: "
         + "; ".join(bad_gate_ttft_spread_is_the_rows_spread)),
        (not bad_gate_load_average_is_a_reading_the_machine_can_have,
         "a gate files a load average the machine cannot have reported: "
         + "; ".join(bad_gate_load_average_is_a_reading_the_machine_can_have)),
        (not bad_row_cannot_predate_the_gate_it_files,
         "a ledger row is stamped before the gate it files: "
         + "; ".join(bad_row_cannot_predate_the_gate_it_files)),
        (not bad_gate_cannot_finish_before_the_round_its_name_names,
         "a gate finished before the round its directory names started: "
         + "; ".join(bad_gate_cannot_finish_before_the_round_its_name_names)),
        (not bad_gate_artifact_names_the_rows_own_round,
         "a ledger row cites evidence filed under another round: "
         + "; ".join(bad_gate_artifact_names_the_rows_own_round)),
        (not bad_gate_series_is_one_value_per_repetition,
         "a gate prints a first-token series of a different length than the "
         "repetitions it states: "
         + "; ".join(bad_gate_series_is_one_value_per_repetition)),
        (not bad_gate_provenance_is_a_reading_the_machine_can_have,
         "a gate files a provenance reading a machine cannot have: "
         + "; ".join(bad_gate_provenance_is_a_reading_the_machine_can_have)),
        (not bad_gate_pass_cannot_be_measured_on_a_dirty_tree,
         "a gate certifies a pass over a dirty candidate worktree: "
         + "; ".join(bad_gate_pass_cannot_be_measured_on_a_dirty_tree)),
        (not bad_gate_baseline_worktree_is_not_the_candidate_tree,
         "a gate runs its baseline inside the candidate tree: "
         + "; ".join(bad_gate_baseline_worktree_is_not_the_candidate_tree)),
        (not bad_gate_candidate_repo_is_the_archive_it_is_filed_in,
         "a gate names a candidate repo that is not this archive: "
         + "; ".join(bad_gate_candidate_repo_is_the_archive_it_is_filed_in)),
        (not bad_gate_candidate_branch_denotes_its_run,
         "a gate measured a branch that does not denote its own round: "
         + "; ".join(bad_gate_candidate_branch_denotes_its_run)),
        (not bad_gate_samples_meet_the_floor_config_declares,
         "a gate archives fewer samples than the floor its own config declares: "
         + "; ".join(bad_gate_samples_meet_the_floor_config_declares)),
        (not bad_gate_accuracy_reports_no_invalid_tokens,
         "an accuracy block lists token ids outside the vocabulary it certifies: "
         + "; ".join(bad_gate_accuracy_reports_no_invalid_tokens)),
        (not bad_gate_consistency_rule_is_the_one_its_bar_enforces,
         "a gate declares a consistency rule its own bar does not hold: "
         + "; ".join(bad_gate_consistency_rule_is_the_one_its_bar_enforces)),
        (not bad_gate_sentinel_bounds_can_still_catch_something,
         "a gate declares sentinel bounds that cannot catch anything: "
         + "; ".join(bad_gate_sentinel_bounds_can_still_catch_something)),
        (not bad_proposal_id_is_its_own_in_its_file,
         "two proposals in one record answer to the same id: "
         + "; ".join(bad_proposal_id_is_its_own_in_its_file)),
        (not bad_runbook_numbering_is_append_only,
         "the runbook's numbering was rewritten rather than appended: "
         + "; ".join(bad_runbook_numbering_is_append_only)),
        (not bad_gate_accuracy_pass_begins_after_the_timing_it_judges,
         "a gate's accuracy pass began before the timing it judges: "
         + "; ".join(bad_gate_accuracy_pass_begins_after_the_timing_it_judges)),
        (not bad_gate_rounds_balance_the_position_they_run_in,
         "a gate's rounds do not balance the position they run in: "
         + "; ".join(bad_gate_rounds_balance_the_position_they_run_in)),
        (not bad_verdict_proposals_record_is_the_file_beside_it,
         "a verdict's proposal record is not the filing beside it: "
         + "; ".join(bad_verdict_proposals_record_is_the_file_beside_it)),
        (not bad_published_stamp_tree_is_the_tree_its_commit_carries,
         "a publish stamp's tree is not the tree its commit carries: "
         + "; ".join(bad_published_stamp_tree_is_the_tree_its_commit_carries)),
        (not bad_publish_stamp_refs_contain_the_commit_they_publish,
         "a publish stamp names a ref that does not contain its commit: "
         + "; ".join(bad_publish_stamp_refs_contain_the_commit_they_publish)),
        (not bad_decision_landed_commit_is_a_commit_the_archive_holds,
         "a decision's landed commit is not a commit the archive holds: "
         + "; ".join(bad_decision_landed_commit_is_a_commit_the_archive_holds)),
        (not bad_round_files_one_verdict_not_two,
         "a round files two verdicts: "
         + "; ".join(bad_round_files_one_verdict_not_two)),
        (not bad_no_gate_round_files_no_measurement,
         "a round that claims no gate carries a measurement: "
         + "; ".join(bad_no_gate_round_files_no_measurement)),
        (not bad_gate_round_files_the_measurement_it_judged,
         "a gate round files no measurement: "
         + "; ".join(bad_gate_round_files_the_measurement_it_judged)),
        (not bad_retries_are_numbered_from_two_without_gaps,
         "a run's retries are not numbered from two without gaps: "
         + "; ".join(bad_retries_are_numbered_from_two_without_gaps)),
        (not bad_changed_files_are_repo_relative_paths,
         "a row's changed_files is not a set of repo-relative paths: "
         + "; ".join(bad_changed_files_are_repo_relative_paths)),
        (not bad_gate_flags_name_the_standard_checks,
         "a row's gates is not the standard seven checks: "
         + "; ".join(bad_gate_flags_name_the_standard_checks)),
        (not bad_gate_round_verdict_is_the_measurement_beside_it,
         "a gate round's verdict is not the measurement beside it: "
         + "; ".join(bad_gate_round_verdict_is_the_measurement_beside_it)),
        (not bad_gate_round_accuracy_is_the_measurement_beside_it,
         "a gate round's accuracy is not the measurement beside it: "
         + "; ".join(bad_gate_round_accuracy_is_the_measurement_beside_it)),
        (not bad_gate_round_measures_the_base_it_branched_from,
         "a gate round does not measure the base it branched from: "
         + "; ".join(bad_gate_round_measures_the_base_it_branched_from)),
        (not bad_pytest_scope_file_names_its_own_round,
         "a pytest scope file does not belong to the round that ran it: "
         + "; ".join(bad_pytest_scope_file_names_its_own_round)),
        (not bad_row_base_sha_is_the_base_its_verdict_names,
         "a row's base_sha is not the base its verdict names: "
         + "; ".join(bad_row_base_sha_is_the_base_its_verdict_names)),
        (not bad_pytest_passed_is_not_below_its_own_baseline,
         "a pytest record passes fewer tests than its own baseline: "
         + "; ".join(bad_pytest_passed_is_not_below_its_own_baseline)),
        (not bad_decision_does_not_both_approve_and_reject_a_proposal,
         "a decision both approves and rejects one proposal: "
         + "; ".join(bad_decision_does_not_both_approve_and_reject_a_proposal)),
        (not bad_pytest_run_id_is_the_round_its_verdict_names,
         "a pytest record names a different round than its verdict: "
         + "; ".join(bad_pytest_run_id_is_the_round_its_verdict_names)),
        (not bad_artifact_cycle_and_run_id_name_the_same_round,
         "an artifact names itself as two different rounds: "
         + "; ".join(bad_artifact_cycle_and_run_id_name_the_same_round)),
        (not bad_ledger_created_at_falls_inside_its_round,
         "a ledger row is stamped outside the window its round id opens: "
         + "; ".join(bad_ledger_created_at_falls_inside_its_round)),
        (not bad_ledger_row_cites_a_receipt_from_its_own_round,
         "a ledger row cites another round's receipt: "
         + "; ".join(bad_ledger_row_cites_a_receipt_from_its_own_round)),
        (not bad_ledger_row_suite_matches_the_record_beside_its_receipt,
         "a ledger row's suite counts differ from the record beside its receipt: "
         + "; ".join(bad_ledger_row_suite_matches_the_record_beside_its_receipt)),
        (not bad_runbook_section_names_the_suite_it_measured,
         "a runbook section states a slice size its run did not measure: "
         + "; ".join(bad_runbook_section_names_the_suite_it_measured)),
        (not bad_artifact_passed_matches_its_own_verdict,
         "an artifact's passed flag contradicts its own verdict: "
         + "; ".join(bad_artifact_passed_matches_its_own_verdict)),
        (not bad_ledger_decision_names_the_receipt_kind,
         "a ledger row's outcome does not match the receipt it cites: "
         + "; ".join(bad_ledger_decision_names_the_receipt_kind)),
        (not bad_proposal_timed_claim_matches_its_own_files,
         "a proposal's timed-path flag contradicts the files it lists: "
         + "; ".join(bad_proposal_timed_claim_matches_its_own_files)),
        (not bad_decision_lane_count_counts_its_filed_ids,
         "a decision's lane count does not count the ids it filed: "
         + "; ".join(bad_decision_lane_count_counts_its_filed_ids)),
        (not bad_pytest_file_count_is_a_slice_the_tree_holds,
         "a pytest record claims a slice larger than the tree: "
         + "; ".join(bad_pytest_file_count_is_a_slice_the_tree_holds)),
        (not bad_proposal_files_are_unique,
         "a proposal lists the same file more than once: "
         + "; ".join(bad_proposal_files_are_unique)),
        (not bad_ledger_changed_files_are_unique,
         "a ledger row lists the same changed file more than once: "
         + "; ".join(bad_ledger_changed_files_are_unique)),
        (not bad_artifact_changed_files_are_unique,
         "a gate receipt lists the same changed file more than once: "
         + "; ".join(bad_artifact_changed_files_are_unique)),
        (not bad_receipt_failure_reasons_are_unique,
         "a gate receipt states the same failure reason more than once: "
         + "; ".join(bad_receipt_failure_reasons_are_unique)),
        (not bad_decision_filed_ids_are_unique,
         "a decision files the same proposal id more than once: "
         + "; ".join(bad_decision_filed_ids_are_unique)),
        (not bad_row_proposal_record_is_the_filing_of_its_own_round,
         "a row's proposal record is not the filing of its own round: "
         + "; ".join(bad_row_proposal_record_is_the_filing_of_its_own_round)),
        (not bad_runbook_section_carries_prose,
         "a runbook section is opened with no prose under it: "
         + "; ".join(bad_runbook_section_carries_prose)),
        (not bad_pytest_file_names_its_own_round,
         "a gate receipt names a round it does not sit in: "
         + "; ".join(bad_pytest_file_names_its_own_round)),
        (not bad_pytest_command_runs_pytest_or_says_it_did_not,
         "a gate receipt records a command that is neither a pytest run nor a not-run note: "
         + "; ".join(bad_pytest_command_runs_pytest_or_says_it_did_not)),
        (not bad_artifact_filed_ids_are_unique,
         "a verdict files the same proposal id more than once: "
         + "; ".join(bad_artifact_filed_ids_are_unique)),
        (not bad_decision_base_sha_is_the_base_its_row_registers,
         "a decision names a base its ledger row does not register: "
         + "; ".join(bad_decision_base_sha_is_the_base_its_row_registers)),
        (not bad_pytest_scope_file_is_outside_the_tree,
         "a gate receipt's scope list lives inside the tree: "
         + "; ".join(bad_pytest_scope_file_is_outside_the_tree)),
        (not bad_published_tree_is_the_tree_of_its_head,
         "a publish receipt's tree is not the tree of its head: "
         + "; ".join(bad_published_tree_is_the_tree_of_its_head)),
        (not bad_published_refs_contain_the_head_they_name,
         "a publish receipt names a ref that does not contain its head: "
         + "; ".join(bad_published_refs_contain_the_head_they_name)),
        (not bad_every_arm_is_computed_and_reported,
         "an arm is defined but not measured, or measured but not reported: "
         + "; ".join(bad_every_arm_is_computed_and_reported)),
        (not bad_row_names_its_round_the_same_way_twice,
         "a ledger row names two different rounds: "
         + "; ".join(bad_row_names_its_round_the_same_way_twice)),
        (not bad_decision_rejections_are_filings_of_its_round,
         "a decision rejects a proposal its round never filed: "
         + "; ".join(bad_decision_rejections_are_filings_of_its_round)),
        (not bad_round_changes_only_the_files_its_proposal_declared,
         "a round changed a file its approved proposal never declared: "
         + "; ".join(bad_round_changes_only_the_files_its_proposal_declared)),
        (not bad_row_names_the_proposal_its_decision_approved,
         "a row names a proposal its decision did not approve: "
         + "; ".join(bad_row_names_the_proposal_its_decision_approved)),
        (not bad_landed_files_are_the_files_its_proposal_filed,
         "an approval lands files its proposal never filed: "
         + "; ".join(bad_landed_files_are_the_files_its_proposal_filed)),
        (not bad_row_branch_denotes_its_round,
         "a row's branch denotes no commit of its round: "
         + "; ".join(bad_row_branch_denotes_its_round)),
        (not bad_base_sha_is_a_commit_the_archive_holds,
         "a round's base_sha is not a commit the archive holds: "
         + "; ".join(bad_base_sha_is_a_commit_the_archive_holds)),
        (not bad_accuracy_receipt_names_artifacts_the_archive_holds,
         "a round's accuracy receipt names an artifact the archive does not hold: "
         + "; ".join(bad_accuracy_receipt_names_artifacts_the_archive_holds)),
        (not bad_decision_base_is_the_base_its_round_was_cut_from,
         "a decision's base is not the base its round was cut from: "
         + "; ".join(bad_decision_base_is_the_base_its_round_was_cut_from)),
        (not bad_verdict_suite_is_the_record_beside_it,
         "a verdict's suite is not the report beside it: "
         + "; ".join(bad_verdict_suite_is_the_record_beside_it)),
        (not bad_file_lists_name_each_file_once,
         "a file list names the same file twice: "
         + "; ".join(bad_file_lists_name_each_file_once)),
        (not bad_verdict_filed_ids_are_the_decisions_filed_ids,
         "a verdict files ids its decision does not: "
         + "; ".join(bad_verdict_filed_ids_are_the_decisions_filed_ids)),
        (not bad_gate_dirs_are_rows_the_ledger_files,
         "a gate directory holds a run the ledger does not file: "
         + "; ".join(bad_gate_dirs_are_rows_the_ledger_files)),
        (not bad_gate_receipts_parse_as_objects,
         "a gate receipt does not read as an object: "
         + "; ".join(bad_gate_receipts_parse_as_objects)),
        (not bad_receipt_perf_index_is_the_rows,
         "a receipt files a perf_index its row does not: "
         + "; ".join(bad_receipt_perf_index_is_the_rows)),
        (not bad_receipt_failure_reasons_are_the_rows,
         "a receipt files failure reasons its row does not: "
         + "; ".join(bad_receipt_failure_reasons_are_the_rows)),
        (not bad_row_suite_is_the_verdict_beside_its_receipt,
         "a row files suite counts its verdict does not: "
         + "; ".join(bad_row_suite_is_the_verdict_beside_its_receipt)),
        (not bad_verdict_changed_files_are_the_rows,
         "a verdict declares changed files its row does not: "
         + "; ".join(bad_verdict_changed_files_are_the_rows)),
        (not bad_pytest_scope_names_its_own_round,
         "a pytest report cites another round's scope: "
         + "; ".join(bad_pytest_scope_names_its_own_round)),
        (not bad_verdict_base_sha_is_the_rows,
         "a round states two base commits: "
         + "; ".join(bad_verdict_base_sha_is_the_rows)),
        (not bad_pytest_command_reads_the_scope_it_cites,
         "a pytest report's command does not read the scope it cites: "
         + "; ".join(bad_pytest_command_reads_the_scope_it_cites)),
        (not bad_verdict_branch_is_the_rows,
         "a round states two branches: "
         + "; ".join(bad_verdict_branch_is_the_rows)),
        (not bad_receipt_base_sha_is_the_decision_beside_it,
         "a receipt and the decision beside it start from two bases: "
         + "; ".join(bad_receipt_base_sha_is_the_decision_beside_it)),
        (not bad_decision_branch_is_the_proposals_it_files,
         "a decision names a branch its own filing does not: "
         + "; ".join(bad_decision_branch_is_the_proposals_it_files)),
        (not bad_pytest_baseline_is_a_suite_the_archive_recorded,
         "a round starts from a suite no earlier round recorded: "
         + "; ".join(bad_pytest_baseline_is_a_suite_the_archive_recorded)),
        (not bad_filing_branch_is_the_receipt_beside_it,
         "a filing names a branch its receipt does not: "
         + "; ".join(bad_filing_branch_is_the_receipt_beside_it)),
        (not bad_decision_branch_is_the_receipt_beside_it,
         "a decision names a branch its receipt does not: "
         + "; ".join(bad_decision_branch_is_the_receipt_beside_it)),
        (not bad_receipt_changed_files_are_the_rows,
         "a receipt and its row describe two diffs: "
         + "; ".join(bad_receipt_changed_files_are_the_rows)),
        (not bad_decision_lane_count_is_the_proposals_it_files,
         "a decision states a lane count its filing does not: "
         + "; ".join(bad_decision_lane_count_is_the_proposals_it_files)),
        (not bad_row_proposal_id_is_one_the_decision_filed,
         "a row credits a proposal its decision never filed: "
         + "; ".join(bad_row_proposal_id_is_one_the_decision_filed)),
        (not bad_runbook_sections_are_numbered_once_and_in_order,
         "the runbook numbers its sections twice or out of order: "
         + "; ".join(bad_runbook_sections_are_numbered_once_and_in_order)),
        (not bad_landed_files_are_files_the_row_changed,
         "an approval credits a file its row does not change: "
         + "; ".join(bad_landed_files_are_files_the_row_changed)),
        (not bad_pytest_baseline_files_are_the_previous_round_suite,
         "a round starts from a scope size the round before it did not run: "
         + "; ".join(bad_pytest_baseline_files_are_the_previous_round_suite)),
        (not bad_decision_files_the_proposals_the_round_wrote,
         "a decision files proposals the round did not write: "
         + "; ".join(bad_decision_files_the_proposals_the_round_wrote)),
        (not bad_decision_approves_a_proposal_it_files,
         "a decision approves a proposal it does not file: "
         + "; ".join(bad_decision_approves_a_proposal_it_files)),
        (not bad_receipt_files_the_proposals_the_round_wrote,
         "a receipt files proposals the round did not write: "
         + "; ".join(bad_receipt_files_the_proposals_the_round_wrote)),
        (not bad_receipt_approves_the_proposal_its_decision_approved,
         "a receipt approves a proposal its decision did not: "
         + "; ".join(bad_receipt_approves_the_proposal_its_decision_approved)),
        (not bad_test_flag_is_the_verdict_its_own_suite_records,
         "a row's test square is not the verdict its suite records: "
         + "; ".join(bad_test_flag_is_the_verdict_its_own_suite_records)),
        (not bad_accuracy_flag_is_the_verdict_its_own_block_records,
         "a row's accuracy square is not the verdict its block records: "
         + "; ".join(bad_accuracy_flag_is_the_verdict_its_own_block_records)),
        (not bad_pytest_suite_size_is_the_counts_it_reports,
         "a pytest record's suite size is not the counts it reports: "
         + "; ".join(bad_pytest_suite_size_is_the_counts_it_reports)),
        (not bad_pytest_new_tests_are_the_growth_it_reports,
         "a pytest record's new-test count is not the growth it reports: "
         + "; ".join(bad_pytest_new_tests_are_the_growth_it_reports)),
        (not bad_quoted_result_line_is_the_passed_count_beside_it,
         "a receipt's quoted result line is not the passed count it files: "
         + "; ".join(bad_quoted_result_line_is_the_passed_count_beside_it)),
        (not bad_receipt_suite_size_is_the_counts_it_reports,
         "a receipt's suite size is not the counts its own block reports: "
         + "; ".join(bad_receipt_suite_size_is_the_counts_it_reports)),
        (not bad_branch_inventory_has_code_is_the_files_it_lists,
         "a branch inventory's has-code flag is not the code files it lists: "
         + "; ".join(bad_branch_inventory_has_code_is_the_files_it_lists)),
        (not bad_branch_inventory_code_files_are_among_the_files_it_lists,
         "a branch inventory names code files its commits never touch: "
         + "; ".join(bad_branch_inventory_code_files_are_among_the_files_it_lists)),
        (not bad_branch_inventory_echo_is_the_ledger_row_it_quotes,
         "a branch inventory quotes a ledger row it does not match: "
         + "; ".join(bad_branch_inventory_echo_is_the_ledger_row_it_quotes)),
        (not bad_raw_record_is_the_run_its_filename_names,
         "a raw record is not the run its filename names: "
         + "; ".join(bad_raw_record_is_the_run_its_filename_names)),
        (not bad_summary_row_is_one_run_its_columns_describe,
         "a summary row does not describe one run: "
         + "; ".join(bad_summary_row_is_one_run_its_columns_describe)),
        (not bad_results_row_is_a_run_the_raw_archive_holds,
         "the results table and the raw archive file different runs: "
         + "; ".join(bad_results_row_is_a_run_the_raw_archive_holds)),
        (not bad_rejection_names_a_proposal_the_round_filed,
         "a decision rejects a proposal its round never filed: "
         + "; ".join(bad_rejection_names_a_proposal_the_round_filed)),
        (not bad_results_row_identity_is_the_run_it_summarizes,
         "a results row carries an identity its own trace does not claim: "
         + "; ".join(bad_results_row_identity_is_the_run_it_summarizes)),
        (not bad_results_row_counts_are_the_numbers_its_traces_state,
         "a results row reports a count its own trace does not record: "
         + "; ".join(bad_results_row_counts_are_the_numbers_its_traces_state)),
        (not bad_registry_digest_is_the_archive_it_pins,
         "a registry pins a ledger digest its own archive does not hash to: "
         + "; ".join(bad_registry_digest_is_the_archive_it_pins)),
        (not bad_dashboard_delta_is_the_ratio_beside_it,
         "a dashboard quotes a delta its own series does not show: "
         + "; ".join(bad_dashboard_delta_is_the_ratio_beside_it)),
        (not bad_results_page_table_is_the_row_it_prints,
         "a results page prints a number its own table does not hold: "
         + "; ".join(bad_results_page_table_is_the_row_it_prints)),
        (not bad_results_page_headline_is_the_row_it_names,
         "a results page's headline quotes a number its own archive does not hold: "
         + "; ".join(bad_results_page_headline_is_the_row_it_names)),
        (not bad_probe_numbers_on_the_page,
         "a results page quotes a hardware probe the probe file does not report: "
         + "; ".join(bad_probe_numbers_on_the_page)),
        (not bad_results_page_environment,
         "a results page describes a machine the environment file does not: "
         + "; ".join(bad_results_page_environment)),
        (not bad_registry_page_summary,
         "a registry page states a census its own registry does not: "
         + "; ".join(bad_registry_page_summary)),
        (not bad_results_page_stage_breakdown,
         "a results page decomposes a run into stages its own steps do not: "
         + "; ".join(bad_results_page_stage_breakdown)),
        (not bad_threads_figure_plots_its_rows,
         "a figure plots a number its own table does not: "
         + "; ".join(bad_threads_figure_plots_its_rows)),
        (not bad_recommendations_cite_their_measurement,
         "a recommendation cites a measurement its own table does not hold: "
         + "; ".join(bad_recommendations_cite_their_measurement)),
        (not bad_repeat_counts_are_the_runs_the_archive_holds,
         "a repeat count is not the run of repeats the archive holds: "
         + "; ".join(bad_repeat_counts_are_the_runs_the_archive_holds)),
        (not bad_published_standard_is_the_gate,
         "a published standard is not the gate it enforces: "
         + "; ".join(bad_published_standard_is_the_gate)),
        (not bad_version_bundle_lists_only_files_it_holds,
         "a version bundle lists a file it does not hold: "
         + "; ".join(bad_version_bundle_lists_only_files_it_holds)),
        (not bad_version_baseline_ref_is_the_prerelease,
         "a version bundle declares a baseline on another ref: "
         + "; ".join(bad_version_baseline_ref_is_the_prerelease)),
        (not bad_version_snapshot_follows_the_release_it_records,
         "a version bundle is snapshotted before the release it records: "
         + "; ".join(bad_version_snapshot_follows_the_release_it_records)),
        (not bad_landed_files_are_declared_by_the_round,
         "a decision lands a file the round's changed_files does not declare: "
         + "; ".join(bad_landed_files_are_declared_by_the_round)),
        (not bad_version_index_is_stamped_after_its_entries,
         "the version index is stamped before the newest release it lists: "
         + "; ".join(bad_version_index_is_stamped_after_its_entries)),
        (not bad_version_index_chain_is_dated_in_rank_order,
         "a version index entry is dated before the release it lands after: "
         + "; ".join(bad_version_index_chain_is_dated_in_rank_order)),
        (not bad_version_index_label_is_its_rank,
         "a version index entry is not labelled with its rank in the chain: "
         + "; ".join(bad_version_index_label_is_its_rank)),
        (not bad_published_stamp_ids_full,
         "a publish stamp names an id that is not a full object name: "
         + "; ".join(bad_published_stamp_ids_full)),
        (not bad_proposals_ids_unique,
         "a proposal file repeats an id its approval must name: "
         + "; ".join(bad_proposals_ids_unique)),
        (not bad_gate_cycle_field_identity,
         "a gate document states a cycle other than the directory that holds it: "
         + "; ".join(bad_gate_cycle_field_identity)),
        (not bad_pytest_run_id_identity,
         "a pytest record is filed under a run id it does not name: "
         + "; ".join(bad_pytest_run_id_identity)),
        (not bad_pytest_command_scope_agreement,
         "a pytest record commands a different scope file than it cites: "
         + "; ".join(bad_pytest_command_scope_agreement)),
        (not bad_pytest_suite_shrink,
         "a pytest record publishes a suite smaller than its baseline: "
         + "; ".join(bad_pytest_suite_shrink)),
        (not bad_pytest_scope_file_agreement,
         "a pytest record disagrees with the scope file it cites: "
         + "; ".join(bad_pytest_scope_file_agreement)),
        (not bad_regenerated_artifacts,
         "a record names a publish-regenerated artifact the tree does not have: "
         + "; ".join(bad_regenerated_artifacts)),
        (not bad_pytest_scope_files,
         "a cited pytest scope names files the tree does not have: "
         + "; ".join(bad_pytest_scope_files)),
        (not bad_gate_round_design,
         "a four-round gate does not balance both orders against both start orders: "
         + "; ".join(bad_gate_round_design)),
        (not bad_row_after_gate_completion,
         "a ledger row is dated before the gate it records had finished: "
         + "; ".join(bad_row_after_gate_completion)),
        (not bad_gate_accuracy_duration,
         "a gate's accuracy pass ran longer than the whole gate: "
         + "; ".join(bad_gate_accuracy_duration)),
        (not bad_gate_argv_model,
         "a gate's recorded command names a different checkpoint than it timed: "
         + "; ".join(bad_gate_argv_model)),
        (not bad_gate_argv_config,
         "a gate's recorded command line contradicts its own config: "
         + "; ".join(bad_gate_argv_config)),
        (not bad_proposal_ids, "a proposal file repeats an id: "
                               + "; ".join(bad_proposal_ids)),
        (not bad_scope, "a round changed less than the scope it was approved for: "
                        + "; ".join(bad_scope)),
        (not bad_both_verdicts, "a run directory holds both gate artifacts: "
                                + "; ".join(bad_both_verdicts)),
        (not bad_single_approval, "a round's proposal file marks more than one "
                                  "proposal approved: " + "; ".join(bad_single_approval)),
        (not bad_pass_accuracy, "gate artifact declares a pass beside an accuracy "
                                "block that misses a case: " + "; ".join(bad_pass_accuracy)),
        (not bad_verdict_metric, "gate artifact declares a pass beside a sub-bar "
                                 "metric: " + "; ".join(bad_verdict_metric)),
        (not bad_metric, "gate artifact and ledger row publish different headline "
                         "metrics: " + "; ".join(bad_metric)),
        (not bad_artifact_verdict, "artifact verdict contradicts the ledger row "
                                   "published beside it: "
                                   + "; ".join(bad_artifact_verdict)),
        (not bad_gate_artifact, "ledger row's gate_artifact pointer does not "
                                 "resolve: " + "; ".join(bad_gate_artifact)),
        (not bad_approval_verb, "artifact's tl_approved boolean contradicts the "
                                "receipt beside it: " + "; ".join(bad_approval_verb)),
        (not bad_kind, "row kind contradicts its own run's artifact: "
                       + "; ".join(bad_kind)),
        (not bad_errata, "errata entry is not readable as a correction of "
                         "record: " + "; ".join(bad_errata)),
        (not bad_tlid, "row records a tl_proposal_id that is not its own "
                       "proposal: " + "; ".join(bad_tlid)),
        (not bad_approval, "accepted row's G0_scope approval does not name its own "
                           "proposal (the writer's APPROVED:<proposal_id> rule): "
                           + "; ".join(bad_approval)),
        (not bad_signoff, "accepted row's G5_review receipt does not name its own "
                          "proposal (the writer's SIGNED:<proposal_id> rule): "
                          + "; ".join(bad_signoff)),
        (not bad_timed, "row claims the timed path was untouched while its own "
                        "changed_files cites it: " + "; ".join(bad_timed)),
        (_close(printed_chain, chain),
         f"cumulative chain {_text(chain)} != dashboard summary {_text(printed_chain)}"),
        (len(bundles) == accepted,
         f"versions: {len(bundles)} manifest(s) != {accepted} canonically accepted cycle(s)"),
        (code == 0, f"cannot read {args.ref} (git fetch first)"),
        (f"benchmarks/ledger/{run_id}.json" in tree.splitlines(),
         f"{args.ref} lacks benchmarks/ledger/{run_id}.json -- publish push not landed yet?"),
        (remote == printed, f"{args.ref} dashboard accepted={remote} is stale vs local {printed}"),
    ]
    seen: set[str] = set()
    for name, run, manifest in bundles:
        # A bundle must not lie about its slot: ``version_snapshot`` refuses
        # exactly this on the producer side and ``update_index`` catalogues by
        # the declared field, so an unchecked manifest publishes green while
        # naming a ``vNNN`` that does not exist.
        if str(manifest.get("version") or "") != name:
            checks.append((False, f"versions/{name}: manifest declares version "
                                  f"{_text(manifest.get('version'))}, not its own "
                                  f"directory {name} -- a bundle must not lie about its slot"))
        if run in accepted_set:
            seen.add(run)
            expected = by_run[run]["cumulative"]
            if not _close(manifest.get("cumulative"), expected):
                checks.append((False, f"versions/{name}: cumulative "
                                      f"{_text(manifest.get('cumulative'))} != re-derived chain "
                                      f"{_text(expected)}"))
        else:
            checks.append((False, f"versions/{name}: run_id {run!r} is not a canonically "
                                  f"accepted cycle"))
    for run in accepted_ids:
        if run not in seen:
            checks.append((False, f"versions: no manifest for accepted cycle {run}"))

    bad = [msg for ok, msg in checks if not ok]
    report = {"ok": not bad, "run_id": run_id,
              "branch": git(root, "rev-parse", "--abbrev-ref", "HEAD")[1],
              "ledger_cycles": len(entries), "accepted": accepted, "versions": dirs,
              "dashboard_accepted": printed, "cumulative": chain,
              "ahead_of_main": ahead, "problems": bad}
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if not bad else 1

if __name__ == "__main__":
    raise SystemExit(main())
