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

import argparse, json, math, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.make_dashboard import CASES, load_cycles  # noqa: E402
from scripts.ledger_integrity import LedgerIntegrityError  # noqa: E402

DECISIONS = {"accepted", "rejected", "inconclusive", "timeout", "skipped"}
GATES = {"G0_scope", "G1_tests", "G2_accuracy", "G3_performance", "G4_reproducibility",
         "G5_review", "G6_merge"}

def load(src: "str | Path") -> dict:
    """Parse JSON from a path or ``git show`` output; {} when unusable."""
    try:
        return json.loads(src.read_text() if isinstance(src, Path) else src)
    except (json.JSONDecodeError, OSError):
        return {}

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

def bundle_evidence_problems(bundle: Path, ledger_path: Path, manifest: dict,
                             cycle: dict) -> list:
    """Does a frozen ``versions/vNNN`` bundle still describe the row it names?

    This is the only tool that joins the ledger to ``versions/``, and it used to
    compare exactly one number per bundle: ``cumulative``.  The bundle's other
    permanent claims -- the headline ``perf_index``, the ``decision``, the
    ``accuracy`` sweep, and ``ledger.jsonl`` (``README.md`` calls it a
    byte-for-byte copy of the raw row) -- were unread, so a bundle could be
    edited after the fact and every release check still said ``ok``.  Measured
    on the archive at dbd7442: rewriting ``versions/v008/ledger.jsonl``'s
    ``perf_index`` to 1.35, or ``versions/v008/manifest.json``'s to 1.35 plus one
    ordinary ``prelease_publish.py`` to refresh the boards, left
    ``check_release_state.py`` at ``ok: true`` (exit 0), ``prelease_publish
    --check`` at exit 0, and the live board quoting 1.35 for a row whose own
    ledger row records 1.0436.

    The frozen copy is also the only witness that survives a *committed* ledger
    rewrite: ``ledger_history_violations()`` diffs the worktree against HEAD, so
    a rewritten row that the cycle's own ``git add -A`` committed is invisible
    to it, while the bundle still holds the bytes it froze.  Comparing the two
    is what turns that silent rewrite into a refusal.

    Fields are compared only when the manifest carries them: bundles written
    before a field existed are not retroactively invalid (the same rule the
    chain check already follows for ``cumulative``).
    """
    name = bundle.name
    run_id = str(cycle.get("run_id") or "")
    problems: list = []
    frozen = bundle / "ledger.jsonl"
    if not frozen.is_file():
        problems.append(f"versions/{name}: no ledger.jsonl frozen beside the manifest; "
                        "the row this bundle claims to preserve is not in it")
    else:
        try:
            identical = frozen.read_bytes() == ledger_path.read_bytes()
        except OSError as exc:
            problems.append(f"versions/{name}: cannot read the frozen ledger copy: {exc}")
        else:
            if not identical:
                problems.append(f"versions/{name}: ledger.jsonl is not a byte copy of "
                                f"benchmarks/ledger/{run_id}.json -- one of the two copies "
                                "was rewritten after the bundle was frozen")
    perf = manifest.get("perf_index")
    if perf is not None and not _close(perf, cycle.get("perf_index")):
        problems.append(f"versions/{name}: manifest perf_index {_text(perf)} != "
                        f"{_text(cycle.get('perf_index'))} recorded by its ledger row")
    decision = manifest.get("decision")
    if decision is not None and str(decision) != str(cycle.get("decision") or ""):
        problems.append(f"versions/{name}: manifest decision {decision!r} != "
                        f"{cycle.get('decision')!r} recorded by its ledger row")
    frozen_sweep = manifest.get("accuracy")
    accuracy = cycle.get("accuracy") if isinstance(cycle.get("accuracy"), dict) else {}
    exact, total = accuracy.get("exact"), accuracy.get("total")
    if (frozen_sweep is not None
            and isinstance(exact, int) and not isinstance(exact, bool)
            and isinstance(total, int) and not isinstance(total, bool)
            and str(frozen_sweep) != f"{exact}/{total}"):
        problems.append(f"versions/{name}: manifest accuracy {frozen_sweep!r} != "
                        f"{exact}/{total} recorded by its ledger row")
    return problems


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
        (not bad_index, "perf_index disagrees with the row's own metrics: "
                        + "; ".join(bad_index)),
        (not bad_accuracy, "accuracy block is not a clean sweep: "
                           + "; ".join(bad_accuracy)),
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
        if run in accepted_set:
            seen.add(run)
            expected = by_run[run]["cumulative"]
            if not _close(manifest.get("cumulative"), expected):
                checks.append((False, f"versions/{name}: cumulative "
                                      f"{_text(manifest.get('cumulative'))} != re-derived chain "
                                      f"{_text(expected)}"))
            for problem in bundle_evidence_problems(
                versions / name, ledger / f"{run}.json", manifest, by_run[run]
            ):
                checks.append((False, problem))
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
