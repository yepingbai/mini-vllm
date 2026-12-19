"""Write one auditable ledger entry from a gate comparison.

The ledger is append-only in spirit: each run gets its own JSON file under
``benchmarks/ledger/``.  Never edit a past entry; add a new one.
"""

from __future__ import annotations

import argparse
import errno
import json
import math
import os
import re
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# One approval-binding rule, shared with check_evidence and prelease_publish
# (scripts/approval_binding.py); this file runs as a script, so the repo root
# is not on sys.path by default.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.approval_binding import approved_id  # noqa: E402
GATE_EVIDENCE_ROOT = ROOT / "benchmarks" / "results" / "gates"


def _fsync_dir(directory: Path) -> None:
    """Persist the new directory entry, so the publish survives a power cut.

    Best effort by design: the guarantee is only available where the filesystem
    can fsync a directory, and a filesystem that cannot is not a reason to fail
    a row that is already published under its final name (that would turn a
    recorded cycle into a non-zero exit the caller cannot retry).
    """
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    except OSError as exc:
        if exc.errno not in (errno.EINVAL, errno.EOPNOTSUPP, errno.ENOSYS):
            raise
    finally:
        os.close(fd)


def _write_entry(out: Path, payload: str) -> None:
    """Publish ``payload`` at ``out``: complete row or no row, never a prefix.

    ``out.write_text`` truncates and then writes in place, so a crash, SIGKILL,
    ENOSPC or a full disk mid-write leaves the truncated JSON that
    ``ledger_integrity.py`` -- correctly -- refuses to read, which aborts every
    derived artifact and the next publish until a human repairs the file.  The
    bytes are therefore staged in a temporary file in the *same* directory
    (same filesystem, so the publish is one atomic step), flushed and fsynced,
    and only then published under the final name.

    The publish is ``os.link``, not ``os.replace``: the ledger is append-only,
    so a second record for an existing run id must be refused, never silently
    overwritten.  ``link`` is atomic *and* fails with ``EEXIST`` when the name
    is taken, which closes the check-then-write race that the pre-existing
    ``out.exists()`` guard leaves open; ``replace`` would clobber the other
    writer's row.  On a filesystem that cannot hard-link, fall back to a
    re-check plus ``os.replace`` (still atomic, just not race-free).
    """
    tmp = out.with_name(f".{out.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(tmp, out)
        except FileExistsError:
            raise SystemExit(f"{out} already exists; ledger entries are immutable") from None
        except OSError as exc:
            if exc.errno not in (errno.EPERM, errno.EOPNOTSUPP, errno.ENOSYS, errno.EXDEV):
                raise
            if out.exists():
                raise SystemExit(f"{out} already exists; ledger entries are immutable") from None
            os.replace(tmp, out)
        _fsync_dir(out.parent)
    finally:
        # The staged name never outlives this call, on success or on failure;
        # a killed process can leave one behind, and it is invisible to every
        # reader (they glob ``*.json``, and this name does not end in .json).
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass


#: The exact shape ``run_gate.decide`` emits for a CV breach
#: (``f"{case}.{side}.{key}={value:.3f}>{limit}"``).  Anchored so that the
#: letters "cv" appearing anywhere else in prose cannot zero the gate.
CV_FAILURE = re.compile(
    r"^[A-Za-z0-9_]+\.(baseline|candidate)\.(primary_tok_s_cv|ttft_cv)="
)
UNUSABLE_SAMPLE = re.compile(r"^unusable_sample:")
#: A run that could not complete the advertised number of ABBA rounds has no
#: round-to-round stability evidence at all, so it cannot earn a green G4.
ROUNDS_INCOMPLETE = re.compile(r"^rounds_incomplete:")


def failure_reason_list(comparison: dict):
    """The field as a list, or ``None`` when its shape is not a list.

    A hand edit that drops the brackets -- ``"accuracy_failed"`` for
    ``["accuracy_failed"]`` -- used to be read as a *sequence of characters*:
    the two gate readers below matched every letter against their regexes and
    prefixes, so they saw no reason at all and a failed gate certified green,
    and the row recorded fifteen one-letter reasons.  A field whose shape is
    not the shape it is written in carries nothing, and this field is a gate's
    only failure witness, so "carries nothing" has to mean *cannot certify*
    here rather than *no reasons*: the readers below fail closed on ``None``.

    Every other reader in the house already guards this way
    (``accuracy_gate`` :337 on a non-mapping ``accuracy``,
    ``accuracy_identity_mismatches``, ``_ledger_provenance``, and
    ``make_dashboard``'s ``isinstance(reasons, list)``); ``run_gate.decide``
    only ever writes ``list[str]``, so ``None`` means hand-edited junk.
    """
    reasons = comparison.get("failure_reasons")
    if reasons is None:
        return []
    return reasons if isinstance(reasons, list) else None


def reproducibility(comparison: dict) -> bool | None:
    """G4: was run-to-run stability actually measured, and did it hold?

    ``None``
        *not assessed*: a ``no_gate`` cycle, or a legacy entry that carries no
        ``kind`` and no ``metrics`` at all.  Recording a pass here would be a
        fabricated green square, and a failure would claim a measured breach
        that never happened.
    ``False``
        measured and not reproducible: an anchored CV-breach reason, a dropped
        (NaN/Inf/non-positive) sample, an incomplete round set
        (``rounds_incomplete``), an invalid gate comparison that never emitted
        ``metrics``, or a case/side without a finite
        ``primary_tok_s_cv``/``ttft_cv``.
    ``True``
        only for a complete, clean measurement.

    The limits themselves are not re-derived here: ``CV_FAILURE`` reads the
    reason ``run_gate.decide`` already produced from ``--max-cv`` and the
    sentinel limit, so a declared sentinel (``RELEASE_STANDARD`` section 4.3)
    stays green.  Thresholding the raw CV here would wrongly fail it.
    """
    kind = comparison.get("kind")
    if kind == "no_gate":
        return None
    metrics = comparison.get("metrics")
    if not isinstance(metrics, dict) or not metrics:
        # A gate that ran but crashed before emitting metrics is invalid, not
        # merely unassessed; only the legacy no-proposal shapes are unmeasured.
        return False if kind == "gate_comparison" else None
    reasons = failure_reason_list(comparison)
    if reasons is None:  # unrecognised shape: nothing to read, nothing to clear
        return False
    for reason in reasons:
        if not isinstance(reason, str):
            continue
        if (
            CV_FAILURE.match(reason)
            or UNUSABLE_SAMPLE.match(reason)
            or ROUNDS_INCOMPLETE.match(reason)
        ):
            return False
    for item in metrics.values():
        if not isinstance(item, dict):
            return False
        for side in ("baseline", "candidate"):
            values = item.get(side)
            if not isinstance(values, dict):
                return False
            for key in ("primary_tok_s_cv", "ttft_cv"):
                value = values.get(key)
                # A present-but-null CV is an unmeasured CV (all samples
                # unusable), never a pass.
                if not isinstance(value, (int, float)) or not math.isfinite(value):
                    return False
    return True


def tests_passed(payload) -> bool | None:
    """G1: did the unit-test gate run and pass?

    ``ci_local.sh`` writes ``{"passed": null, "skipped": true}`` for
    ``--skip-tests`` and ``{"passed": false}`` for a red suite, so the two are
    distinguishable only if the flag is kept tri-state.

    ``None``
        *not assessed*: no ``pytest.json`` beside the comparison, a
        ``skipped`` suite (``passed: null``), a zero-collection suite
        (``{"passed": 0, "failed": 0}`` -- nothing was measured, so nothing can
        be certified), or a shape this reader does not understand.  Recording a pass here would fabricate a green square; a
        failure would claim a measured breach that never happened.
    ``True``
        only for an explicit ``"passed": true``.
    ``False``
        an explicit ``"passed": false`` — a suite that ran and failed.  A
        ``skipped`` stamp cannot launder it, because only a bool is honoured.
    """
    if not isinstance(payload, dict):
        return None
    passed = payload.get("passed")
    if isinstance(passed, bool):
        return passed
    # The count shape ``{"passed": N, "failed": M, ...}`` is what every gate
    # directory shipped since 002252 carries (105 of 106 on this tree) and what
    # ``scripts/check_evidence.py`` already adjudicates (E1/E4).  Reading only a
    # bool made G1 ``None`` -- *not assessed* -- for all of them, so a red suite
    # could not refuse ``accepted`` and the recorder stored an unassessed square
    # for a suite that demonstrably ran.  Judged only when BOTH counts are ints,
    # so a bare ``{"passed": 0}`` (no ``failed``) stays an unknown shape and the
    # tri-state is preserved.
    failed = payload.get("failed")
    if isinstance(passed, int) and isinstance(failed, int):
        if failed:
            return False
        # Green also needs at least one measured test.  ``{"passed": 0,
        # "failed": 0}`` is what pytest leaves behind when it collects or runs
        # nothing (exit 5, or every test skipped); reading that as green
        # certified a square for a suite that never ran.  Nothing measured is
        # *not assessed*, not a measured failure, so it stays ``None``:
        # ``accuracy_gate`` demands ``0 < total`` for the same reason.
        return True if passed > 0 else None
    return None


def accuracy_identity_mismatches(comparison) -> list:
    """G2 binding: the accuracy payload must name the run that G3 timed.

    ``accuracy_gate`` used to certify whatever payload happened to sit in the
    comparison, so a stale ``accuracy.json`` left in a reused ``--out`` (or a
    hand-assembled comparison) could carry a 12/12 square into an accepted row
    for a candidate it never measured.  Both producers already record the
    identity -- ``check_accuracy.py`` writes ``git_commit``/``model_sha256`` and
    ``run_gate.py`` writes ``candidate.sha``/``model_sha256`` -- but nothing
    compared them.

    Absence is legal: legacy payloads and unit fixtures predate the fields, and
    a comparison built by hand may carry no candidate block at all.  The check
    therefore fires only when both sides are present and disagree, which is the
    only case where the payload cannot belong to the timed run.
    """
    acc = comparison.get("accuracy")
    if not isinstance(acc, dict):
        return []
    candidate = comparison.get("candidate")
    candidate = candidate if isinstance(candidate, dict) else {}
    pairs = (
        ("git_commit", acc.get("git_commit"), candidate.get("sha")),
        ("model_sha256", acc.get("model_sha256"), comparison.get("model_sha256")),
    )
    reasons = []
    for field, recorded, timed in pairs:
        if not isinstance(recorded, str) or not isinstance(timed, str):
            continue
        if not recorded or not timed:
            continue
        if recorded != timed:
            reasons.append("accuracy_unbound:" + field)
    return reasons


SIGNOFF_FORM = "SIGNED:<proposal_id>"


def signoff_format_error(signoff: str, proposal_id: str = "") -> str | None:
    """G5: an accepted row's ``--tl-signoff`` must be ``SIGNED:<its proposal>``.

    ``RELEASE_STANDARD.md:351`` defines the receipt as ``SIGNED:<proposal_id>``
    ("缺签名不 merge"), and the recorded sample carries
    ``"SIGNED:attn-kv-20261130-113000"``.  Two halves of that contract were
    missing.  The writer first tested only truthiness (``not args.tl_signoff``),
    so the bare token ``SIGNED`` recorded a G5 pass; that half was closed by
    matching the *shape* ``SIGNED:\S+``, which still accepts a receipt that
    parses but names a **different** proposal -- ``--tl-signoff
    SIGNED:proposal-someone-else`` for a row whose ``--proposal-id`` is
    ``proposal-999777``.  Nothing downstream compares the two fields
    (``grep -c tl_signoff`` is 0 in ``check_evidence.py``,
    ``prelease_publish.py``, ``check_release_state.py`` and
    ``make_dashboard.py``), and the receipt collapses to the single boolean
    ``G5_review``; ``check_release_state.py:45`` only requires that key to be
    present, so a row can carry ``G5_review: true`` beside a receipt that names
    somebody else's proposal.  So the shape has to be the bound token itself:
    ``SIGNED:`` followed by exactly this row's ``--proposal-id``.

    A blank ``--proposal-id`` therefore fails closed rather than degrading the
    expected token to ``SIGNED:`` -- which is precisely the unbound receipt this
    check exists to refuse.  The value is compared and then stored after
    ``.strip()``: a receipt is the token, not the whitespace around it, and a row
    holding ``"SIGNED:x\n"`` would fail a reader's ``startswith("SIGNED:")`` --
    the very unreadable-row class this check exists to prevent.
    """
    if not signoff:
        return (f"refusing to record accepted: missing --tl-signoff "
                f"(expected {SIGNOFF_FORM})")
    if not proposal_id.strip():
        return ("refusing to record accepted: --proposal-id is empty, so no "
                f"receipt can name the proposal it signs (expected {SIGNOFF_FORM})")
    expected = "SIGNED:" + proposal_id.strip()
    if signoff.strip() != expected:
        return (f"refusing to record accepted: --tl-signoff {signoff!r} is not "
                f"{SIGNOFF_FORM} for this row (expected {expected!r})")
    return None


APPROVAL_FORM = "APPROVED:<proposal_id>"


def approval_format_error(approval: str, proposal_id: str = "") -> str | None:
    """G0: an accepted row's ``--tl-approval`` must be ``APPROVED:<its proposal>``.

    ``G0_scope`` is derived as ``bool(args.tl_approval)`` (:551), so any
    non-empty token -- ``yes``, ``NONE``, a prose sentence -- freezes
    ``G0_scope: true`` into a row that can never be rewritten, and nothing
    downstream re-reads the field: ``grep -n tl_approval scripts/*.py`` finds
    only the writer (:551, :587) and ``check_release_state.py:44`` tests key
    presence, not shape.  The sibling receipt ``G5_review`` was closed the same
    way (``signoff_format_error`` above); this is the remaining gate bit that
    could be true without evidence.

    The binding is to the row's own ``--proposal-id``, not to the run id: of
    the 11 accepted rows in ``benchmarks/ledger/``, 8 already carry
    ``APPROVED:<their proposal_id>`` and the other 3 are pre-contract rows
    (``172002``/``082254`` carry a bare proposal id, ``033005`` carries
    ``APPROVED_ONE``).  They are immutable history and are not re-judged here --
    this is a writer-side rule about rows recorded from now on.

    A blank ``--proposal-id`` therefore fails closed rather than degrading the
    expected token to ``APPROVED:``, and the stored value is ``.strip()``-ed:
    the receipt is the token, not the whitespace around it.
    """
    if not approval:
        return (f"refusing to record accepted: missing --tl-approval "
                f"(expected {APPROVAL_FORM})")
    if not proposal_id.strip():
        return ("refusing to record accepted: --proposal-id is empty, so no "
                f"receipt can name the proposal it approves (expected {APPROVAL_FORM})")
    expected = "APPROVED:" + proposal_id.strip()
    if approval.strip() != expected:
        return (f"refusing to record accepted: --tl-approval {approval!r} is not "
                f"{APPROVAL_FORM} for this row (expected {expected!r})")
    return None


def accuracy_gate(comparison) -> bool:
    """G2: an accuracy square may only be green on a bound, exact, run-local payload
    that also names the run ``G3`` timed.

    ``bool(payload.get("passed"))`` used to answer this, which certifies
    ``{"passed": true, "total": 0}`` (nothing was compared), ``{"passed":
    "false"}`` (a non-empty string), an ``--allow-approx`` payload at 10/12
    against RELEASE_STANDARD 3.2's exact rule, and a stale payload left in a
    reused ``--out`` directory beside ``accuracy_failed``.  A failure reason
    that says the check did not finish now outranks the payload's own claim.
    """
    acc = comparison.get("accuracy")
    if not isinstance(acc, dict):
        return False
    if accuracy_identity_mismatches(comparison):  # payload names another run
        return False
    if acc.get("passed") is not True:  # only the bool True is a pass
        return False
    reasons = failure_reason_list(comparison)
    if reasons is None:  # unrecognised shape: refuse, never certify
        return False
    if any(str(r).startswith(("accuracy_failed", "accuracy_missing", "accuracy_unbound"))
           for r in reasons):
        return False
    cfg = comparison.get("config")
    if isinstance(cfg, dict) and cfg.get("accuracy") is False:
        return False
    total, exact = acc.get("total"), acc.get("exact")
    for v in (total, exact):
        if not isinstance(v, int) or isinstance(v, bool):
            return False
    if not 0 < total == exact:  # nothing compared, or an approximate mode
        return False
    agree = acc.get("token_agreement")
    if agree is not None:
        try:
            if float(agree) != 1.0:
                return False
        except (TypeError, ValueError):
            return False
    return acc.get("mode") in (None, "exact")


def proposal_approval_mismatch(run_id: str, proposal_id: str) -> str | None:
    """Why the approval this row cites is not the one its gate directory records.

    ``record_ledger`` copied ``--proposal-id`` verbatim: nothing compared it with
    ``gates/<run_id>/proposals_decision.json``, the file the TL actually approved.
    A row could therefore cite a proposal nobody granted and exit 0 -- and the row
    is append-only, so the archive keeps it.  Both of the tooling's later readers
    refuse such a row: ``check_evidence`` reports it as a hard
    ``A17-approval-unbound`` ERROR and ``prelease_publish`` refuses to publish it,
    so the writer was the only place the rule was missing.  The comparison is the
    one A17 makes: the cited id, or the legacy ``<run_id>-<cited>`` convention the
    legacy era used in the decision file (151003 is that pair).  A gate directory
    with no decision file, or one that records no approved id, makes no claim and
    is not checked; an unreadable record is A10's and A17's turf, not a second,
    quieter refusal here.
    """
    decision_path = GATE_EVIDENCE_ROOT / run_id / "proposals_decision.json"
    if not decision_path.is_file():
        return None
    try:
        decision = json.loads(decision_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(decision, dict):
        return None
    approved = approved_id(decision, run_id)
    if not isinstance(approved, str) or not approved:
        return None
    cited = str(proposal_id or "")
    if cited == approved or approved == f"{run_id}-{cited}":
        return None
    return (f"refusing to record: row cites proposal {cited or '(blank)'} but "
            f"{decision_path} approved {approved}")


def branch_identity_mismatch(comparison, branch: str) -> str | None:
    """Why the branch this row claims is not the branch its comparison timed.

    ``run_gate`` samples the branch it measured
    (``scripts/run_gate.py:579`` ``git rev-parse --abbrev-ref HEAD``) and writes
    it into ``comparison["candidate"]["branch"]`` (:608); this writer copied that
    whole block into the row (:603) while stamping ``--branch`` -- a free-form
    argv string (:508, :584) -- beside it, and nothing compared the two.  A row
    could therefore state one branch at the top level and a different one inside
    the candidate block it carries, and no reader arm notices: A162 compares the
    copied block against itself, A55/A313 ask only whether the ref exists, A311
    reads the cycle stamp out of the name, A137 compares a different artifact,
    and ``check_release_state.py:3`` states the branch is "reported, never
    asserted".  ``accepted`` rows are frozen into ``versions/vNNN``, so the
    branch is part of what a later reader is told the numbers were measured on.

    The artifact is the authority when it makes a claim; a comparison that
    states no string ``candidate.branch`` -- the ``no_gate`` shape, where
    ``candidate`` is ``null`` -- makes no claim and is not guessed at.  The
    comparison is on the stripped value and the caller stores that value, so a
    padded ``--branch`` cannot launder a different branch into the row.
    """
    candidate = comparison.get("candidate")
    timed = candidate.get("branch") if isinstance(candidate, dict) else None
    if not isinstance(timed, str) or not timed.strip():
        return None
    timed = timed.strip()
    claimed = str(branch or "").strip()
    if claimed == timed:
        return None
    if not claimed:
        return (f"refusing to record: --branch is empty, but the comparison's "
                f"candidate.branch is {timed!r}")
    return (f"refusing to record: --branch {claimed!r} is not the branch the "
            f"comparison timed ({timed!r})")


def citation_identity_mismatch(comparison, comparison_path, run_id):
    """Refuse a comparison that belongs to a different cycle than this row.

    The row stamps ``--run-id`` and copies the comparison verbatim: the path is
    parsed at :283, the id comes from argv at :322, and :341 writes
    ``"gate_artifact": str(args.comparison)``. Nothing relates the two, so
    ``--comparison benchmarks/results/gates/172002/comparison.json --run-id
    160658`` writes a row for 160658 whose only witness measured 172002. No
    reader can tell afterwards: A10 only resolves the path, A12 compares a row
    with the artifact it cites (a row *copied from* a foreign artifact agrees by
    construction), A11 replays the row against itself and A13 joins the bundle by
    a run_id derived from the row. The comparison's own directory and its
    ``cycle`` field are witnesses that are written anyway, so check them here,
    where the row is created, rather than relying on the ledger's readers to
    reconstruct an identity the writer never recorded.

    Only citations inside ``benchmarks/results/gates/`` are checked: a /tmp
    comparison has no directory naming a cycle, and A10 already reports it as
    outside the archive. An absent ``cycle`` field is skipped, never guessed
    (24 archived comparisons carry none). Return None when the pair is coherent,
    else the refusal message.
    """
    try:
        path = Path(comparison_path).resolve()
        path.relative_to(GATE_EVIDENCE_ROOT.resolve())
    except (OSError, ValueError):
        return None
    parent = path.parent.name
    if parent != run_id:
        return (f"refusing to record: {comparison_path} sits in gates/{parent}/, "
                f"which names cycle {parent}, not --run-id {run_id}")
    cycle = comparison.get("cycle") if isinstance(comparison, dict) else None
    if cycle is not None and str(cycle) != run_id:
        return (f"refusing to record: {comparison_path} names cycle {cycle}, "
                f"not --run-id {run_id}")
    return None


def changed_files_gaps(comparison, run_id: str) -> str | None:
    """Refuse a ``changed_files`` that omits the paths this round always ships.

    The list is written *before* the artifacts commit exists, so the honest way
    to fill it is to declare what the round will ship: its own
    ``gates/<run_id>/`` artifacts, its own ``benchmarks/ledger/<run_id>.json``
    and the runbook section it appends.  The archive shows what happens when it
    is read as "the code I edited" instead: ``gates/083433`` declared 4 paths
    and shipped 27, ``gates/084039`` the same, and A317 reported 23 absent
    paths one cycle later -- after the row was already immutable.

    ``RELEASE_STANDARD.md`` §10.1 states the rule; this is the writer's half of
    it, so the omission is refused while it can still be fixed.  Only three
    names are required, all of them guaranteed by the runbook's own accounting
    order:

    * ``benchmarks/ledger/<run_id>.json`` -- the row being written;
    * at least one ``benchmarks/results/gates/<run_id>/`` path -- the artifact
      this comparison was copied from (``pytest.json`` is required by A7 too);
    * ``docs/CYCLE_RUNBOOK.md`` -- the section every cycle appends.

    A comparison that states no list at all is not judged here: ``changed_files``
    is required of a *gate record* (A3), not of the ``comparison.json`` that a
    gated round passes as ``--comparison``, and inventing a refusal for those
    would make the recorder refuse shapes the archive has always accepted.
    """
    declared = comparison.get("changed_files")
    if not isinstance(declared, list):
        return None
    names = {str(item) for item in declared}
    gate_prefix = "benchmarks/results/gates/%s/" % run_id
    missing = [path for path in ("benchmarks/ledger/%s.json" % run_id,
                                 "docs/CYCLE_RUNBOOK.md") if path not in names]
    if not any(name.startswith(gate_prefix) for name in names):
        missing.insert(0, gate_prefix + "<artifact>.json")
    if not missing:
        return None
    return (
        "error: comparison changed_files omits %s; the list is written before the "
        "artifacts commit, so it must declare what the round ships (its own gate "
        "artifacts, its own ledger row and the runbook section), not only the code "
        "it edited -- see RELEASE_STANDARD.md 10.1" % ", ".join(missing))


def load_comparison(path):
    """Read the comparison this row will copy verbatim, or refuse in one line.

    ``main`` used to call ``json.loads(Path(args.comparison).read_text())``
    directly, so the last step before a row is written was the only unguarded
    parse in the writer: a truncated comparison exited 1 with a 16-line
    traceback that never named the file, and a comparison whose top level was a
    list exited 1 with ``AttributeError: 'list' object has no attribute 'get'``
    from ``accuracy_identity_mismatches`` (:216), because only
    ``citation_identity_mismatch`` type-checked its argument.  The row itself is
    append-only, so the refusal has to be legible *before* anything is written:
    both readers (``check_evidence``/A10, ``prelease_publish``) can only report
    a malformed artifact after the fact, and neither can name the argument the
    caller actually passed.

    Only the two shapes that make the comparison unusable are refused here: an
    unreadable or unparseable file, and a top level that is not a JSON object.
    A parseable object with missing or wrong-typed fields is *not* this
    function's business -- the identity checks above and the G0-G6 gates below
    each answer for one field, and rejecting them here would duplicate rules the
    archive already relies on.
    """
    comparison_path = Path(path)
    try:
        payload = json.loads(comparison_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(
            f"error: cannot read comparison {comparison_path.resolve()}: {exc}")
    if not isinstance(payload, dict):
        raise SystemExit(
            f"error: comparison {comparison_path.resolve()} is "
            f"{type(payload).__name__}, not a JSON object")
    return payload


# Why a config-bearing row may legitimately have no provenance.  ``run_gate``
# always writes one (:725), so the only comparisons that state a config and no
# provenance are the hand-authored ``no_gate`` records the runbook tells the
# operator to write, and not one of them can copy an argv from anywhere.
UNAVAILABLE_PROVENANCE_WHY = (
    "comparison carries config but no provenance object; no gate invocation "
    "was recorded to copy argv/script digest from")


def _ledger_provenance(comparison: dict):
    """The provenance value the entry should freeze.

    ``config`` (:501) and ``provenance`` (:502) are copied independently, and
    every ``no_gate`` comparison states a config and nothing else, so the row
    used to freeze ``provenance: null`` beside a fully stated config: it names
    the machine and stays silent about where the numbers came from, which is
    exactly what A315-config-without-provenance has to accuse.

    The absence is knowable at write time, so it is *stated*: a config-bearing
    comparison with no provenance records ``{"kind": "unavailable", "why":
    ...}`` instead of an unstated null, and a reader can tell "no gate ran"
    from "the field was dropped".  Nothing is invented -- the marker holds no
    fact the archive does not already have.

    Two shapes are returned untouched: a comparison that already states a
    provenance value (including a wrong-typed one -- replacing junk with the
    marker would hide the defect), and a comparison with no config at all,
    which keeps the ``None`` it had.
    """
    provenance = comparison.get("provenance")
    if provenance is not None:
        return provenance
    if not isinstance(comparison.get("config"), dict):
        return provenance
    return {"kind": "unavailable", "why": UNAVAILABLE_PROVENANCE_WHY}


#: The hand-maintained pin this writer must not edit but can describe exactly.
#: ``tests/test_gate_registry.py`` asserts ``unstable == list(MEASURED_UNSTABLE)``
#: over the registry's chronological rows, so a row that derives
#: ``structural_g4 is False`` joins that tuple at the END, and a cycle that
#: publishes one without appending it reds the *next* cycle's suite -- the
#: ordering bug 191509, 225740 and 075232 each demonstrated.  The tool prints
#: the literal; a human still makes the edit, so the pin keeps its power.
PIN_FILE = ROOT / "tests" / "test_gate_registry.py"
PIN_TUPLE = "MEASURED_UNSTABLE"


def pin_close_line(pin_path: Path = PIN_FILE):
    """1-based line of the ``)`` closing ``MEASURED_UNSTABLE``, or ``None``.

    Read from the file, never hardcoded: the tuple grows one member per
    rejected cycle, so its closing line moves and a constant would rot into a
    hint that points at the wrong place.  The closer is found by counting
    bracket depth (see below), not by matching a bare ``)`` line.
    """
    try:
        lines = Path(pin_path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    start = next(
        (number for number, line in enumerate(lines, 1)
         if line.strip().startswith(PIN_TUPLE + " = (")),
        None,
    )
    if start is None:
        return None
    # Bracket depth, not "the first line that is a bare )".  A member grouped as
    # ``("010008", "075232"),`` or a comment that mentions a parenthesis would
    # otherwise end the region early, and the member scan -- which stops at this
    # line -- would silently drop every id after it.  Text after ``#`` and
    # brackets inside quotes are skipped because the literal's editorial
    # comments contain both.
    depth = 0
    opened = False
    for number in range(start, len(lines) + 1):
        code, _sep, _comment = lines[number - 1].partition("#")
        quote = None
        for char in code:
            if quote is not None:
                if char == quote:
                    quote = None
                continue
            if char in "\"'":
                quote = char
            elif char == "(":
                depth += 1
                opened = True
            elif char == ")":
                depth -= 1
                if opened and depth == 0:
                    return number
    return None


LEDGER_DIR = ROOT / "benchmarks" / "ledger"

#: One member token of the pin literal.  The tuple is written several members
#: to a line, so positions are found by scanning tokens, not lines.
_PIN_MEMBER_RE = re.compile(r'"(\d{6})"')


def pin_members(pin_path: Path = PIN_FILE):
    """Ordered ``[(run_id, 1-based line)]`` of the ``MEASURED_UNSTABLE`` literal.

    The tuple is a flat sequence written several ids per line, so the order is
    the *textual* order of the tokens, not the order of the lines.  ``[]``
    whenever the region cannot be read unambiguously -- no tuple, no closing
    line, an unreadable file, or a ``#`` comment inside the literal (which could
    hide or reorder a token) -- and callers then fall back to the append-at-END
    wording instead of claiming a position they could not prove.
    """
    close = pin_close_line(pin_path)
    if close is None:
        return []
    try:
        lines = Path(pin_path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    start = next(
        (number for number, line in enumerate(lines, 1)
         if line.strip().startswith(PIN_TUPLE + " = (")),
        None,
    )
    if start is None:
        return []
    members = []
    # start + 1: the opener line carries the ``(`` that delimits the region,
    # and counting it as a grouped member would refuse every real file.
    for number in range(start + 1, close):
        # The literal carries editorial comments between members, so strip the
        # comment before scanning -- but refuse if the comment itself quotes an
        # id, since then the textual order no longer decides the tuple order.
        code, _sep, comment = lines[number - 1].partition("#")
        if _PIN_MEMBER_RE.search(comment):
            return []
        # A bracket in the region means a member is grouped, so the ids inside
        # it would be counted as its own members and a position could name a
        # line that is not a member at all.  Refuse, like every other
        # ambiguity here, and let the caller fall back to the append wording.
        if "(" in code or ")" in code:
            return []
        members.extend((match.group(1), number)
                       for match in _PIN_MEMBER_RE.finditer(code))
    return members


#: The comparison the hint cites as the provenance of its advice.  Read from the
#: file for the same reason the closing ``)`` is: the assertion sits *below* the
#: tuple, so every member appended above it moves it down, and a hardcoded
#: number rots into a citation of an unrelated line -- the exact failure mode
#: this tool exists to avoid.
_PIN_ASSERT = "assert unstable == list(MEASURED_UNSTABLE)"


def pin_assert_line(pin_path: Path = PIN_FILE):
    """1-based line of the ordered ``MEASURED_UNSTABLE`` assertion, or ``None``.

    ``None`` when the file or the assertion cannot be found; the caller then
    cites the file without a line number rather than a stale one.
    """
    try:
        lines = Path(pin_path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    return next(
        (number for number, line in enumerate(lines, 1)
         if line.strip().startswith(_PIN_ASSERT)),
        None,
    )


def _member_created_at(run_id: str, ledger_dir: Path):
    """The member's frozen ``created_at``, or ``None`` if it cannot be read."""
    try:
        data = json.loads((Path(ledger_dir) / f"{run_id}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    created = data.get("created_at")
    return created if isinstance(created, str) else None


def pin_position(entry: dict, pin_path: Path = PIN_FILE, ledger_dir: Path | None = None):
    """``(members, index, why)`` -- where this row belongs in the ordered literal.

    ``index == len(members)`` is the append-at-END edit.  The tuple is compared
    in the registry's own key order ``(created_at, run_id)``
    (``gate_registry.py:199``), so a row whose ``created_at`` sorts *before* a
    member belongs before the first such member.  ``why`` is ``"sorted"`` when
    every comparison succeeded and ``"unknown"`` when it did not (a missing
    ``created_at`` on either side), in which case the caller must not claim the
    position was proved.
    """
    # Resolved here, not in the default: a default would freeze the module
    # constant, so a test could not point the lookup at its own ledger.
    ledger_dir = LEDGER_DIR if ledger_dir is None else ledger_dir
    members = pin_members(pin_path)
    run_id = entry.get("run_id")
    created = entry.get("created_at")
    if not members or not isinstance(created, str) or not isinstance(run_id, str):
        return members, len(members), "unknown"
    for index, (member, _line) in enumerate(members):
        member_created = _member_created_at(member, ledger_dir)
        if member_created is None:
            return members, len(members), "unknown"
        if (created, run_id) < (member_created, member):
            return members, index, "sorted"
    return members, len(members), "sorted"


def pin_hint(entry: dict, pin_path: Path = PIN_FILE):
    """Lines naming the exact pin append this row needs, or ``[]``.

    Membership is *derived*, not guessed: ``gate_registry.build_registry``
    (:178-184) re-runs ``reproducibility`` over the frozen row fields
    ``kind``/``metrics``/``failure_reasons``, and the test's ``unstable`` list is
    every row whose ``structural_g4 is False``.  The entry built below carries
    exactly those three fields, so this predicate is the same one the suite
    will apply -- including the ``kind == "gate_comparison"`` dimension the
    ``gate_registry`` call passes explicitly.
    """
    structural = reproducibility(
        {
            "kind": entry.get("kind"),
            "metrics": entry.get("metrics"),
            "failure_reasons": entry.get("failure_reasons"),
        }
    )
    if structural is not False:
        return []
    run_id = entry.get("run_id")
    metrics = entry.get("metrics")
    if not (isinstance(metrics, dict) and metrics):
        # ``gate_comparison`` with no metrics is G4=false but not *measured*:
        # the registry files it as ``contradiction``, and no tuple append can
        # make the suite agree with it.  Say so instead of pointing at the pin.
        return [
            f"pin: warning: {run_id} derives structural_g4=false but metrics is "
            f"not measured; the registry will report it as a contradiction, not "
            f"MEASURED_UNSTABLE, and appending it to {PIN_TUPLE} would not "
            f"reconcile the suite -- fix the row/gate instead"
        ]
    where = pin_close_line(pin_path)
    location = (f"{pin_path}:{where}" if where is not None
                else f"{pin_path} (closing line not found)")
    asserted = pin_assert_line(pin_path)
    # Relative path on purpose: the absolute ``location`` belongs to the
    # instruction line, and two absolute citations would make "the first
    # ``<pin>:<line>`` token" ambiguous for a reader (or a test) parsing it.
    citation = ("tests/test_gate_registry.py" if asserted is None
                else f"tests/test_gate_registry.py:{asserted}")
    members, index, why = pin_position(entry, pin_path)
    if members and index < len(members):
        # A backfilled row: the registry orders by ``(created_at, run_id)``, so
        # "append at the END" would put it out of order and fail the ordered
        # ``==`` just as surely as omitting it would.  Positions are textual
        # (several members share a line), so name the two neighbours instead of
        # pretending a line number is enough.
        target_id, target_line = members[index]
        previous = members[index - 1] if index else None
        if previous is not None and previous[1] == target_line:
            between = (
                f"between `    \"{previous[0]}\",` and `    \"{target_id}\",`, which "
                f"share {pin_path}:{target_line} -- split the line so the row sits "
                f"after {previous[0]} and before {target_id}"
            )
        elif previous is not None:
            between = (
                f"immediately before `    \"{target_id}\",` on {pin_path}:{target_line} "
                f"(i.e. after `    \"{previous[0]}\",` on line {previous[1]})"
            )
        else:
            between = (
                f"at the START of the {PIN_TUPLE} literal ({pin_path}:{target_line}, "
                f"before `    \"{target_id}\",`)"
            )
        instruction = (
            f'pin: insert `    "{run_id}",` {between} -- the registry orders rows by '
            f"(created_at, run_id), and this row's created_at "
            f"{entry.get('created_at')} sorts before {target_id}'s, so an append at "
            f"the END would fail the ordered comparison just as omitting the row "
            f"would; this tool does not edit the pin"
        )
    else:
        instruction = (
            f'pin: append `    "{run_id}",` at the END of the {PIN_TUPLE} tuple '
            f"({location}, immediately before the closing `)`) -- this tool does not "
            f"edit the pin"
        )
        if why == "sorted" and members:
            # Proved, not assumed: say so, because the previous wording asserted
            # the END for every row and was silently wrong for a backfill.
            instruction = instruction.replace(
                " -- this tool does not edit the pin",
                f" -- its created_at sorts after the last member's, so the append is "
                f"the correct position; this tool does not edit the pin",
            )
    return [
        f"pin: {run_id} derives structural_g4=false with metrics measured: the "
        f"registry will list it as MEASURED_UNSTABLE and "
        f"{citation} compares that list, in order, to "
        f"{PIN_TUPLE}",
        instruction,
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--comparison", required=True)
    parser.add_argument("--out-dir", default=str(ROOT / "benchmarks/ledger"))
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--proposal-id", default="")
    parser.add_argument("--agent", default="")
    parser.add_argument("--tl-approval", default="")
    parser.add_argument("--tl-signoff", default="")
    parser.add_argument("--decision", required=True,
                        choices=["accepted", "rejected", "inconclusive", "timeout", "skipped"])
    parser.add_argument("--reason", default="")
    parser.add_argument("--notes", default="")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the row path and any MEASURED_UNSTABLE pin "
                             "hint without writing the row")
    args = parser.parse_args()

    comparison = load_comparison(args.comparison)
    citation_mismatch = citation_identity_mismatch(
        comparison, Path(args.comparison), args.run_id)
    if citation_mismatch:
        raise SystemExit(citation_mismatch)
    approval_mismatch = proposal_approval_mismatch(args.run_id, args.proposal_id)
    if approval_mismatch:
        raise SystemExit(approval_mismatch)
    branch_mismatch = branch_identity_mismatch(comparison, args.branch)
    if branch_mismatch:
        raise SystemExit(branch_mismatch)
    declared_gaps = changed_files_gaps(comparison, args.run_id)
    if declared_gaps:
        raise SystemExit(declared_gaps)
    # Store the branch the comparison timed, not the whitespace around the flag
    # (see branch_identity_mismatch); the row must state the value it was
    # compared on, or the two fields can disagree again.
    args.branch = args.branch.strip()
    unbound = accuracy_identity_mismatches(comparison)
    # The writer half of the reason-shape rule the two readers already follow
    # (:160, :370 fail closed on failure_reason_list's None).  `list(x) + unbound`
    # iterated whatever it was given: a bare string became fifteen one-letter
    # reasons, a dict became its keys, an int raised a TypeError from inside the
    # concatenation, and with no unbound the raw value was copied verbatim at
    # :1025.  The row is append-only, so a shape no reader can read back can
    # never be repaired once written -- refuse it here, with one legible line,
    # against the 13 refusals this file already raises (``:913`` etc.).
    reasons = failure_reason_list(comparison)
    if reasons is None:
        raise SystemExit(
            "comparison.failure_reasons must be a list of strings, not "
            f"{type(comparison.get('failure_reasons')).__name__}: "
            f"{comparison.get('failure_reasons')!r}")
    if unbound:  # surface the contradiction as a reason, so the row records why
        comparison["failure_reasons"] = list(reasons) + unbound
    # A truthy non-mapping (``"12/12 exact"``, a list, a number) survives
    # ``or {}`` and then dies on the ``accuracy.get(...)`` calls below with a
    # bare AttributeError that names neither the flag nor the field.  This is
    # the writer half of the rule the report readers already follow
    # (make_dashboard/make_trend/gate_registry, CYCLE_RUNBOOK 7.539-7.540): a
    # field whose shape is not a mapping carries nothing.  ``accuracy_gate``
    # (:337) and ``accuracy_identity_mismatches`` (:224) already read it this
    # way, so the row literal was the one place that disagreed with them.
    accuracy = comparison.get("accuracy")
    accuracy = accuracy if isinstance(accuracy, dict) else {}
    perf_ok = comparison.get("passed") is True
    accuracy_ok = accuracy_gate(comparison)
    accepted = args.decision == "accepted"
    if accepted and not (perf_ok and accuracy_ok):
        raise SystemExit("refusing to record accepted: performance or accuracy gate did not pass")
    if accepted:
        approval_error = approval_format_error(args.tl_approval, args.proposal_id)
        if approval_error:
            raise SystemExit(approval_error)
        args.tl_approval = args.tl_approval.strip()
        signoff_error = signoff_format_error(args.tl_signoff, args.proposal_id)
        if signoff_error:
            raise SystemExit(signoff_error)
        # Store the receipt, not the whitespace around it (see the docstring).
        args.tl_signoff = args.tl_signoff.strip()

    gates = {
        "G0_scope": bool(args.tl_approval),
        "G1_tests": None,  # filled by ci_local.sh / caller if available
        "G2_accuracy": accuracy_ok,
        "G3_performance": perf_ok,
        "G4_reproducibility": reproducibility(comparison),
        "G5_review": bool(args.tl_signoff) if accepted else False,
        "G6_merge": False,
    }
    tests_path = Path(args.comparison).parent / "pytest.json"
    if tests_path.exists():
        try:
            gates["G1_tests"] = tests_passed(json.loads(tests_path.read_text()))
        except (OSError, ValueError):
            # A missing/unreadable/undecodable stamp is "not assessed", the same
            # as a parse error: ``UnicodeDecodeError`` is a ``ValueError`` and a
            # directory named ``pytest.json`` raises ``IsADirectoryError``, and
            # neither is a ``JSONDecodeError``, so catching only that let both
            # kill the recorder before any row was written.  Every other aux-JSON
            # reader in this tooling already normalises ``(OSError, ValueError)``.
            gates["G1_tests"] = None
    # G1 is a gate, not a decoration: an entry that claims ``accepted`` while
    # carrying an explicit unit-test failure would freeze a red suite into an
    # immutable version.  ``None`` (skipped/absent) stays legal.
    if accepted and gates["G1_tests"] is False:
        raise SystemExit(
            "refusing to record accepted: unit-test gate did not pass "
            f"({tests_path} says passed=false)"
        )

    entry = {
        "schema_version": 1,
        "run_id": args.run_id,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "branch": args.branch,
        "proposal_id": args.proposal_id,
        "agent": args.agent,
        "tl_approval": args.tl_approval,
        "tl_signoff": args.tl_signoff,
        "decision": args.decision,
        "reason": args.reason,
        "notes": args.notes,
        # Persist the acceptance function and the provenance alongside the
        # number, so a later reader can tell WHICH rule judged this entry
        # (a lax --min-perf-index or an undeclared sentinel used to survive
        # only in the free-form reason prose).
        "kind": comparison.get("kind"),
        "config": comparison.get("config"),
        "provenance": _ledger_provenance(comparison),
        "rounds": comparison.get("rounds"),
        "model": {"path": comparison.get("model"), "sha256": comparison.get("model_sha256")},
        "gate_artifact": str(args.comparison),
        "perf_index": comparison.get("perf_index"),
        "candidate": comparison.get("candidate"),
        "baseline": comparison.get("baseline"),
        "metrics": comparison.get("metrics"),
        # Keep the fields G2 was derived from, not just the verdict: mode and the
        # three hashes are what make a green square auditable after the fact.
        "accuracy": {
            "passed": accuracy.get("passed"),
            "exact": accuracy.get("exact"),
            "total": accuracy.get("total"),
            "token_agreement": accuracy.get("token_agreement"),
            "mode": accuracy.get("mode"),
            "git_commit": accuracy.get("git_commit"),
            "model_sha256": accuracy.get("model_sha256"),
            "golden_sha256": accuracy.get("golden_sha256"),
            "invalid_token_ids": accuracy.get("invalid_token_ids"),
        },
        "failure_reasons": comparison.get("failure_reasons", []),
        "gates": gates,
        "main_touched": False,
        "gate_duration_s": comparison.get("duration_s"),
    }
    out = Path(args.out_dir) / f"{args.run_id}.json"
    if out.exists():
        raise SystemExit(f"{out} already exists; ledger entries are immutable")
    # Computed before the write so the hint can never be lost to an I/O error
    # after the row is immutable, and printed either way so ``--dry-run`` shows
    # a real cycle's hint without creating a row.
    hints = pin_hint(entry)
    if args.dry_run:
        print(f"dry-run: would write {out} (nothing written)")
        for line in hints:
            print(line)
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    _write_entry(out, json.dumps(entry, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {out}")
    for line in hints:
        print(line)


if __name__ == "__main__":
    main()
