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
import html
import json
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
#: Re-gates are ``<id>-r2`` and *are* recorded, so the shape stays strict.
RUN_DIR_RE = re.compile(r"\d{6}|\d{8}-\d{6}")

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


def _masked_json(blob: str, provenances: list[tuple[str, str, str]]) -> dict:
    """Parse, drop the render stamp, mask provenance, and re-serialise canonically."""
    data = json.loads(blob)
    data.pop("generated_at", None)
    if isinstance(data.get("git"), dict):
        data["git"] = {"branch": "<BRANCH>", "head_sha": "<SHA>", "head_subject": "<SUBJECT>"}
    return json.loads(mask_volatile(json.dumps(data, sort_keys=True, ensure_ascii=False), provenances))


def committed_provenance() -> tuple[str, str, str]:
    """Provenance recorded *inside* the committed dashboard, if readable."""
    path = DASHBOARD / "dashboard.json"
    try:
        recorded = json.loads(path.read_text()).get("git") or {}
    except (OSError, json.JSONDecodeError):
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
                same = _masked_json(fresh.read_text(), provenances) == _masked_json(
                    committed.read_text(), provenances
                )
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
    approved = (decision.get("approved") or {}).get("id")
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


def is_derived_artifact(path: str) -> bool:
    return path.startswith(DERIVED_ROOTS) or path in DERIVED_FILES


def commit_sweep_violations(porcelain: str) -> list[str]:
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
    """
    foreign: set[str] = set()
    for line in porcelain.splitlines():
        if len(line) < 4 or line[2] != " ":
            continue
        body = line[3:]
        if " -> " in body:
            candidates = body.split(" -> ", 1)
        else:
            candidates = [body]
        for candidate in candidates:
            path = candidate.strip().strip('"')
            if path and not is_derived_artifact(path):
                foreign.add(path)
    return sorted(foreign)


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

    # the archive's own binding, reported rather than refused --------------- #
    mismatches = archive_proposal_mismatches()
    if mismatches:
        say(f"! proposal binding: {len(mismatches)} archived row(s) cite an approval their "
            "decision file never recorded (append-only ledger, reported not repaired):")
        for message in mismatches[:3]:
            say(f"  {message}")
        if len(mismatches) > 3:
            say(f"  ... {len(mismatches) - 3} more")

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

    # 5) sanity: the ledger is append-only, so nothing tracked may be modified
    ledger_history = ledger_history_violations()
    for path in ledger_history[:3]:
        say(f"! ledger 行被改写（应为只追加）：{path}")

    # 6) summary ---------------------------------------------------------- #
    latest = None
    if VERSIONS.exists():
        index = VERSIONS / "index.json"
        if index.exists():
            try:
                latest = json.loads(index.read_text()).get("latest")
            except json.JSONDecodeError:
                latest = None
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
    print(f"commit    : {'已提交' if args.commit else '未提交（由本轮 git add -A 负责）'}")

    # A blocking refusal must be decided BEFORE the irreversible git writes:
    # `--commit --push` used to commit and push origin/prerelease and only then
    # report "refusing to publish" with exit 1 -- the tree the tool refused to
    # publish was already on the remote, and re-running cannot undo it.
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
    if ledger_history:
        say("")
        say(
            f"ledger history: {len(ledger_history)} tracked row(s) modified/deleted -- "
            "the ledger is append-only, refusing to publish"
        )
    if stale or blocked or ledger_history:
        return 1

    if args.commit:
        swept = commit_sweep_violations(git("status", "--porcelain", check=False))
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
