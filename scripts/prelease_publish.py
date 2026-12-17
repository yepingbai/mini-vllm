"""Publish the performance artifacts of one cycle to ``prerelease``.

One command replaces the hand-written step 9 of the cycle prompt::

    python scripts/prelease_publish.py --run-id 081008

It performs, in order:

1. ``scripts/version_snapshot.py``   — freeze a ``versions/vNNN`` bundle if this
   run was an accepted merge (idempotent, so re-running is safe);
2. ``scripts/gate_registry.py``      — rewrite ``results/gate_registry.json`` and
   ``results/GATE_REGISTRY.md`` from the ledger (see below);
3. ``benchmarks/make_trend.py``      — refresh ``PERF_TREND.md`` + ``figs/*.svg``
   (the sole writer of those three files; ``make_dashboard.py`` no longer
   overwrites the figures with its own renderer);
4. ``benchmarks/make_dashboard.py``  — refresh ``results/dashboard/index.html``
   and ``dashboard.json``;
4b. ``benchmarks/make_live_dashboard.py`` and ``benchmarks/make_live_cycles.py``
   — refresh ``results/dashboard/live.html`` (reads ``versions/`` at runtime) and
   ``results/dashboard/live-cycles.html`` + ``ledger-index.json`` (reads ``ledger/``);
5. print a terminal summary (with a text sparkline) that goes straight into the
   cycle log.

Step 2 exists because the registry is *derived* from the ledger, and the ledger is
append-only: every cycle that records a run invalidates the committed registry.
Leaving it to whoever remembers is how the files drift, so publication owns them
here.  ``--check`` rebuilds them in memory and byte-compares, nothing is written.

Git is **opt-in** on purpose: the cycle's own final commit already stages
everything with ``git add -A``, so committing here would leave the cycle commit
empty (``nothing to commit``).  Pass ``--commit`` when you want this tool to
own the commit itself (e.g. when publishing by hand outside a cycle).

Usage::

    python scripts/prelease_publish.py                      # publish HEAD state
    python scripts/prelease_publish.py --run-id 081008      # tag the cycle
    python scripts/prelease_publish.py --commit --push       # commit + push
    python scripts/prelease_publish.py --check               # no writes, just verify
"""

from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks import make_live_dashboard  # noqa: E402
from benchmarks.make_dashboard import load_cycles, load_versions  # noqa: E402
from scripts import check_evidence, gate_registry, version_snapshot  # noqa: E402
from scripts.approval_binding import approved_id  # noqa: E402

LEDGER = ROOT / "benchmarks" / "ledger"
RESULTS = ROOT / "benchmarks" / "results"
DASHBOARD = RESULTS / "dashboard"
VERSIONS = RESULTS / "versions"

GATES = RESULTS / "gates"

#: A gate directory counts as *evidence* only when it holds the record
#: ``run_gate`` writes when it finishes (``run_gate.RECORD_NAMES``).  ``raw.json``
#: alone and an empty directory are not evidence: three such directories exist
#: (``082001``, ``083007``, ``084007``) and they are untracked, so git cannot
#: even carry them into a fresh clone.
GATE_EVIDENCE = ("comparison.json", "gate.json", "no_gate.json")

#: Written before a gate starts and removed in its ``finally`` block *after*
#: ``comparison.json`` lands, so a live directory legitimately holds both.
IN_FLIGHT = "in_flight.json"

#: ``run_gate`` names a directory either ``--run-id`` or ``%Y%m%d-%H%M%S`` when
#: none is given (``benchmarks/ledger/20261130-004831.json`` is such a cycle), so
#: a digits-only shape would be fail-open for every timestamp-form gate dir.
#: Re-gates are ``<id>-rN`` and are recorded under that same name, so they are
#: checked too: 191 of the archive's 1204 dirs carry that suffix, and leaving
#: them outside this shape was a fail-open over 15.8% of the archive.
RUN_DIR_RE = re.compile(r"\d{6}(?:-r\d+)?|\d{8}-\d{6}")

SPARK = "▁▂▃▄▅▆▇█"

#: Dashboard files that ``--check`` compares.  ``make_dashboard.py`` writes
#: exactly these two into ``--out-dir``.
DASHBOARD_FILES = ("dashboard.json", "index.html")

#: The runtime-loading board, written by ``make_live_dashboard.py``.  It carries
#: an embedded seed of every manifest, so a new ``vNNN`` makes it stale too.
LIVE_FILE = "live.html"

#: The per-cycle board (``make_live_cycles.py``): a static shell plus the data
#: bundle it reads on every refresh, plus the run-id index used over http.
#: Every recorded cycle makes the bundle and the index stale (the shell never is).
LIVE_CYCLES_FILE = "live-cycles.html"
LIVE_CYCLES_DATA_FILE = "live-cycles-data.js"
LEDGER_INDEX_FILE = "ledger-index.json"
LIVE_FILES = (LIVE_FILE, LIVE_CYCLES_FILE, LIVE_CYCLES_DATA_FILE, LEDGER_INDEX_FILE)

#: The trend report and its figures are written by ``make_trend.py`` and by
#: nothing else.  They are anchored at import (like ``DASHBOARD``) so tests that
#: monkeypatch ``RESULTS`` for the registry do not redirect this check.
PERF_TREND = RESULTS / "PERF_TREND.md"
FIG_DIR = RESULTS / "figs"
FIG_FILES = ("perf_trend.svg", "perf_abs.svg")

#: Gate-registry artifacts, both written by ``gate_registry.write_registry``.
REGISTRY_FILES = ("gate_registry.json", "GATE_REGISTRY.md")

#: Everything in the dashboard that legitimately changes between two renders of
#: the same ledger: the wall clock, and the provenance header.
_TS_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:[+-]\d{2}:?\d{2}|Z)")

#: ``head_subject`` is rendered into the HTML truncated to this many characters.
_SUBJECT_WIDTH = 46


def run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if check and proc.returncode != 0:
        sys.stderr.write(proc.stdout + proc.stderr)
        raise SystemExit(f"failed: {' '.join(cmd)}")
    return proc


def py(*args: str) -> None:
    run([sys.executable, *args])


def git(*args: str, check: bool = True) -> str:
    return run(["git", *args], check=check).stdout.strip()


def ledger_history_violations() -> list[str]:
    """Tracked ledger rows that were modified, deleted or renamed.

    The ledger is append-only (``docs/CLOSED_DOORS.md``: corrections append a new
    entry, they never edit history), so a *tracked* row that differs from HEAD is
    a violation and must block publication -- it used to be a warning, which let a
    rewritten row flow straight into the published registry and dashboard.

    New rows are untracked (``record_ledger.py`` writes a fresh
    ``ledger/<run_id>.json`` every cycle), so the diff is filtered to
    modification/deletion/rename; widening this to ``git status`` would fail
    every normal cycle.
    """
    paths: list[str] = []
    for extra in ((), ("--cached",)):
        out = git(
            "diff", *extra, "--name-only", "--diff-filter=MDR", "--", "benchmarks/ledger",
            check=False,
        )
        paths.extend(line.strip() for line in out.splitlines() if line.strip())
    return paths


def git_provenance() -> tuple[str, str, str]:
    """``(branch, short sha, subject)`` of the commit a dashboard would record."""
    return (
        git("rev-parse", "--abbrev-ref", "HEAD", check=False),
        git("rev-parse", "--short=8", "HEAD", check=False),
        git("log", "-1", "--pretty=%s", check=False),
    )


def mask_volatile(text: str, provenances: list[tuple[str, str, str]]) -> str:
    """Blank out the render stamp and every provenance value that may differ.

    ``--check`` compares a fresh render against the committed one, and those two
    are produced from *different commits*: the committed dashboard records the
    release commit while the working tree sits one commit later (the cycle's
    chore commit), and the checkout may even be a bench branch.  Without this
    masking every ``--check`` would report a stale dashboard for a tree whose
    ledger, trend and versions are all perfectly up to date.

    Only values that the renderer copies verbatim from git are replaced, so a
    genuine content difference still shows up.
    """
    subject_forms = []
    for branch, sha, subject in provenances:
        forms = set()
        if subject:
            # The HTML renderer escapes the header, so a subject containing
            # ``"``/``&``/``<``/``>`` appears as ``&quot;``/``&amp;``/... in
            # index.html.  Masking only the raw form left every such subject
            # unmasked and made --check (and the six provenance tests) report a
            # perfectly fresh dashboard as stale.
            forms = {subject, subject[:_SUBJECT_WIDTH]}
            for form in list(forms):
                forms.add(html.escape(form))
                forms.add(html.escape(form, quote=False))
        subject_forms.append(forms)

    # Every subject goes first, for every provenance: a committed subject can
    # itself contain a later provenance's branch name (the dashboard records the
    # commit that was HEAD at publish time, e.g. ``release: cycle 144718
    # prerelease snapshot ...``).  Replacing the branch mid-loop rewrote that
    # older subject into ``<BRANCH>`` before its own form was tried, so the
    # truncated subject stayed in place and --check called a fresh dashboard
    # stale on every tree whose previous commit subject names the branch.
    for forms in subject_forms:
        for form in forms:
            if form:
                text = text.replace(form, "<SUBJECT>")
    for _, sha, _ in provenances:
        if sha:
            text = text.replace(sha, "<SHA>")
    for branch, _, _ in provenances:
        if branch:
            text = text.replace(branch, "<BRANCH>")
    return _TS_RE.sub("<TIMESTAMP>", text)


class MaskedJsonError(ValueError):
    """A committed JSON artifact could not be compared: bad JSON or not an object.

    ``--check`` must report a corrupt artifact as *stale*, with its path, instead
    of dying on a bare ``JSONDecodeError`` mid-comparison: the traceback names no
    file and skips the remaining staleness checks (see ``stale_derived_paths``).
    """


def _masked_json(blob: str, provenances: list[tuple[str, str, str]]) -> dict:
    """Parse, drop the render stamp, mask provenance, and re-serialise canonically."""
    try:
        data = json.loads(blob)
    except ValueError as exc:
        raise MaskedJsonError(f"not valid JSON ({exc})") from exc
    if not isinstance(data, dict):
        raise MaskedJsonError(f"expected a JSON object, got {type(data).__name__}")
    data.pop("generated_at", None)
    if isinstance(data.get("git"), dict):
        data["git"] = {"branch": "<BRANCH>", "head_sha": "<SHA>", "head_subject": "<SUBJECT>"}
    return json.loads(mask_volatile(json.dumps(data, sort_keys=True, ensure_ascii=False), provenances))


def committed_provenance() -> tuple[str, str, str]:
    """Provenance recorded *inside* the committed dashboard, if readable."""
    path = DASHBOARD / "dashboard.json"
    try:
        recorded = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return ("", "", "")
    if not isinstance(recorded, dict):
        # Legal JSON that is not an object (``[]``, ``"x"``) has no provenance
        # to mask; ``--check`` reports the file itself as unreadable elsewhere.
        return ("", "", "")
    recorded = recorded.get("git") or {}
    if not isinstance(recorded, dict):
        return ("", "", "")
    return (
        str(recorded.get("branch") or ""),
        str(recorded.get("head_sha") or ""),
        str(recorded.get("head_subject") or ""),
    )


def stale_dashboard_paths(provenances: list[tuple[str, str, str]]) -> list[str]:
    """Render the dashboard into a temp dir and diff it against the committed copy.

    Never writes into the working tree: that is the whole point of ``--check``.
    Both the current git provenance *and* the provenance embedded in the
    committed artifacts are masked -- a stale-looking header is not staleness.
    """
    provenances = [*provenances, committed_provenance()]
    stale: list[str] = []
    with tempfile.TemporaryDirectory(prefix="prelease-check-") as tmp:
        run([sys.executable, "benchmarks/make_dashboard.py", "--no-figs", "--out-dir", tmp])
        for name in DASHBOARD_FILES:
            rel = f"benchmarks/results/dashboard/{name}"
            fresh, committed = Path(tmp) / name, DASHBOARD / name
            if not committed.exists():
                stale.append(f"{rel} (missing)")
                continue
            if name.endswith(".json"):
                try:
                    same = _masked_json(fresh.read_text(), provenances) == _masked_json(
                        committed.read_text(), provenances
                    )
                except (OSError, MaskedJsonError) as exc:
                    stale.append(f"{rel} (unreadable: {exc})")
                    continue
            else:
                same = mask_volatile(fresh.read_text(), provenances) == mask_volatile(
                    committed.read_text(), provenances
                )
            if not same:
                stale.append(rel)
    return stale


def stale_live_paths(provenances: list[tuple[str, str, str]]) -> list[str]:
    """Do the committed live boards still match a fresh render of their inputs?"""
    provenances = [*provenances, committed_provenance()]
    missing = [
        f"benchmarks/results/dashboard/{name} (missing)"
        for name in LIVE_FILES
        if not (DASHBOARD / name).exists()
    ]
    if missing:
        return missing

    stale: list[str] = []
    with tempfile.TemporaryDirectory(prefix="prelease-live-") as tmp:
        for script in ("benchmarks/make_live_dashboard.py", "benchmarks/make_live_cycles.py"):
            run([sys.executable, script, "--out-dir", tmp])
        for name in LIVE_FILES:
            fresh = Path(tmp) / name
            committed = DASHBOARD / name
            if mask_volatile(fresh.read_text(), provenances) != mask_volatile(
                committed.read_text(), provenances
            ):
                stale.append(f"benchmarks/results/dashboard/{name}")
    return stale


def stale_registry_paths() -> list[str]:
    """Rebuild the gate registry in memory and byte-compare the committed copies.

    Deliberately *not* masked: unlike the dashboard, every byte of the registry
    is a function of the ledger and the archived evidence directories -- there is
    no clock and no git provenance in it, so a difference is real staleness.
    """
    fresh = gate_registry.render_artifacts(gate_registry.build_registry())
    stale: list[str] = []
    for name in REGISTRY_FILES:
        rel = f"benchmarks/results/{name}"
        committed = RESULTS / name
        if not committed.exists():
            stale.append(f"{rel} (missing)")
        elif committed.read_text() != fresh[name]:
            stale.append(rel)
    return stale


def stale_trend_paths() -> list[str]:
    """Render the trend report + figures into a temp dir and byte-compare.

    ``make_trend.py`` is the single writer of ``PERF_TREND.md`` and
    ``figs/perf_{trend,abs}.svg``; ``make_dashboard.py`` used to overwrite the
    last two with a different renderer, so ``--check`` compared neither and
    called a dashboard-rendered SVG "up to date".  Nothing is masked here: the
    report has no clock and no git provenance, so every differing byte is real
    staleness.  A mismatch reports both sizes instead of a bare path.
    """
    targets = [
        ("benchmarks/results/PERF_TREND.md", PERF_TREND, Path("PERF_TREND.md")),
        *(
            (f"benchmarks/results/figs/{name}", FIG_DIR / name, Path("figs") / name)
            for name in FIG_FILES
        ),
    ]
    stale: list[str] = []
    with tempfile.TemporaryDirectory(prefix="prelease-trend-") as tmp:
        run([sys.executable, "benchmarks/make_trend.py", "--out-dir", tmp])
        for rel, committed, fresh_rel in targets:
            fresh = Path(tmp) / fresh_rel
            if not committed.exists():
                stale.append(f"{rel} (missing)")
                continue
            fresh_bytes = fresh.read_bytes()
            committed_bytes = committed.read_bytes()
            if fresh_bytes != committed_bytes:
                stale.append(
                    f"{rel} (committed {len(committed_bytes)} B, renderer produces {len(fresh_bytes)} B)"
                )
    return stale


def stale_derived_paths(provenances: list[tuple[str, str, str]]) -> list[str]:
    """Every committed artifact that no longer matches its inputs."""
    return [
        *stale_live_paths(provenances),
        *stale_dashboard_paths(provenances),
        *stale_registry_paths(),
        *stale_trend_paths(),
    ]


def registry_blocks_publish(run_id: str, registry: dict) -> bool:
    """Would publishing this run bake its own invariant violation into the repo?

    Pre-existing violations (older, immutable ledger rows) are reported but do
    not block: the ledger is append-only, so they can never be repaired here and
    refusing to publish would wedge the cycle for good.
    """
    if not run_id or not registry:
        return False
    return run_id in registry.get("invariant", {}).get("violations", [])


PIN_TEST = ROOT / "tests" / "test_gate_registry.py"


def pinned_unstable_ids(path: Path | None = None) -> tuple[str, ...] | None:
    """The G4=false id set ``tests/test_gate_registry.py`` pins, or None.

    ``tests/test_gate_registry.py`` asserts ``derived == list(MEASURED_UNSTABLE)``
    with the order load-bearing, so that literal *is* the contract.  A publish
    that rewrites the registry without consulting it can leave the tree holding a
    registry its own test rejects -- and still exit 0 (191509).  Read the literal
    statically: importing the test would execute torch-pulling module code.

    None means "could not read it", which callers must treat as a refusal, not a
    pass: a missing pin is not evidence that the pin holds.
    """
    source = PIN_TEST if path is None else Path(path)
    try:
        tree = ast.parse(source.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue
        if not any(isinstance(t, ast.Name) and t.id == "MEASURED_UNSTABLE" for t in targets):
            continue
        value = node.value
        if not isinstance(value, ast.Tuple):
            return None
        ids: list[str] = []
        for element in value.elts:
            if not (isinstance(element, ast.Constant) and isinstance(element.value, str)):
                return None
            ids.append(element.value)
        return tuple(ids)
    return None


def unstable_pin_problem(registry: dict, pinned: tuple[str, ...] | None = None) -> str | None:
    """Would publishing this registry leave ``MEASURED_UNSTABLE`` stale?

    The derived set is exactly what the pin test derives: entries whose
    ``structural_g4`` is ``False``, in registry order.  ``null`` is not ``False``,
    so appending a ``no_gate`` row can never trip this.
    """
    if pinned is None:
        pinned = pinned_unstable_ids()
    relative = PIN_TEST.relative_to(ROOT) if PIN_TEST.is_relative_to(ROOT) else PIN_TEST
    if pinned is None:
        return (
            f"! cannot read MEASURED_UNSTABLE from {relative}; "
            "refusing to write a registry no pin test can judge"
        )
    derived = [row["run_id"] for row in registry.get("entries", []) if row["structural_g4"] is False]
    if derived == list(pinned):
        return None
    pinned_only = [run_id for run_id in pinned if run_id not in derived]
    derived_only = [run_id for run_id in derived if run_id not in pinned]
    lines = [
        f"! unstable pin drift: {relative} pins {len(pinned)} ids, "
        f"this ledger derives {len(derived)}",
    ]
    if pinned_only:
        lines.append("!   pinned but not derived: " + ", ".join(pinned_only))
    if derived_only:
        lines.append("!   derived but not pinned: " + ", ".join(derived_only))
    if not pinned_only and not derived_only:
        lines.append("!   same ids, different order (the assertion is order-sensitive)")
    lines.append("! refusing to write GATE_REGISTRY.md/gate_registry.json; update the literal to:")
    lines.append("MEASURED_UNSTABLE = (")
    lines.extend(f'    "{run_id}",' for run_id in derived)
    lines.append(")")
    return "\n".join(lines)


def sparkline(values: list[float]) -> str:
    """Compact ASCII view of the perf_index history for terminal summaries."""
    clean = [v for v in values if v is not None]
    if not clean:
        return ""
    lo, hi = min(clean), max(clean)
    span = (hi - lo) or 1.0
    out = []
    for value in values:
        if value is None:
            out.append("·")
            continue
        index = int(round((value - lo) / span * (len(SPARK) - 1)))
        out.append(SPARK[max(0, min(len(SPARK) - 1, index))])
    return "".join(out)


def violation_before_freeze(registry: dict) -> str | None:
    """Name the cycle ``version_snapshot --latest`` is about to freeze, when its
    ledger row is a G4 invariant violation, else ``None``.

    ``registry_blocks_publish`` decides on the row ``--run-id`` names, but the
    freeze picks its own target: the newest accepted cycle that has no bundle.
    Those are usually the same cycle and need not be, so a violating row could be
    handed an immutable ``vNNN`` that no later run can take back -- and
    ``--no-registry`` would skip the only check that would have seen it.  The
    dry run is the same call step 1 makes, so the verdict is about the bundle
    that is actually about to be written.
    """
    violations = registry.get("invariant", {}).get("violations", [])
    if not violations:
        return None
    try:
        result = version_snapshot.snapshot(
            ledger_dir=LEDGER, versions_dir=VERSIONS, latest_only=True, dry_run=True
        )
    except version_snapshot.BundleError:
        return None  # step 1 and unfrozen_bundles() already refuse this archive
    for item in result["created"]:
        if item["run_id"] in violations:
            return item["run_id"]
    return None


def published_tree_problem_before_freeze() -> str | None:
    """Name the foreign tree the cycle ``version_snapshot --latest`` would freeze.

    ``run_tree_problem`` asks the question about the row ``--run-id`` names, and
    the freeze picks its own target.  The dry run is the same call step 1 makes,
    so the verdict is about the bundle that is actually about to be written.
    """
    try:
        result = version_snapshot.snapshot(
            ledger_dir=LEDGER, versions_dir=VERSIONS, latest_only=True, dry_run=True
        )
    except version_snapshot.BundleError:
        return None  # step 1 and unfrozen_bundles() already refuse this archive
    for item in result["created"]:
        path = gate_pytest_path(item["run_id"])
        if not path.is_file():
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        problem = published_tree_problem(record)
        if problem is not None:
            return f"{_shown(path)} {problem}"
    return None


def proposal_approval_mismatch(run_id: str) -> str | None:
    """Why the row's proposal is not the one its decision file approved.

    The ledger row is what the archive cites as the TL's approval -- registry,
    trend, dashboard and every later audit repeat its ``proposal_id`` -- while
    ``gates/<run_id>/proposals_decision.json`` is the record of what was actually
    approved.  Nothing compared the two, so a row could name a proposal the
    decision file never approved and the publication would still certify it.

    Only a mismatch is an answer: a cycle that filed no decision file (a
    bookkeeping round), or one whose file records no approved id, has nothing to
    bind, and an artifact this tool cannot parse is ledger_integrity's and
    check_evidence's turf rather than a second, quieter refusal here.
    """
    decision_path = GATES / run_id / "proposals_decision.json"
    row_path = LEDGER / f"{run_id}.json"
    if not decision_path.is_file():
        return None
    try:
        decision = json.loads(decision_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        # Present but unreadable is not "nothing to bind": the evidence that the
        # cited approval was granted is gone, and the row would be published as
        # approved on the strength of a file nobody can open.  Same reading the
        # release loaders take (155005/160004) and the evidence column now takes.
        return f"gates/{run_id}/proposals_decision.json cannot be read ({exc})"
    if not isinstance(decision, dict):
        return f"gates/{run_id}/proposals_decision.json is not a decision record"
    try:
        row = json.loads(row_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None  # ledger_integrity owns an unreadable row
    if not isinstance(row, dict):
        return None
    approved_field = decision.get("approved")
    if approved_field and not isinstance(approved_field, dict):
        # ``"approved": "<id>"`` is the obvious hand-written shape, and reading
        # ``.get("id")`` off it used to raise ``AttributeError`` from inside the
        # archive scan below -- which runs unconditionally, so one malformed file
        # took down every later publish (``--check`` included) with a traceback
        # naming neither the run nor the file.  Refuse it in the words :443
        # already uses for a non-object record.  Falsy non-objects stay on the
        # old path on purpose: the refusal set is exactly the set that crashed,
        # so no archived decision file (0/771 hold a truthy non-object) changes
        # behaviour.
        return f"gates/{run_id}/proposals_decision.json is not a decision record"
    approved = approved_id(decision, run_id)
    if not isinstance(approved, str) or not approved:
        return None
    cited = str(row.get("proposal_id") or "")
    if cited == approved:
        return None
    return (
        f"ledger row {run_id} cites proposal {cited or '(blank)'} but "
        f"gates/{run_id}/proposals_decision.json approved {approved}"
    )


def archive_proposal_mismatches() -> list[str]:
    """Every archived row whose cited approval its decision file never recorded.

    0e refuses this for the row being published.  The archive itself can already
    hold one -- 151003 cites ``profile-attribution`` where its decision file
    approved ``151003-profile-attribution`` -- and the ledger is append-only, so
    no publish can repair it.  Reporting it on every run is what keeps the defect
    visible instead of buried in a row nothing re-reads; it is deliberately not a
    refusal, because a ledger that cannot be corrected must not wedge the cycle.
    """
    if not LEDGER.is_dir():
        return []
    return [msg for msg in (proposal_approval_mismatch(p.stem) for p in sorted(LEDGER.glob("*.json"))) if msg]


#: A gate record names the commit its tests ran on in one of these fields.
#: ``check_evidence`` A314 audits exactly these three (and the same five inside
#: ``published``); ``tests/test_prelease_publish_run_tree.py`` pins the two
#: lists together so the stamp and the arm cannot drift apart.
RUN_TREE_FIELDS = ("head", "run_head", "final_head")

#: The block :func:`stamp_run_tree` writes back, next to the claim it backs.
#: Only ``PUBLISHED_CLAIM_FIELDS`` inside it are read as claims: ``final_tree``
#: is a *tree* object and ``refs_containing`` is the answer, neither of which a
#: ref can reach, so treating them as commits would invent a false positive.
PUBLISHED_BLOCK = "published"
PUBLISHED_CLAIM_FIELDS = ("head", "run_head", "final_head", "data_commit", "published_commit")

#: Stamped into the block so a later reader can tell these fields came from git
#: at publish time rather than from someone's editor.
RUN_TREE_CONTRACT = "run-tree-sha/1"

_SHA_RE = re.compile(r"[0-9a-fA-F]{7,40}")


def gate_pytest_path(run_id: str, gates_dir: Path | None = None) -> Path:
    """``gates/<run_id>/pytest.json``, the record the run-tree SHA lives in."""
    base = GATES if gates_dir is None else Path(gates_dir)
    return base / run_id / "pytest.json"


def _shown(path: Path) -> str:
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def _write_text_atomic(path: Path, text: str) -> None:
    """Publish ``text`` at ``path``: the old bytes or the new ones, never a prefix.

    ``path.write_text`` truncates and then writes in place, which is fine for a
    file this tool also renders from scratch but not for the gate record it
    *rewrites*: a crash, SIGKILL or ENOSPC mid-write leaves a truncated
    ``gates/<run>/pytest.json`` that nothing rebuilds, that ``stamp_run_tree``
    itself refuses to publish on the next attempt (``return 1`` at the call
    site), and that ``git add -A benchmarks`` would sweep into the publish
    commit because ``benchmarks/results/`` is a derived root.

    The bytes are therefore staged in a temporary file in the *same* directory
    (same filesystem, so the publish is one atomic step), flushed and fsynced,
    and only then moved onto the final name with ``os.replace`` -- the same
    shape as ``record_ledger._write_entry`` and the ``versions/vNNN`` bundle
    publish.  Nothing about the success path changes: the bytes written are
    exactly ``text``, and a failure still raises (it is not swallowed into a
    ``(changed, why)`` return, which would let a publish run complete without
    the run-tree SHA it promised to record).
    """
    # ``mkstemp`` files are 0600; a gate record is world-readable today and the
    # publish commit is shared evidence, so keep the destination's mode (or the
    # 0644 a plain ``write_text`` would have produced for a new file).
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    staged = tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp", delete=False
    )
    try:
        with staged as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(staged.name, mode)
        os.replace(staged.name, path)
    except BaseException:
        try:
            os.unlink(staged.name)
        except OSError:
            pass
        raise


def run_tree_claims(record) -> list[tuple[str, str]]:
    """``(field, sha)`` pairs a gate record names as the tree its tests ran on."""
    if not isinstance(record, dict):
        return []
    claims: list[tuple[str, str]] = []
    for field in RUN_TREE_FIELDS:
        value = record.get(field)
        if isinstance(value, str) and _SHA_RE.fullmatch(value.strip()):
            claims.append((field, value.strip()))
    block = record.get(PUBLISHED_BLOCK)
    if isinstance(block, dict):
        for field in PUBLISHED_CLAIM_FIELDS:
            value = block.get(field)
            if isinstance(value, str) and _SHA_RE.fullmatch(value.strip()):
                claims.append((f"{PUBLISHED_BLOCK}.{field}", value.strip()))
    return claims


#: Roots a publish commit may legitimately add on top of the tested tree: the
#: renders :func:`is_derived_artifact` owns, plus the runbook prose that records
#: the cycle.  Everything else a reader could re-run is source.
PUBLICATION_PROSE_ROOT = "docs/"


def publication_owned(path: str) -> bool:
    """Whether publication itself writes ``path``, i.e. not a source edit."""
    return is_derived_artifact(path) or path.startswith(PUBLICATION_PROSE_ROOT)


def _resolve_commit(sha: str) -> str | None:
    """The full commit ``sha`` names, or ``None`` when git cannot resolve it."""
    if not isinstance(sha, str) or not sha.strip():
        return None
    out = git("rev-parse", "--verify", "--quiet", f"{sha.strip()}^{{commit}}", check=False)
    return out.strip() or None


def source_drift_problem(record, head: str) -> str | None:
    """Why ``head`` is not the source tree the record's tests ran on.

    ``published`` records which commit was stamped at publish time, and 0f makes
    every sha the record names reachable -- but reachable is not the same
    question as *tested*.  Publication happens after the gate, so the publish
    HEAD is normally one or two commits of artifacts and runbook prose on top of
    the tested tree; nothing checked that those commits stayed inside what
    publication owns, so a source edit made after the run (or an amend that
    replaced the measured file) could be stamped ``final_head`` and shipped as
    the certified tree.  The archive shows what the honest shape looks like: of
    the records carrying a ``published`` block, every ``run_head..final_head``
    diff lands in ``benchmarks/results/``, ``benchmarks/ledger/``,
    ``benchmarks/figs/``, ``benchmarks/PERF_TREND.md`` or ``docs/`` -- so a
    disagreement on any other path is the drift this refuses.

    Degradation is deliberate and matches 0f: a record with no ``run_head``/
    ``head``, one whose sha git cannot resolve, or a ``git diff`` that fails,
    keeps today's verdict rather than inventing an accusation.  A run whose
    tested tree is a *parent* of ``head`` yields an empty diff and passes, which
    is the ordinary case.
    """
    tested = None
    for field in ("run_head", "head"):
        value = record.get(field) if isinstance(record, dict) else None
        tested = _resolve_commit(value)
        if tested is not None:
            break
    if tested is None:
        return None
    published = _resolve_commit(head)
    if published is None or published == tested:
        return None
    diff = git("diff", "--name-only", tested, published, check=False)
    if not isinstance(diff, str):
        return None
    drifted = [line for line in diff.splitlines() if line.strip() and not publication_owned(line.strip())]
    if not drifted:
        return None
    shown = ", ".join(drifted[:4]) + (f", +{len(drifted) - 4} more" if len(drifted) > 4 else "")
    return (
        f"records its tests on {tested[:8]} but HEAD {published[:8]} changes {len(drifted)} "
        f"path(s) the publish does not own ({shown}); a gate certifies the source it "
        "measured, so a tree that moved after the run has to be re-gated before it is "
        "stamped as the certified one"
    )


def _refs_containing(sha: str) -> list[str] | None:
    """Every ref that can reach ``sha``, or ``None`` when git cannot answer.

    ``for-each-ref`` with no pattern lists all of ``refs/``, which is the same
    question ``git rev-list --all`` answers.  The ``None`` half matters: a
    ``git`` that fails prints nothing, and "no ref reaches it" must never be
    inferred from an empty answer git did not give.
    """
    proc = run(["git", "for-each-ref", "--contains", sha, "--format=%(refname)"], check=False)
    if proc.returncode != 0:
        return None
    return sorted(line for line in proc.stdout.splitlines() if line)


def _claim_problem(sha: str) -> str | None:
    """Why ``sha`` cannot be the commit a published record names."""
    if run(["git", "cat-file", "-e", f"{sha}^{{commit}}"], check=False).returncode != 0:
        return f"names {sha}, which is not a commit in this repository"
    refs = _refs_containing(sha)
    if refs is None:
        return f"names {sha}, and git could not say which refs reach it"
    if not refs:
        return (
            f"names {sha}, which no ref reaches (the object still exists, but "
            "nothing points at it: an amend, rebase or squash left it behind)"
        )
    return None


def run_tree_stamp(head: str | None = None) -> tuple[dict | None, str | None]:
    """The ``published`` fields for ``head``, or ``(None, why)`` if unknowable.

    ``head`` defaults to ``git rev-parse HEAD`` -- the tree whose run the record
    reports, at the moment of publication.  The publish commit is written
    *after* this, so it is this commit's child and the SHA stays reachable from
    the branch for good; 105523 amended after the run instead, which is how its
    ``head``/``run_head``/``final_head`` ended up naming a commit no ref holds.

    A HEAD no ref reaches (detached, or a commit built nowhere) is refused
    rather than stamped: the block exists to be checkable, and a value a reader
    cannot check out certifies nothing.
    """
    head = head or git("rev-parse", "HEAD", check=False)
    if not head:
        return None, "HEAD does not resolve to a commit (no .git, or an unborn branch)"
    if run(["git", "cat-file", "-e", f"{head}^{{commit}}"], check=False).returncode != 0:
        return None, f"HEAD {head} is not a commit object"
    refs = _refs_containing(head)
    if refs is None:
        return None, f"git could not say which refs reach HEAD {head}"
    if not refs:
        return None, (
            f"HEAD {head} is not reachable from any ref (detached HEAD, or a commit "
            "nothing points at): the record would name a tree no reader can check out"
        )
    tree = git("rev-parse", f"{head}^{{tree}}", check=False)
    return {
        "contract": RUN_TREE_CONTRACT,
        "final_head": head,
        "final_tree": tree,
        "refs_containing": refs,
    }, None


def _peeled_tree(rev: str) -> str | None:
    """The tree id ``rev`` peels to, or ``None`` when git cannot peel it.

    ``--verify`` is load-bearing: plain ``git rev-parse <expr>^{tree}`` echoes an
    expression it cannot resolve instead of failing, so a blob or an unknown id
    would come back looking like a tree and turn a degradation case into a false
    refusal.
    """
    out = git("rev-parse", "--verify", f"{rev}^{{tree}}", check=False)
    if len(out) != 40 or not _SHA_RE.fullmatch(out):
        return None
    return out


def published_tree_problem(record) -> str | None:
    """Why a record's ``published`` pair does not describe one commit's tree.

    :func:`run_tree_stamp` derives ``final_head`` and ``final_tree`` together and
    every reader has since treated the pair as one fact, but nothing compared the
    two halves: reachability (:func:`_claim_problem`) asks whether each named
    object exists and is reachable, and :func:`source_drift_problem` compares the
    *commits* it can see.  A record naming a real, reachable commit beside a real,
    reachable tree that belongs to a different commit therefore passes both, and
    ``final_tree`` is exactly the field a reader reaches for when the counts need
    a tree to be re-run on (``ledger/051401.json:12`` is the hand-edit precedent
    for a ``published`` block being edited after the fact).

    Read the record as it stands, never the merged/stamped view 0g is about to
    write: a bad pair that publication would silently repair is still a claim
    somebody made, and repairing it destroys the evidence of the claim -- the
    rule ``test_a_stale_published_head_cannot_be_overwritten_into_a_pass`` pins.

    Degradation is deliberate, exactly like 0f's: a prose or abbreviated
    ``final_tree``, a pre-contract block (``gates/121851`` has neither field), a
    value git cannot resolve, and a value that resolves to a non-tree (a blob)
    all keep today's verdict.  Those are reachability's and A314's questions, and
    a second quieter refusal here would only make the same defect digestible
    twice.
    """
    if not isinstance(record, dict):
        return None
    block = record.get(PUBLISHED_BLOCK)
    if not isinstance(block, dict):
        return None
    head = block.get("final_head")
    tree = block.get("final_tree")
    if not (isinstance(head, str) and isinstance(tree, str)):
        return None
    head, tree = head.strip(), tree.strip()
    if not (_SHA_RE.fullmatch(head) and _SHA_RE.fullmatch(tree)):
        return None
    head_tree = _peeled_tree(head)
    declared_tree = _peeled_tree(tree)
    if head_tree is None or declared_tree is None:
        return None
    if head_tree.lower() == declared_tree.lower():
        return None
    return (f"published.final_tree {tree} is not the tree of published.final_head "
            f"{head} ({head} is {head_tree})")


def run_tree_problem(run_id: str, gates_dir: Path | None = None, head: str | None = None) -> str | None:
    """Why this run's record cannot be published, or ``None`` when it can.

    0f refuses this for the run ``--run-id`` names: every commit its record
    claims -- the hand-written ``head``/``run_head``/``final_head`` *and* the
    five inside ``published`` -- has to be a commit some ref reaches, and the
    stamp about to be written counts as a claim too.  Checked against the record
    as it stands *and* as it will stand, so re-publishing cannot overwrite a bad
    ``final_head`` with a good one and lose the evidence of it.

    Deliverable-only refusal, like 0e: the archive already holds such rows
    (101251, 105523) and the ledger is append-only, so a bare refusal to publish
    at all would wedge the cycle.  ``check_evidence`` A314 reports them instead.

    Reachability is not the whole question: the record's ``run_head`` names the
    source the gate measured, and the stamp about to be written names HEAD.  A
    post-run commit that stays inside what publication owns (the renders and the
    runbook prose) leaves the tested source intact and is what every archived
    publish looks like; a post-run *source* edit means the tree being certified
    is not the tree that was measured, so :func:`source_drift_problem` refuses
    it rather than stamp a gate over code the gate never ran.

    The pair 0g stamps is a claim as well: :func:`published_tree_problem` refuses
    a record whose ``published.final_tree`` is not the tree of its
    ``published.final_head``.  That one is read on the record as it *stands*,
    never on the merged view: the stamp rewrites both halves from HEAD, so a bad
    pair checked only after merging would be laundered into a pass -- the same
    reason a stale ``final_head`` cannot be overwritten into one.

    A gate dir with no ``pytest.json``, or one that does not parse, is not this
    check's turf -- ledger_integrity and A314 own those, and a second quieter
    refusal here would only make the same defect digestible twice.
    """
    path = gate_pytest_path(run_id, gates_dir)
    if not path.is_file():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict):
        return None
    stamp, why = run_tree_stamp(head)
    if stamp is None:
        return f"{_shown(path)}: {why}"
    effective = dict(record)
    block = record.get(PUBLISHED_BLOCK)
    merged = dict(block) if isinstance(block, dict) else {}
    merged.update({key: value for key, value in stamp.items() if key != "contract"})
    merged["contract"] = stamp["contract"]
    effective[PUBLISHED_BLOCK] = merged
    order: list[str] = []
    fields: dict[str, list[str]] = {}
    for field, sha in [*run_tree_claims(record), *run_tree_claims(effective)]:
        key = sha.lower()
        if key not in fields:
            fields[key] = []
            order.append(key)
        if field not in fields[key]:
            fields[key].append(field)
    for key in order:
        problem = _claim_problem(key)
        if problem is not None:
            return f"{_shown(path)} ({', '.join(fields[key])}) {problem}"
    pair = published_tree_problem(record)
    if pair is not None:
        return f"{_shown(path)} {pair}"
    drift = source_drift_problem(record, merged["final_head"])
    if drift is not None:
        return f"{_shown(path)} {drift}"
    return None


# --------------------------------------------------------------------------- #
# Text-fidelity helpers (cycle 171344): re-serialise only the block this tool
# owns.  ``stamp_run_tree`` used to rewrite the whole record with a hard-coded
# ``indent=1``, so an author's ``indent=2`` file was fully reflowed by a 4-field
# stamp.  These helpers sniff the author's exact byte style and splice the
# ``published`` member in place, preserving every other byte.
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class RecordStyle:
    indent: int | None
    ensure_ascii: bool
    sort_keys: bool
    trailing_newline: bool
    compact: bool = False

    def dumps(self, record) -> str:
        sep = (",", ":") if self.compact else None
        text = json.dumps(
            record,
            indent=self.indent,
            ensure_ascii=self.ensure_ascii,
            sort_keys=self.sort_keys,
            separators=sep,
        )
        return text + ("\n" if self.trailing_newline else "")


def _style_candidates():
    for ensure_ascii in (False, True):
        for sort_keys in (False, True):
            for indent in (1, 2, 4, None):
                yield RecordStyle(indent, ensure_ascii, sort_keys, True)
                yield RecordStyle(indent, ensure_ascii, sort_keys, False)
            yield RecordStyle(None, ensure_ascii, sort_keys, True, compact=True)
            yield RecordStyle(None, ensure_ascii, sort_keys, False, compact=True)


def record_style(raw: str) -> RecordStyle:
    """The exact ``dumps`` style that reproduces ``raw``, else a sniffed fallback."""
    data = json.loads(raw)
    for style in _style_candidates():
        if style.dumps(data) == raw:
            return style
    lines = raw.splitlines()
    indent = None
    for line in lines[1:3]:
        stripped = line.lstrip(" ")
        width = len(line) - len(stripped)
        if stripped:
            indent = width or None
            break
    return RecordStyle(
        indent=indent,
        ensure_ascii=not any(ord(ch) > 127 for ch in raw),
        sort_keys=False,
        trailing_newline=raw.endswith("\n"),
    )


def _skip_ws(text: str, i: int) -> int:
    while i < len(text) and text[i] in " \t\r\n":
        i += 1
    return i


def _string_end(text: str, i: int) -> int:
    i += 1
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == '"':
            return i + 1
        i += 1
    raise ValueError("unterminated string")


def _value_end(text: str, i: int) -> int:
    i = _skip_ws(text, i)
    ch = text[i]
    if ch == '"':
        return _string_end(text, i)
    if ch in "[{":
        depth = 0
        while i < len(text):
            ch = text[i]
            if ch == '"':
                i = _string_end(text, i)
                continue
            if ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
                if depth == 0:
                    return i + 1
            i += 1
        raise ValueError("unbalanced container")
    while i < len(text) and text[i] not in ",]} \t\r\n":
        i += 1
    return i


def _top_level_members(text: str):
    """``[(key, key_start, value_start, value_end)]`` for the root object."""
    i = _skip_ws(text, 0)
    if i >= len(text) or text[i] != "{":
        raise ValueError("not an object")
    i += 1
    members = []
    while True:
        i = _skip_ws(text, i)
        if i >= len(text):
            raise ValueError("unterminated object")
        if text[i] == "}":
            return members
        if text[i] == ",":
            i += 1
            continue
        if text[i] != '"':
            raise ValueError(f"expected key at {i}")
        key_start = i
        i = _string_end(text, i)
        key = json.loads(text[key_start:i])
        i = _skip_ws(text, i)
        if text[i] != ":":
            raise ValueError("expected ':'")
        i = _skip_ws(text, i + 1)
        value_start = i
        i = _value_end(text, i)
        members.append((key, key_start, value_start, i))


def _column(text: str, pos: int) -> int:
    return pos - (text.rfind("\n", 0, pos) + 1)


def _render_value(value, style: RecordStyle, base_column: int) -> str:
    body = json.dumps(
        value,
        indent=style.indent,
        ensure_ascii=style.ensure_ascii,
        sort_keys=style.sort_keys,
    )
    if style.indent is None or "\n" not in body:
        return body
    lines = body.split("\n")
    pad = " " * base_column
    return lines[0] + "\n" + "\n".join(pad + line for line in lines[1:])


def render_stamped(raw: str, record, block) -> str:
    """The record's bytes with only its top-level ``published`` member changed."""
    style = record_style(raw)
    try:
        members = _top_level_members(raw)
        for key, key_start, value_start, value_end in members:
            if key == PUBLISHED_BLOCK:
                rendered = _render_value(block, style, _column(raw, key_start))
                return raw[:value_start] + rendered + raw[value_end:]
        rendered = _render_value(
            block, style, _column(raw, members[-1][1]) if members else 0
        )
        if not members:
            close = raw.rindex("}")
            return raw[:close] + '"published": ' + rendered + raw[close:]
        last_end = members[-1][3]
        if style.indent is None:
            # single-line author document: stay on that line
            return raw[:last_end] + ', "published": ' + rendered + raw[last_end:]
        key_column = _column(raw, members[-1][1])
        return (
            raw[:last_end]
            + ",\n"
            + " " * key_column
            + '"published": '
            + rendered
            + raw[last_end:]
        )
    except (ValueError, IndexError):
        return style.dumps(record)


def stamp_run_tree(run_id: str, gates_dir: Path | None = None, head: str | None = None) -> tuple[list[str], str | None]:
    """Record the published tree in the gate record; ``(changed fields, why)``.

    Idempotent: a second publish of the same head rewrites nothing, so the
    stamp does not dirty the tree on a retry.  Everything else in the file --
    the note, the flake block, a hand-written ``published.status`` -- is left
    exactly as it was: this tool may only add what it can derive from git.
    """
    path = gate_pytest_path(run_id, gates_dir)
    if not path.is_file():
        return [], None
    try:
        raw = path.read_text(encoding="utf-8")
        record = json.loads(raw)
    except (OSError, ValueError) as exc:
        return [], f"{_shown(path)} cannot be read ({exc})"
    if not isinstance(record, dict):
        return [], f"{_shown(path)} is not a gate record"
    stamp, why = run_tree_stamp(head)
    if stamp is None:
        return [], f"{_shown(path)}: {why}"
    block = record.get(PUBLISHED_BLOCK)
    merged = dict(block) if isinstance(block, dict) else {}
    merged.update({key: value for key, value in stamp.items() if key != "contract"})
    merged["contract"] = stamp["contract"]
    if merged == block:
        return [], None
    changed = sorted(key for key in stamp if merged.get(key) != (block or {}).get(key))
    record[PUBLISHED_BLOCK] = merged
    _write_text_atomic(path, render_stamped(raw, record, merged))
    return changed, None


#: The projections publish renders from the ledger, i.e. the files a cycle never
#: authors itself.  Narrower than :func:`is_derived_artifact` on purpose: that
#: predicate also owns ``benchmarks/ledger/`` and the round's own
#: ``gates/<run_id>/`` artifacts, which are exactly what a record must declare.
PUBLICATION_PROJECTION_PREFIXES = (
    "benchmarks/results/dashboard/",
    "benchmarks/results/figs/",
    "benchmarks/results/versions/",
)
PUBLICATION_PROJECTION_FILES = (
    "benchmarks/results/GATE_REGISTRY.md",
    "benchmarks/results/PERF_TREND.md",
    "benchmarks/results/gate_registry.json",
)


def is_projection(path: str) -> bool:
    """Whether publish renders ``path`` from the ledger rather than a cycle."""
    return path.startswith(PUBLICATION_PROJECTION_PREFIXES) or path in PUBLICATION_PROJECTION_FILES


def status_entries(porcelain: str) -> list[str]:
    """The paths in ``git status --porcelain`` output, renames as both sides.

    Every publisher reader of ``git status`` goes through here because the first
    line is a trap: ``git()`` strips its stdout, so ``" M path"`` arrives as
    ``"M path"`` -- one character short of the ``XY <path>`` layout, and a
    reader that slices ``line[3:]`` silently drops that path.  Two readers used
    to slice on their own and both lost the first dirty file: the projection
    stamp reported 8 projections where the tree had 9 (``GATE_REGISTRY.md`` was
    the first line), and ``commit_sweep_violations`` would have adopted the
    first foreign file instead of refusing the commit.

    A stripped first line is repaired only when the shape says so: a status
    character, a space, and then a path character.  A genuinely staged
    ``"M  path"`` (worktree clean) has the separator in the third column and is
    left alone, so the repair cannot turn one status into another.

    Quoted paths (``"docs/a b.md"``) are unquoted; the escaping git adds for
    non-ASCII names is not decoded, because every caller compares paths to
    literal ASCII prefixes or asks git about them again.
    """
    out: list[str] = []
    for line in porcelain.splitlines():
        if len(line) >= 3 and line[0] != " " and line[1] == " " and line[2] != " " \
                and line[0] in " MADRCU?!":
            line = " " + line
        if len(line) < 4 or line[2] != " ":
            continue
        body = line[3:]
        candidates = body.split(" -> ", 1) if " -> " in body else [body]
        for candidate in candidates:
            path = candidate.strip().strip('"')
            if path:
                out.append(path)
    return out


def _dirty_paths(porcelain: str) -> list[str]:
    """The paths in ``git status --porcelain`` output, renames as both sides."""
    return status_entries(porcelain)


def stamp_regenerated_artifacts(
    run_id: str, gates_dir: Path | None = None, porcelain: str | None = None
) -> tuple[list[str], str | None]:
    """Record in the round's own record which projections publish just rewrote.

    A317 excludes publish-regenerated artifacts from what a ``changed_files``
    must cover, but it reads that exemption from the *record*
    (``scripts/check_evidence.py:19963``), so a record that never states the
    field is judged against paths its cycle could not have declared: ``085005``
    listed 16 paths and was told 9 were missing -- all nine of them projections
    this tool had just rendered from the ledger (``GATE_REGISTRY.md``,
    ``PERF_TREND.md``, six dashboard files, ``figs/perf_trend.svg``).

    The tool knows exactly what it wrote, so it states it: the record gains
    ``regenerated_artifacts_by_publish`` with the projection paths that are
    dirty right now, and the operator no longer has to guess.  Idempotent (a
    second publish of the same tree stamps the same list), and it never invents
    a path -- only projections actually present in ``git status``.

    ``(paths stamped, why)``; an unreadable or absent record is reported, not
    raised, because a publish must not fail over an advisory field.
    """
    gate_dir = (GATES if gates_dir is None else gates_dir) / run_id
    path = None
    for name in ("no_gate.json", "gate.json"):
        candidate = gate_dir / name
        if candidate.is_file():
            path = candidate
            break
    if path is None:
        return [], f"{_shown(gate_dir)} has no gate record to stamp"
    try:
        raw = path.read_text(encoding="utf-8")
        record = json.loads(raw)
    except (OSError, ValueError) as exc:
        return [], f"{_shown(path)} cannot be read ({exc})"
    if not isinstance(record, dict):
        return [], f"{_shown(path)} is not a gate record"
    if porcelain is None:
        porcelain = git("status", "--porcelain", check=False)
    projected = sorted({name for name in _dirty_paths(porcelain) if is_projection(name)})
    if not projected:
        return [], None
    if record.get("regenerated_artifacts_by_publish") == projected:
        return [], None
    record["regenerated_artifacts_by_publish"] = projected
    _write_text_atomic(path, json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    return projected, None


def unfrozen_bundles() -> list[str]:
    """Accepted cycles whose immutable ``versions/vNNN`` bundle is missing.

    ``--check`` used to shell out to ``version_snapshot.py --dry-run`` and only
    *print* what it said: a pending ``would create v011`` or a ``BundleError``
    refusal left the exit status at 0, so ``--check`` certified a tree green
    whose accepted cycle had no frozen evidence yet.  The gate re-derives the
    dry-run in process -- the subprocess output stays the human summary, never
    the verdict -- and reports one stale path per missing bundle.
    """
    try:
        result = version_snapshot.snapshot(
            ledger_dir=LEDGER, versions_dir=VERSIONS, latest_only=False, dry_run=True
        )
    except version_snapshot.BundleError as exc:
        detail = str(exc).replace(f"{VERSIONS}/", "").replace(f"{ROOT}/", "")
        return [f"benchmarks/results/versions (freeze refused: {detail})"]
    return [
        f"benchmarks/results/versions/{item['version']} "
        f"(missing: accepted run {item['run_id']} was never frozen)"
        for item in result["created"]
    ]


def read_ledger() -> list[dict]:
    """Chronological cycle records (same loader as the dashboard)."""
    return load_cycles(LEDGER)


def unrecorded_run(run_id: str, ledger_dir: Path | None = None) -> str | None:
    """Why ``run_id`` cannot be published, or ``None`` when its row is on disk.

    Everything published under a run id is read back later as that cycle's
    evidence: the gate registry, ``PERF_TREND.md``, the dashboard index and any
    frozen ``versions/vNNN`` bundle all name it.  Publishing for an id that has
    no ledger row therefore records work that never happened, and the absence
    used to be only a line of prose (``summarise``) behind exit 0 -- so
    ``--check`` certified the tree and ``--commit`` would commit artifacts for
    a nonexistent cycle.

    The binding is by exact filename ``<run_id>.json`` and by the ``run_id``
    field inside it, not by substring: a file that happens to contain the id
    (``172002-late.json``) is another cycle's evidence, and copying it under
    this run id is the substitution ``version_snapshot._ledger_path`` closed
    for the copier.  Both halves are refusals, never repairs.
    """
    directory = LEDGER if ledger_dir is None else ledger_dir
    path = directory / f"{run_id}.json"
    shown = f"{path.relative_to(ROOT)}" if path.is_relative_to(ROOT) else str(path)
    if not path.is_file():
        return f"no ledger file at {shown}"
    try:
        row = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return f"ledger file {shown} is unreadable: {exc}"
    if not isinstance(row, dict):
        return f"ledger file {shown} is not a JSON object"
    recorded = row.get("run_id")
    if recorded != run_id:
        return f"ledger file {shown} records run_id {recorded!r}, not {run_id!r}"
    return None


def gate_in_flight(path: Path) -> bool:
    """Whether ``path``'s marker declares a gate that is running *now*.

    ``run_gate`` writes ``in_flight.json`` before the gate starts and removes it
    in its ``finally`` *after* ``comparison.json`` lands, so a live directory
    legitimately holds both.  A directory whose runner died between those two
    points keeps the marker forever -- and if the crash came after the record
    was written but before the marker was cleared, the directory holds a
    finished gate record the ledger never heard of.  Skipping on ``.exists()``
    therefore turns that one crash into a permanent hole: the evidence is on
    disk, publication is the only thing that would have refused it, and the
    guard stays silent for good.

    ``check_evidence.in_flight_state`` owns the semantics -- a same-host pid
    that is gone proves death, ``min(ttl_s, 7200)`` bounds the positive side --
    and it degrades an unparseable payload to *mtime-live*.  That default is
    right for a scan that must never die on an artifact it classifies, but wrong
    here: a marker a crash truncated would still suppress the refusal for up to
    half an hour.  A marker ``run_gate`` writes always carries ``created_at``,
    so a payload without one is not evidence of a running gate.

    Death and ``created_at`` are the only evidence used; ``ttl_s`` alone cannot
    keep a marker alive past the reader's cap.  The import is one-way on
    purpose: ``check_evidence`` imports nothing from this repo, so there is no
    cycle to create.
    """
    marker = path / IN_FLIGHT
    try:
        payload = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(payload, dict) or not payload.get("created_at"):
        return False
    return check_evidence.in_flight_state(str(path))[0] == "live"


def unreadable_release_manifest(versions_dir: Path | None = None) -> str | None:
    """The first release manifest either board would refuse, or ``None``.

    ``make_dashboard.load_versions`` and ``make_live_dashboard.collect_seed``
    both read ``versions/vNNN/manifest.json`` and both now refuse one that is
    present but unusable, because a shipped release that cannot be read would
    otherwise vanish from the board and from the seed embedded in ``live.html``.
    Publication has to ask the same question *before* it writes: steps 1-3
    freeze the bundle, rewrite the registry and redraw the trend, and the boards
    only run as step 4, so the refusal used to arrive with half a publish
    already on disk.  Both calls are pure reads over a handful of small files,
    and neither prints on success.
    """
    directory = VERSIONS if versions_dir is None else versions_dir
    for read in (load_versions, make_live_dashboard.collect_seed):
        try:
            read(directory)
        except ValueError as exc:
            return f"{read.__module__}.{read.__name__}: {exc}"
    return None


def unrecorded_gate_dir(gates_dir: Path | None = None) -> str | None:
    """First archived gate directory whose cycle has no ledger row, or ``None``.

    Publishing derives the registry, the trend, the dashboard and any frozen
    ``versions/vNNN`` bundle *from the ledger*, so a gate directory the ledger
    never heard of is evidence that silently drops out of every artifact --
    the same "evidence for a cycle that does not exist" ``unrecorded_run``
    refuses for ``--run-id``, only on disk instead of in argv.  Order matters:
    ``record_ledger.py`` writes the row first, so the refusal points at the one
    command that fixes it.

    Direct children only: ``gates/aa_calibration/gate_aa3/comparison.json`` is
    calibration, not a cycle.  A directory whose marker declares a gate that is
    running *right now* is skipped -- refusing a publish because a colleague's
    gate is in flight would be a false alarm -- but only a live marker earns
    that, see :func:`gate_in_flight`.
    """
    directory = GATES if gates_dir is None else gates_dir
    if not directory.is_dir():
        return None
    for path in sorted(directory.iterdir()):
        if not path.is_dir() or RUN_DIR_RE.fullmatch(path.name) is None:
            continue
        if gate_in_flight(path):
            continue
        if not any((path / name).is_file() for name in GATE_EVIDENCE):
            continue
        if unrecorded_run(path.name) is not None:
            return path.name
    return None


def summarise(entries: list[dict], run_id: str | None) -> str:
    if not entries:
        return "ledger 为空：还没有任何优化轮次。"
    perf = []
    cumulative = 1.0
    for entry in entries:
        value = entry.get("perf_index")
        if entry.get("accepted") and value:
            cumulative *= float(value)
        perf.append(float(value) if value else None)

    accepted = sum(1 for e in entries if e.get("accepted"))
    measured = sum(1 for e in entries if e.get("perf_index"))
    latest = entries[-1]
    lines = [
        f"cycles {len(entries)} · accepted {accepted} · measured {measured} · 累计 {cumulative:.3f}×",
        f"perf_index  {sparkline(perf)}   ({min(v for v in perf if v):.3f}–{max(v for v in perf if v):.3f})",
    ]
    if run_id:
        hit = next((e for e in entries if e.get("run_id") == run_id), None)
        if hit is None:
            lines.append(f"run {run_id}: 未在 ledger 中找到（本轮可能未记账）")
        else:
            value = hit.get("perf_index")
            lines.append(
                f"run {run_id}: #{hit.get('n')} {hit.get('decision')} · "
                f"perf_index {'—' if not value else f'{float(value):.4f}'} · "
                f"{hit.get('proposal_id') or '—'}"
            )
    lines.append(
        f"latest: #{latest.get('n')} {latest.get('run_id')} · {latest.get('decision')}"
        f" · {latest.get('stamp')}"
    )
    return "\n".join(lines)


#: Paths ``--commit`` is allowed to stage: the derived artifacts this tool renders.
#: Anything else under ``benchmarks/`` is source (``make_trend.py``,
#: ``make_live_dashboard.py``, ``bench_gate.py``, ``golden/`` ...) and a cycle that
#: edits it must say so in its own commit.
DERIVED_ROOTS = ("benchmarks/results/", "benchmarks/ledger/", "benchmarks/figs/")
DERIVED_FILES = ("benchmarks/PERF_TREND.md",)


#: The one root whose children are owned *per cycle*: ``benchmarks/results/gates/``
#: holds one subdirectory per ``run_id``, and a cycle owns only its own.  Every
#: other derived root is a single global projection (the trend, the registry, the
#: dashboard, the figures) that each publish legitimately re-renders whole.
GATE_ROOT = "benchmarks/results/gates/"


def is_derived_artifact(path: str, run_id: str | None = None) -> bool:
    """Whether ``path`` is an artifact this tool renders, optionally for ``run_id``.

    ``run_id`` deliberately defaults to ``None`` -- "no cycle named, so own the
    whole derived tree", today's verdict -- because this predicate also answers
    the broader question ``publication_owned`` asks (does publication itself write
    this path?), and a freeze that names no run must not start refusing its own
    renders.  When a run *is* named, gate evidence is narrowed to that run's own
    directory: an in-progress ``gates/<other-run>/`` belongs to the cycle that is
    still writing it, and sweeping it into this cycle's publish commit would move
    another cycle's half-written evidence under a message that claims to publish
    this one's artifacts.  The run whose evidence is being published always names
    itself, so its own directory stays owned (the ordinary case: the publish
    commit of ``d6b79fe0`` ships ``gates/023039/``).
    """
    if path.startswith(GATE_ROOT):
        parts = path.split("/")
        # <GATE_ROOT><run_id>/<file>... -- "." and ".." never appear in porcelain
        # output, and a path shallower than that names no cycle to compare, so it
        # keeps today's verdict instead of becoming an unexplained violation.
        if len(parts) > 4 and parts[3]:
            return run_id is None or parts[3] == run_id
        return True
    return path.startswith(DERIVED_ROOTS) or path in DERIVED_FILES


def commit_sweep_violations(porcelain: str, run_id: str | None = None) -> list[str]:
    """Dirty paths that ``--commit`` would sweep but does not own.

    ``--commit`` stages with ``git add -A benchmarks``, i.e. the whole subtree.  A
    working tree that also carries an in-progress edit to a *source* file under
    ``benchmarks/`` therefore ends up inside the "publish artifacts" commit: run
    209999's publish commit swept a half-written ``benchmarks/make_trend.py``, and
    the commit message gives a reader no reason to look at it.  The tool knows
    exactly which paths it renders, so anything else dirty is refused instead of
    silently adopted -- a publish commit should contain artifacts and nothing else.

    ``porcelain`` is ``git status --porcelain`` output: ``XY <path>``, with renames
    as ``XY <old> -> <new>`` (both sides are judged) and paths possibly quoted.

    ``run_id`` narrows the *gate evidence* half of the owned set to that cycle's
    own directory (see :func:`is_derived_artifact`); ``None`` keeps the whole
    derived tree owned, which is what every pre-existing caller asks for.
    """
    return sorted(
        {path for path in status_entries(porcelain) if not is_derived_artifact(path, run_id)}
    )


def push_branch_refusal(current_branch: str | None) -> str | None:
    """Why ``--push`` must be refused on this branch, or ``None`` when allowed.

    ``--push`` runs ``git push origin prerelease``, which pushes whatever *SHA*
    HEAD is: from a cycle branch that fast-forwards ``origin/prerelease`` onto a
    ``bench-dev-improved-*`` commit, silently publishing an unmerged candidate.
    Only a literal ``prerelease`` checkout may push; a detached HEAD and an empty
    probe are refused too, because neither can be shown to be prerelease.
    """
    if current_branch == "prerelease":
        return None
    if not current_branch or current_branch == "HEAD":
        shown = "detached HEAD"
    else:
        shown = f"branch {current_branch}"
    return (
        f"refusing to push: HEAD is on {shown}, not prerelease. --push would "
        "fast-forward origin/prerelease onto these commits; merge to prerelease "
        "first, or drop --push to publish locally."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="publish bench artifacts for the current cycle")
    parser.add_argument("--run-id", default="", help="cycle run_id to freeze as a version")
    parser.add_argument("--check", action="store_true", help="verify only, write nothing")
    parser.add_argument("--no-trend", action="store_true", help="skip make_trend.py")
    parser.add_argument("--no-dashboard", action="store_true", help="skip make_dashboard.py")
    parser.add_argument("--no-registry", action="store_true", help="skip gate_registry.py")
    parser.add_argument("--commit", action="store_true", help="git add/commit the artifacts here")
    parser.add_argument("--push", action="store_true", help="push the commit to origin/prerelease")
    parser.add_argument("--message", default="", help="commit message override")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    def say(msg: str) -> None:
        if not args.quiet:
            print(msg)

    started = time.time()
    branch = git("rev-parse", "--abbrev-ref", "HEAD", check=False)
    if args.push:
        # Before any file is written or committed: a wrong-branch push is not
        # recoverable by re-running, and it publishes an unmerged candidate.
        refusal = push_branch_refusal(branch)
        if refusal is not None:
            say(refusal)
            return 2
    if branch != "prerelease":
        say(f"! 当前分支是 {branch or '?'}，不是 prerelease；产物应只落在 prerelease 上")

    entries = read_ledger()

    # 0) every archived gate dir must already have its ledger row ----------- #
    # Before the --run-id check, so this also refuses a bare ``--check``, and
    # before the first write below, so a refused publish leaves no artifact for
    # a cycle the ledger does not know about.
    orphan = unrecorded_gate_dir()
    if orphan is not None:
        say(f"gate dir benchmarks/results/gates/{orphan} has no benchmarks/ledger/{orphan}.json")
        say("refusing to publish: run scripts/record_ledger.py first -- the registry, trend, "
            "dashboard and any vNNN bundle are derived from the ledger, so this gate's evidence "
            "would be dropped from all of them")
        return 1

    # 0b) bind --run-id to its own ledger row before anything is written ------ #
    if args.run_id:
        problem = unrecorded_run(args.run_id)
        if problem is not None:
            say(f"run {args.run_id}: {problem}（本轮可能未记账）")
            say("refusing to publish: artifacts are this cycle's evidence and its ledger row is missing")
            return 1

    # 0c) the release manifests both boards read must be loadable ----------- #
    # Ahead of the first write (version_snapshot --latest, step 1).  A corrupt
    # manifest is refused here rather than after the bundle, registry and trend
    # have been written, which is what "half a publish" used to mean.
    problem = unreadable_release_manifest()
    if problem is not None:
        say(problem)
        say("refusing to publish: both boards would drop that release, and the bundle, "
            "registry and trend are written before they run")
        return 1

    # 0d) the cycle the freeze would pick must not be a G4 violation -------- #
    # Ahead of step 1, which hands out an immutable vNNN.  --no-registry skips
    # the artifacts, not the invariant they record, so the registry is built in
    # memory either way; an archive whose rows cannot be parsed is left to
    # ledger_integrity and the step 2 fail-closed build.
    try:
        preflight = gate_registry.build_registry(LEDGER, GATES)
    except ValueError:
        preflight = {}
    frozen_violation = violation_before_freeze(preflight)
    if frozen_violation is not None:
        say(f"invariant: run {frozen_violation} recorded G4=true with no metrics, and "
            "version_snapshot --latest would freeze it next")
        say("refusing to publish: a frozen vNNN bundle is immutable and its version number "
            "cannot be given back, so this would ship a version for a row the registry calls broken")
        return 1

    # 0d-ter) the pin this registry would be written against ---------------- #
    # The write-side preflight added for 191509 lived only in step 2, i.e.
    # *after* 0g stamps the gate record and after step 1 hands out an immutable
    # vNNN: a run whose new row moved the derived G4 set froze a version and
    # then refused, consuming a version number that cannot be given back and
    # leaving a bundle the next cycle's `git add -A benchmarks` sweeps into an
    # unrelated commit.  Same predicate, evaluated on the registry already in
    # memory above, so drift is decided before the first write; and because
    # this block runs for --check too, the preview now carries the writer's
    # verdict instead of calling a tree green that the writer refuses.
    # A registry that could not be built is left to step 2, which is where an
    # unreadable archive is reported: 0d turns that into {}, and {} carries no
    # "entries", so this cannot invent a pin verdict out of a failed build.
    # The literal describes the archive this repo ships, so this half only
    # speaks for that archive: a test (or a user) pointing --run-id at a
    # fabricated ledger elsewhere has a legitimately different derived set and
    # must not be told its pin is stale.  The write-time check in step 2 keeps
    # its own, unscoped behaviour.
    # ``--no-registry`` opts out of writing that registry at all, so its pin is
    # not this run's to enforce (the stamp/freeze-only shapes use it).
    committed_archive = LEDGER.resolve() == (ROOT / "benchmarks" / "ledger").resolve()
    if not args.no_registry and committed_archive and "entries" in preflight:
        pin_problem = unstable_pin_problem(preflight)
        if pin_problem is not None:
            for line in pin_problem.splitlines():
                say(line)
            say("refusing to publish: the registry's own pin would be stale the moment it was "
                "written, and by step 2 an immutable vNNN is already on disk")
            return 1

    # 0d-quater) the run this publish is for must not be a G4 violation ---- #
    # This decision used to live only at step 2, i.e. *after* 0g stamped this
    # run's gate record and after step 1 handed out an immutable vNNN: the
    # publish it refuses had already written evidence of a publication it then
    # declined to perform, and the version number it spent cannot be given back.
    # Same predicate on the registry 0d already built in memory, so the refusal
    # lands before the first write (the shape 031039 landed for the pin).
    # ``--no-registry`` opts out of the registry *files*, not of the invariant
    # they record (0d's rule), and it used to be a hole in this one: that shape
    # builds no registry at all, so step 2 evaluated the predicate on ``{}`` and
    # ``registry_blocks_publish`` answers False for ``{}`` -- the refusal was
    # unreachable on exactly the runs that stamp and freeze.
    # A build that could not be parsed stays with step 2, which is where an
    # unreadable archive is reported and refused: ``{}`` carries no
    # "violations", so this block cannot invent a verdict out of a failed build.
    if registry_blocks_publish(args.run_id, preflight):
        say("")
        say(f"invariant: run {args.run_id} would be published as a G4 violation; refusing to publish")
        return 1

    # 0d-bis) the cycle the freeze would pick must describe one commit's tree - #
    # Same reasoning as 0d above and as 0f below: the freeze target is chosen by
    # version_snapshot --latest (the newest accepted cycle with no bundle) and
    # need not be the cycle --run-id names, so a hand-edited ``published`` pair on
    # an older pending row would be handed an immutable vNNN that carries a tree
    # for a commit it does not belong to.  A pair the predicate cannot resolve is
    # left to 0f and A314, exactly as they leave it.
    frozen_tree = published_tree_problem_before_freeze()
    if frozen_tree is not None:
        say(frozen_tree)
        say("refusing to publish: version_snapshot --latest would freeze a record whose "
            "published tree is not the tree of its published head, and a frozen vNNN bundle "
            "is immutable")
        return 1

    # 0e) the approval the row cites must be the one on file ----------------- #
    # The row is what the registry, trend and dashboard repeat as this cycle's
    # TL approval, so publishing a row that names a proposal the decision file
    # never approved certifies an approval that did not happen.  Read-only, and
    # before step 1 like 0c/0d.
    if args.run_id:
        mismatch = proposal_approval_mismatch(args.run_id)
        if mismatch is not None:
            say(mismatch)
            say("refusing to publish: record_ledger.py must cite the proposal the TL approved, "
                "because this row is the approval every later reader repeats")
            return 1

    # 0f) the record must name a tree a reader can check out ---------------- #
    # Before step 1, and before the stamp below, because the whole point of a
    # run-tree SHA is that `git rev-list` (or `for-each-ref --contains`) finds
    # it: a record whose head nothing reaches certifies a tree nobody can
    # reproduce, and publishing it is exactly how 105523 shipped one.
    if args.run_id:
        problem = run_tree_problem(args.run_id)
        if problem is not None:
            say(problem)
            say("refusing to publish: the gate record names a run-tree commit no ref reaches, "
                "so the published evidence would point at a tree nobody can check out")
            return 1

    # the archive's own binding, reported rather than refused --------------- #
    mismatches = archive_proposal_mismatches()
    if mismatches:
        say(f"! proposal binding: {len(mismatches)} archived row(s) cite an approval their "
            "decision file never recorded (append-only ledger, reported not repaired):")
        for message in mismatches[:3]:
            say(f"  {message}")
        if len(mismatches) > 3:
            say(f"  ... {len(mismatches) - 3} more")

    # 0h) the ledger is append-only, so nothing tracked may be modified ------ #
    # Ahead of every write below -- 0g's stamp, step 1's immutable vNNN, the
    # registry/trend/dashboard renders -- because a refused publish used to run
    # all of them and leave a ``published`` block in the gate record of a cycle
    # it then declined to publish: evidence for the refusal itself.  The
    # predicate is a ``git diff`` scoped to benchmarks/ledger, and none of those
    # writers touch that directory, so moving the call up cannot change its
    # answer.  It is a refusal, not a warning: a rewritten row would flow
    # straight into the published registry and dashboard.
    ledger_history = ledger_history_violations()
    if ledger_history:
        for path in ledger_history[:3]:
            say(f"! ledger 行被改写（应为只追加）：{path}")
        say("")
        say(
            f"ledger history: {len(ledger_history)} tracked row(s) modified/deleted -- "
            "the ledger is append-only, refusing to publish"
        )
        return 1

    # 0g) record the tree this publish certifies --------------------------- #
    # `git rev-parse HEAD` *here* -- after the amend/merge, before the artifacts
    # and before `--commit` -- is the tree whose tests the record reports.  The
    # commit that carries this file afterwards is its child, so the SHA stays
    # reachable from the branch, which is what A314 audits.  Stamping after the
    # commit would need another amend, and that is the defect (105523).
    if args.run_id and not args.check:
        changed_fields, why = stamp_run_tree(args.run_id)
        if why is not None:
            say(why)
            say("refusing to publish: the run-tree SHA cannot be recorded, so the record "
                "would ship a hand-written claim nothing can verify")
            return 1
        if changed_fields:
            say(
                f"run-tree-sha: {_shown(gate_pytest_path(args.run_id))} "
                f"published.{', published.'.join(changed_fields)} stamped from git"
            )

    # 1) version bundle --------------------------------------------------- #
    unfrozen: list[str] = []
    # Same layer the gate below re-derives, so the printed summary and the
    # verdict can never be about two different archives.
    dirs = ["--ledger-dir", str(LEDGER), "--versions-dir", str(VERSIONS)]
    if args.check:
        proc = run([sys.executable, "scripts/version_snapshot.py", "--latest", "--dry-run", *dirs], check=False)
        say(proc.stdout.strip() or proc.stderr.strip())
        unfrozen = unfrozen_bundles()
        for path in unfrozen:
            say(f"stale: {path}")
    else:
        py("scripts/version_snapshot.py", "--latest")
        # --latest freezes at most the newest pending bundle, so an older
        # accepted cycle whose bundle was never written stays missing after the
        # freeze.  The refusal further down used to read this only in --check
        # mode, which made it dead code on every writing run: --commit staged
        # and committed (and --push pushed) a tree with accepted=10, versions=9
        # and exit 0, and check_release_state rejected it only afterwards.  The
        # verdict has to be about the tree that is actually being published.
        unfrozen = unfrozen_bundles()
        for path in unfrozen:
            say(f"stale: {path}")
        if args.run_id:
            proc = run([sys.executable, "scripts/version_snapshot.py", "--backfill", "--dry-run"], check=False)
            for line in proc.stdout.splitlines():
                if args.run_id in line:
                    say(line.strip())

    # 2) gate registry ---------------------------------------------------- #
    registry: dict = {}
    if not args.no_registry:
        if args.check:
            registry = gate_registry.build_registry()
            say(f"gate_registry: {registry['summary']['entries']} entries (in memory, nothing written)")
        else:
            # Build first, refuse second, write last.  A writing run used to
            # rewrite both registry files and only report the invariant, so it
            # exited 0 on a tree whose own pin test was red (191509).
            registry = gate_registry.build_registry()
            problem = unstable_pin_problem(registry)
            if problem:
                for line in problem.splitlines():
                    say(line)
                return 1
            registry = gate_registry.write_registry()
            say(f"gate_registry: {registry['summary']['entries']} entries — {len(REGISTRY_FILES)} files written")
        violations = registry["invariant"]["violations"]
        blocking = registry_blocks_publish(args.run_id, registry)
        for run_id in violations:
            if run_id == args.run_id and blocking:
                say(f"! invariant violated by THIS run: {run_id}")
            else:
                say(f"! 既有 invariant 违规（历史条目，无法修复）: {run_id}")

    # 3) trend figures ---------------------------------------------------- #
    if not args.no_trend and not args.check:
        py("benchmarks/make_trend.py")

    # 4) dashboard -------------------------------------------------------- #
    stale: list[str] = []
    if not args.no_dashboard:
        if args.check:
            stale = stale_derived_paths([git_provenance()])
            for path in stale:
                say(f"stale: {path}")
            if not stale:
                say(
                f"dashboard: up to date — {len(DASHBOARD_FILES) + len(LIVE_FILES)} files "
                "match a fresh render, nothing written"
            )
        else:
            proc = run([sys.executable, "benchmarks/make_dashboard.py"])
            say(proc.stdout.strip())
            for script in ("benchmarks/make_live_dashboard.py", "benchmarks/make_live_cycles.py"):
                proc = run([sys.executable, script])
                say(proc.stdout.strip())

    # 4-bis) say which projections this publish rewrote -------------------- #
    # Steps 1-4 render the registry, the trend and the boards from the ledger,
    # so by now the tree carries files the cycle never authored -- and A317
    # exempts them from a record's `changed_files` only when the record states
    # them itself (``scripts/check_evidence.py:19963``).  The tool that did the
    # writing states it, after the writing: step 0g runs before these renders,
    # so a stamp there would see the previous publish's tree.
    if args.run_id and not args.check:
        regenerated, regenerated_why = stamp_regenerated_artifacts(args.run_id)
        if regenerated_why:
            say(f"regenerated-artifacts: {regenerated_why}")
        elif regenerated:
            say(
                f"regenerated-artifacts: {len(regenerated)} projection(s) stamped into the "
                "record as regenerated_artifacts_by_publish"
            )

    # 6) summary ---------------------------------------------------------- #
    # The summary is the one place that decides whether the catalogue can be
    # summarised at all, so it says so in one line instead of dying on it.  A
    # top-level value that parses but is not an object used to raise
    # AttributeError ('list' object has no attribute 'get') out of an
    # ``except json.JSONDecodeError``, and an unreadable file raised
    # PermissionError from read_text() -- both after steps 1-5, before
    # ``--commit``, and with no file named.  ``latest`` stays unknown: the
    # vNNN/manifest.json snapshots are what the boards read, and a damaged
    # catalogue cannot change them.
    latest = None
    if VERSIONS.exists():
        index = VERSIONS / "index.json"
        if index.exists():
            parsed = False
            try:
                catalogue = json.loads(index.read_text())
                parsed = True
            except OSError as exc:
                say(
                    f"! versions/index.json cannot be read ({type(exc).__name__}): the catalogue "
                    "it lists cannot be summarised; the snapshots on disk are unaffected"
                )
            except json.JSONDecodeError:
                pass
            if parsed:
                if isinstance(catalogue, dict):
                    latest = catalogue.get("latest")
                else:
                    say(
                        f"! versions/index.json is not a JSON object (got {type(catalogue).__name__}): "
                        "the catalogue it lists cannot be summarised; the snapshots on disk are unaffected"
                    )
    files = [
        "benchmarks/results/dashboard/index.html",
        "benchmarks/results/dashboard/dashboard.json",
        "benchmarks/results/versions/index.json",
        "benchmarks/PERF_TREND.md",
    ]
    changed = git("status", "--porcelain", "--", *["benchmarks"], check=False)

    print("")
    print(summarise(entries, args.run_id or None))
    print("")
    print(f"dashboard : benchmarks/results/dashboard/index.html")
    print(f"live      : benchmarks/results/dashboard/{LIVE_FILE}  (运行时读 versions/ 目录)")
    print(f"live-cyc  : benchmarks/results/dashboard/{LIVE_CYCLES_FILE}  (静态页，刷新读本地产物)")
    print(f"            benchmarks/results/dashboard/{LIVE_CYCLES_DATA_FILE}  (刷新时被读的那份数据)")
    print(f"versions  : {latest or '—'}  ({len(list(VERSIONS.glob('v*/manifest.json')))} 个快照)")
    if changed:
        print("changed   :")
        for line in changed.splitlines():
            print(f"  {line}")
    else:
        print("changed   : 无（产物已是最新）")
    print(f"elapsed   : {time.time() - started:.1f}s")
    print(f"commit    : {'已提交' if args.commit and not args.check else '未提交（由本轮 git add -A 负责）'}")

    # A blocking refusal must be decided BEFORE the irreversible git writes:
    # `--commit --push` used to commit and push origin/prerelease and only then
    # report "refusing to publish" with exit 1 -- the tree the tool refused to
    # publish was already on the remote, and re-running cannot undo it.
    # 0d-quater decides this run's own G4 violation before the first write; this
    # evaluation is the backstop for the one shape that block cannot cover, a
    # registry 0d could not parse (``{}``), and for the registry this step
    # rebuilds after the freeze/backfill.
    blocked = registry_blocks_publish(args.run_id, registry)
    if blocked:
        say("")
        say(f"invariant: run {args.run_id} would be published as a G4 violation; refusing to publish")
    stale = stale + unfrozen
    if stale:
        say("")
        if args.check:
            say(f"--check: {len(stale)} derived artifact(s) are STALE; re-run without --check to republish")
        else:
            say(
                f"publish: {len(stale)} derived artifact(s) are STALE; "
                "freezing the newest bundle cannot repair an older one -- refusing to publish"
            )
    if stale or blocked:
        return 1

    if args.commit and not args.check:
        swept = commit_sweep_violations(
            git("status", "--porcelain", check=False), args.run_id or None
        )
        if swept:
            say("")
            say(
                f"--commit: {len(swept)} dirty path(s) are not artifacts this tool renders; "
                "refusing to sweep them into the publish commit:"
            )
            for path in swept:
                say(f"  {path}")
            return 3
        if not changed:
            say("nothing to commit")
        else:
            git("add", "-A", "benchmarks")
            message = args.message or f"bench: publish artifacts for {args.run_id or 'cycle'} ({latest or 'no-version'})"
            git("commit", "-m", message)
            say(f"committed: {message}")
            if args.push:
                git("push", "origin", "prerelease")
                say("pushed: origin/prerelease")

    del files
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
