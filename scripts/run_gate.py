"""Paired ABBA performance gate: baseline checkout vs candidate checkout.

The baseline is materialised as a detached git worktree at ``--baseline-ref``
(usually ``prerelease``).  Both variants are loaded into **long-lived warm
engines** and then measured case-by-case in ABBA order.  Keeping the model
resident removes process startup / page-cache jitter, and case-level
interleaving keeps a pair within seconds of each other instead of minutes.

Usage::

    python scripts/run_gate.py \
      --baseline-ref prerelease \
      --candidate-repo . \
      --model /data/home/lucasbai/models/Qwen3-0.6B \
      --out /tmp/gate --rounds 3 --reps 1

Artifacts: ``baseline_server.log``, ``candidate_server.log``, ``raw.json``,
``comparison.json`` and (with ``--accuracy``) ``accuracy.json``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import select
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "benchmarks" / "bench_gate.py"
#: Per-case regression floors. Recorded verbatim into ``comparison.json`` so the
#: acceptance function travels with the measurement instead of living only in
#: this file (a sentinel case substitutes ``--sentinel-min-ratio``).
CASE_FLOORS = {"decode_b1": 0.98, "decode_b8": 0.98, "prefill_512": 0.95}
#: The consistency rule and its threshold, likewise recorded.
CONSISTENCY_RULE = "median"
CONSISTENCY_THRESHOLD = 1.0
#: The consistency rule is a median over per-round ``perf_index`` values, so it
#: needs at least this many rounds to have anything to judge.
MIN_ROUNDS_FOR_CONSISTENCY = 2
#: A15: the sentinel ``scripts/check_evidence.py`` honours while a gate dir holds
#: no record yet.  One spelling in two files: the validator keys on this exact
#: filename, so a writer that invents its own name silently declares nothing.
IN_FLIGHT = "in_flight.json"
#: A15: how long a marker may claim "a gate is running" before the reader is
#: entitled to call it a leftover.  The longest gate in the archive measured
#: 248 s end to end, so this is ~7x the worst observed run: generous for a cold
#: model load plus ``--accuracy``, short enough that a SIGKILLed gate's dir is
#: judged again on the next scan instead of being skipped forever.
IN_FLIGHT_TTL_S = 1800
#: A15: a dir that already holds one of these IS evidence, so a marker staged on
#: top of it would be a stale artifact for the whole rerun (D4): never write one.
RECORD_NAMES = ("comparison.json", "gate.json", "no_gate.json")


def consistency_enforced(args: argparse.Namespace) -> bool:
    """Whether the consistency rule is both requested *and* judgeable.

    ``config.consistency.enabled`` records the request (``not --no-consistency``)
    while this reports whether the rule was actually applied; the two differ
    exactly on ``--rounds 1``.  ``RELEASE_STANDARD.md:220`` wants the acceptance
    function recorded *as it was applied*, so a run that cannot enforce the rule
    must either say so (``--no-consistency``) or fail closed.
    """
    return (not args.no_consistency) and args.rounds >= MIN_ROUNDS_FOR_CONSISTENCY
# B8 is measured first: the M=1 path is now much faster/hotter, and running it
# immediately before B8 thermally throttles the following B8 samples.  Both
# variants see the same order, and B8 starts from the same idle state.
CASES = ("decode_b8", "decode_b1", "prefill_512")


def _loadavg() -> list[float] | None:
    """The 1/5/15-minute load average, or ``None`` where the OS cannot report it.

    G4 requires BOTH a window-open and a window-close sample: one number taken
    after the last round cannot say whether the box was already busy when the
    first sample was drawn, and that is the question a CV failure raises.  A
    missing sample is recorded as ``None`` rather than omitted, so an artifact
    can never look compliant by absence.
    """
    try:
        return list(os.getloadavg())
    except OSError:  # pragma: no cover - every supported host reports it
        return None


def _torch_version() -> str | None:
    """Best-effort torch version for the provenance block (no torch import at module load)."""
    try:
        import torch
    except Exception:  # pragma: no cover - run_gate never needs torch itself
        return None
    return str(torch.__version__)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-ref", default="prerelease")
    parser.add_argument("--candidate-repo", default=str(ROOT))
    parser.add_argument("--model", default=os.environ.get("MINI_VLLM_BENCH_MODEL", ""))
    parser.add_argument("--golden", default=str(ROOT / "benchmarks/golden/golden.json"))
    parser.add_argument("--out", required=True)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--reps", type=int, default=1, help="repetitions inside each case command")
    parser.add_argument("--rounds", type=int, default=4,
                        help="ABBA rounds; each round contributes 2 processes per side")
    parser.add_argument("--run-id", default="")
    parser.add_argument("--accuracy", action="store_true", help="also run the golden accuracy gate")
    parser.add_argument("--min-perf-index", type=float, default=1.03)
    parser.add_argument("--max-cv", type=float, default=0.08)
    parser.add_argument("--sentinel-cases", default="",
                        help="comma list of cases whose code path this change provably does "
                             "not touch; they stay in perf_index but use a wider regression "
                             "band and do not fail the gate on CV alone")
    parser.add_argument("--min-samples", type=int, default=2,
                        help="paired samples per case and side needed before a CV counts "
                             "as a measurement; a case below it fails (G4-FLOOR-1)")
    parser.add_argument("--sentinel-min-ratio", type=float, default=0.90)
    parser.add_argument("--sentinel-max-cv", type=float, default=0.20)
    parser.add_argument("--no-consistency", action="store_true",
                        help="do not require every ABBA round to point the same way")
    parser.add_argument("--cooldown", type=float, default=2.0,
                        help="idle seconds between cases so turbo/thermal state settles")
    parser.add_argument("--burn-in", type=int, default=1,
                        help="discarded full-case passes per server before measuring; "
                             "equalises clocks/page-cache/allocator state")
    parser.add_argument("--keep-servers", action="store_true", help="debug: leave server logs open")
    return parser.parse_args()


def git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, timeout=15,
    )
    if out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {out.stderr.strip()}")
    return out.stdout.strip()


def _record_present(out_dir: Path) -> bool:
    """True when ``out_dir`` already holds a finished gate record (A15/D4)."""
    return any((out_dir / name).exists() for name in RECORD_NAMES)


def _mark_in_flight(out_dir: Path, run_id: str) -> bool:
    """Declare ``out_dir`` not-yet-evidence for the staging window (A15).

    Returns whether a marker was written; the caller clears only the marker it
    armed.  A dir that already holds a record is left untouched: reruns and
    archived dirs are not "in flight", and a marker there would fail the next
    scan closed as ``A15-inflight-recorded`` for the whole rerun window (D4).

    The payload is what lets the reader distinguish a live declaration from a
    leftover one after a ``SIGKILL``: ``created_at`` (the start time, and the
    only authoritative one -- ``st_mtime`` is reset by ``git checkout``/
    ``clone``), ``ttl_s`` (the age bound this marker declares, capped by the
    reader), ``pid`` (dead means gone; alive proves nothing) and the ``host``
    that pid belongs to (A2: a copied marker's number may name an unrelated
    local process, so pid evidence only counts on the host that wrote it), and
    the ``run_id`` echo.  Written once and never refreshed.
    """
    if _record_present(out_dir):
        return False
    (out_dir / IN_FLIGHT).write_text(json.dumps({
        "pid": os.getpid(),
        "host": platform.node(),
        "run_id": run_id,
        "record": "comparison.json",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "ttl_s": IN_FLIGHT_TTL_S,
    }, indent=2) + "\n")
    return True


def _clear_in_flight(out_dir: Path, record: Path | None = None,
                     run_id: str | None = None) -> bool:
    """Unlink the marker iff the record it deferred to was actually written.

    Delete-iff-record, never unconditionally.  A marker that survives a crashed
    run must keep meaning "this dir has no record": deleting it on the crash
    path would erase the one thing the reader's staleness rule needs, and the
    dir would silently regress to "no marker, no record" with no trace of why.

    Two gates can target the same ``--out`` dir (a rerun, or two operators on a
    shared box), so the unlink is a COMPARE-and-delete: when the marker names a
    ``run_id`` and it is not ours, the marker declares another, possibly live,
    run and is left alone.  An unreadable or run_id-less marker is ours by
    default, because the alternative is a marker nothing can ever clear.
    """
    if record is not None and not record.exists():
        return False
    marker = out_dir / IN_FLIGHT
    if run_id is not None:
        try:
            with open(marker, encoding="utf-8") as f:
                other = json.load(f).get("run_id")
        except (OSError, ValueError, AttributeError):
            other = None
        if isinstance(other, str) and other != run_id:
            return False
    try:
        marker.unlink()
    except FileNotFoundError:
        return False
    return True


def _evidence_reader():
    """The module that owns the single "provably stale" rule (A15/A1).

    ``scripts/check_evidence.py`` already decides what a leftover marker means
    (``in_flight_state``); the gate must not grow a second, subtly different
    definition of the same word.  Imported lazily so a broken/absent reader can
    only disable the sweep, never the gate.
    """
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import check_evidence

    return check_evidence


def _sweep_stale_in_flight(out_dir: Path) -> bool:
    """Unlink a PREDECESSOR's provably-stale marker before sampling the tree (A1).

    The ordering rule (D1) says the marker may only be armed *after*
    ``git status --porcelain``; it says nothing about a marker an earlier run
    left behind.  When ``--out`` lives inside the repo, a gate that died after
    arming leaves an untracked ``in_flight.json`` and the NEXT gate reports it as
    a dirty worktree -- ``candidate_worktree_dirty`` before a single case runs,
    so one crash poisons that out dir for every later gate.

    The delete predicate is deliberately STRICTER than the reader's ``stale``:
    both must hold, and the second is one-way safe.  Age alone is only an upper
    bound (a live gate may outlive the ttl it declared), and ``pid_alive`` is
    one-way the other way (``False`` proves death, ``True`` proves nothing), so
    the conjunction can only ever keep a file that might be live -- today's
    behaviour.  Ownership here is liveness, not ``run_id``: a crashed
    predecessor's id can never match this run's.

    Nothing here touches ``RECORD_NAMES``, and the sweep runs before arming, so a
    swept dir still has no record: the scan still exits 1 as ``A0-no-evidence``
    until this run writes one.  It can turn a self-inflicted skip into a
    judgement; it cannot turn a red into a green.
    """
    try:
        reader = _evidence_reader()
        state, _why = reader.in_flight_state(str(out_dir))
        if state != "stale":
            return False
        try:
            payload = json.loads((out_dir / IN_FLIGHT).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = {}
        pid = payload.get("pid") if isinstance(payload, dict) else None
        # A2: the pid veto is only evidence about a marker THIS host wrote.
        if reader.pid_is_ours(payload) and reader.pid_alive(pid) is True:
            return False            # a live writer's marker is not ours to delete
    except Exception:
        return False                # no reader, no sweep: fail closed, keep the file
    return _clear_in_flight(out_dir, None, None)


def finite(value: float | None) -> bool:
    """True only for a real, finite number; ``None``/NaN/Inf are not measurements."""
    return isinstance(value, (int, float)) and math.isfinite(value)


def median(values: list[float]) -> float | None:
    clean = [v for v in values if finite(v)]
    return statistics.median(clean) if clean else None


def cv(values: list[float]) -> float | None:
    clean = [v for v in values if finite(v) and v > 0]
    if len(clean) < 2:
        return None
    mean = statistics.fmean(clean)
    return statistics.pstdev(clean) / mean if mean else None


def ratio(candidate: float | None, baseline: float | None) -> float | None:
    if candidate is None or baseline is None or baseline <= 0:
        return None
    return candidate / baseline


def collect(reps: list[dict]) -> dict:
    """Aggregate the raw per-case samples for one variant.

    Only finite positive samples are aggregated (same rule as
    ``benchmarks/bench_gate.py``); a dropped sample is not silently ignored, it
    becomes a hard failure via :func:`sample_failure_reasons`.  ``None`` means
    "not measurable for this case" (e.g. decode throughput on prefill_512) and
    is still simply absent.
    """
    out_values = [v for v in (r.get("out_tok_s") for r in reps) if finite(v) and v > 0]
    decode_values = [v for v in (r.get("decode_tok_s") for r in reps) if finite(v) and v > 0]
    ttft_values = [v for v in (r.get("ttft_p50_ms") for r in reps) if finite(v) and v > 0]
    primary = decode_values or out_values
    return {
        "out_tok_s": median(out_values),
        "decode_tok_s": median(decode_values) if decode_values else None,
        "primary_tok_s": median(primary),
        "primary_tok_s_values": primary,
        "primary_tok_s_cv": cv(primary),
        "ttft_p50_ms": median(ttft_values),
        "ttft_values": ttft_values,
        "ttft_cv": cv(ttft_values),
        "samples": len(primary),
    }


SAMPLE_FIELDS = ("out_tok_s", "decode_tok_s", "ttft_p50_ms")


def sample_failure_reasons(raw: dict, cases: tuple[str, ...] = CASES) -> list[str]:
    """Name every collected sample that is non-finite or non-positive.

    Such a sample cannot be a measurement, so it is a hard failure instead of
    being averaged away (or, worse, poisoning ``statistics.median`` with NaN,
    for which every threshold comparison is False and the gate would pass).
    """
    reasons = []
    for case in cases:
        for side in ("baseline", "candidate"):
            for index, rep in enumerate(raw.get(side, {}).get(case, [])):
                for field in SAMPLE_FIELDS:
                    value = rep.get(field)
                    if value is None:
                        continue
                    if not (finite(value) and value > 0):
                        reasons.append(
                            f"unusable_sample:{case}.{side}.{field}_{index}={value}"
                        )
    return reasons


def verdict(failure_reasons: list[str]) -> bool:
    """The gate passes only with no failure reason at all."""
    return not failure_reasons


def decide(
    metrics: dict,
    rounds: list[dict],
    args: argparse.Namespace,
    sentinel_cases: set[str],
) -> tuple[float | None, list[str]]:
    """Turn measured metrics into ``(perf_index, failure_reasons)``.

    Pure (no I/O, no module state) so the verdict can be regression-tested
    without loading a model.  Every comparison is finite-safe: ratios come from
    :func:`collect`, which keeps only finite positive samples, and a
    non-finite ``perf_index`` is itself a hard failure because ``nan < limit``
    is False.
    """
    reasons: list[str] = []

    # Per-case CV: every case, both sides.  Sentinel cases still report CV
    # but only a severe breach fails, because the change cannot affect them.
    for case, item in metrics.items():
        limit = args.sentinel_max_cv if case in sentinel_cases else args.max_cv
        exempt = case in sentinel_cases
        for side in ("baseline", "candidate"):
            samples = item[side].get("samples", 0)
            if samples < args.min_samples and not exempt:
                reasons.append(
                    f"{case}.{side}.insufficient_samples={samples}<{args.min_samples}"
                )
            for key in ("primary_tok_s_cv", "ttft_cv"):
                value = item[side].get(key)
                if value is None:  # cv() cannot be computed from <2 samples
                    if not exempt:
                        reasons.append(f"{case}.{side}.{key}_missing")
                elif value > limit:
                    reasons.append(f"{case}.{side}.{key}={value:.3f}>{limit}")

    # A decode case must be judged on decode throughput.  ``collect`` falls back
    # to ``out_tok_s`` when no decode sample survived, which is only right for
    # prefill_512: on a decode case the fallback silently swaps in TTFT-inclusive
    # throughput, and when just one side lost decode the ratio divides candidate
    # ``out_tok_s`` by baseline ``decode_tok_s``.  No threshold catches that -- it
    # reads as a large win (measured: perf_index 1.57 with no failure reason).
    # The key is present-but-None exactly when collect measured nothing, so
    # synthetic metrics that never carried the key stay out of scope.
    for case in ("decode_b1", "decode_b8"):
        item = metrics.get(case) or {}
        for side in ("baseline", "candidate"):
            side_metrics = item.get(side) or {}
            if side_metrics.get("decode_tok_s", "absent") is None:
                reasons.append(f"primary_metric_missing:{case}.{side}.decode_tok_s")

    ratios = {
        "decode_b1": metrics["decode_b1"].get("ratio_tok_s"),
        "decode_b8": metrics["decode_b8"].get("ratio_tok_s"),
        "prefill_512": metrics["prefill_512"].get("ratio_ttft_base_over_candidate"),
    }
    floors = CASE_FLOORS
    for case, value in ratios.items():
        floor = args.sentinel_min_ratio if case in sentinel_cases else floors[case]
        if value is not None and value < floor:
            reasons.append(f"{case}_regressed:{value:.3f}")
    r_b1, r_b8, r_pre = ratios["decode_b1"], ratios["decode_b8"], ratios["prefill_512"]

    perf_index: float | None = None
    if r_b1 and r_b8 and r_pre:
        perf_index = (r_b1 * r_b8 * r_pre) ** (1.0 / 3.0)
        if not math.isfinite(perf_index):
            reasons.append(f"perf_index_not_finite:{perf_index}")
        elif perf_index < args.min_perf_index:
            reasons.append(f"perf_index={perf_index:.3f}<{args.min_perf_index}")
    else:
        reasons.append("missing_metric")

    if not args.no_consistency and args.rounds < MIN_ROUNDS_FOR_CONSISTENCY:
        # The rule is a median over per-round perf_index, so ``--rounds 1`` used
        # to skip this whole block while ``config.consistency.enabled`` was
        # still recorded as true: the artifact claimed an enforced rule for a
        # run that never applied it, and the run could pass on the pooled
        # ratios alone.  One round is still allowed, but it has to say so with
        # --no-consistency (which records enabled=false and drops the claim).
        reasons.append(f"consistency_not_enforced:rounds={args.rounds}<{MIN_ROUNDS_FOR_CONSISTENCY}")
    elif consistency_enforced(args):
        values = [r.get("perf_index") for r in rounds if finite(r.get("perf_index"))]
        # A round only carries a perf_index when all three of its case ratios are
        # finite, so `values` can be shorter than --rounds -- or empty -- when a
        # round lost one case.  That used to be treated as "nothing to check" and
        # the run could still pass on the pooled ratios alone, i.e. a gate could
        # certify a run with zero complete ABBA rounds.  Missing rounds fail
        # closed instead; --no-consistency remains the explicit opt-out.
        if len(values) < args.rounds:
            reasons.append(f"rounds_incomplete:{len(values)}/{args.rounds}")
        # Median (not every round) so one noisy round does not veto a real
        # win; a genuine regression still moves the median below 1.0.
        elif median(values) <= 1.0:
            reasons.append("rounds_not_consistent:" + ",".join(f"{v:.3f}" for v in values))
    return perf_index, reasons


def case_ratio(case: str, base: dict, cand: dict) -> float | None:
    if case == "prefill_512":
        return ratio(base["ttft_p50_ms"], cand["ttft_p50_ms"])
    return ratio(cand["primary_tok_s"], base["primary_tok_s"])


class BenchServer:
    """A warm bench_gate process speaking one JSON line per command."""

    def __init__(self, repo: Path, tag: str, args: argparse.Namespace, log: Path):
        self.tag = tag
        self.log_path = log
        self.log = log.open("w")
        cmd = [
            sys.executable, str(BENCH),
            "--repo", str(repo),
            "--model", args.model,
            "--golden", args.golden,
            "--out", str(Path(log).with_suffix(".run.json")),
            "--tag", tag,
            "--run-id", args.run_id,
            "--threads", str(args.threads),
            "--reps", "1",
            "--serve",
            "--no-prefix-cache",
        ]
        self.proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log,
            text=True, bufsize=1,
        )
        ready = self._readline(timeout=180)
        if not ready or not ready.get("ready"):
            self.close()
            raise RuntimeError(f"{tag} server failed to become ready; see {log}")

    def _readline(self, timeout: float) -> dict | None:
        if self.proc.stdout is None:
            raise RuntimeError(f"{self.tag} has no stdout pipe to read from")
        fd = self.proc.stdout.fileno()
        deadline = time.time() + timeout
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                return None
            ready, _, _ = select.select([fd], [], [], min(remaining, 1.0))
            if ready:
                line = self.proc.stdout.readline()
                if line:
                    return json.loads(line)
                return None
            if self.proc.poll() is not None:
                return None

    def run_case(self, case: str, reps: int = 1) -> list[dict]:
        if self.proc.stdin is None or self.proc.stdout is None:
            raise RuntimeError(f"{self.tag} is not connected to a live server")
        self.proc.stdin.write(json.dumps({"case": case, "reps": reps}) + "\n")
        self.proc.stdin.flush()
        line = self._readline(timeout=300)
        if line is None:
            raise RuntimeError(f"{self.tag} server died during {case}; see {self.log_path}")
        return line["reps"]

    def close(self) -> None:
        try:
            if self.proc.poll() is None and self.proc.stdin:
                self.proc.stdin.write(json.dumps({"stop": True}) + "\n")
                self.proc.stdin.flush()
                self.proc.wait(timeout=15)
        except Exception:
            pass
        finally:
            if self.proc.poll() is None:
                self.proc.kill()
            if not self.log.closed:
                self.log.close()


def pass_windows(rounds: int) -> list[tuple[str, int, int, tuple[str, str]]]:
    """Split ``rounds`` into the two opposite-start-order passes.

    A/A calibration showed that the *second* server started is ~2% faster even
    with identical code (page-cache/hugepage/clock order effects), so the round
    range is cut in two passes that start the servers in opposite order and let
    the pooled medians cancel that bias.

    The cancellation is only exact when the two passes are the same length.
    ``(rounds + 1) // 2`` -- the previous form -- hands the extra round of an
    odd ``rounds`` to the baseline-first pass, and in that pass the *candidate*
    is the second server, so the leftover of the bias lands on the candidate:
    ~+0.67% at ``--rounds 3``, in the direction that can turn a failing gate
    into a passing one.  Floor division keeps the documented even geometry
    (``--rounds 4`` -> 2 + 2) byte-identical and gives the leftover round to
    the candidate-first pass, where the baseline is the second server, so an
    odd run errs against the candidate instead of for it.
    """
    if rounds < 1:
        raise ValueError(f"rounds must be >= 1, got {rounds}")
    first = rounds // 2
    return [
        ("baseline-first", 0, first, ("baseline", "candidate")),
        ("candidate-first", first, rounds, ("candidate", "baseline")),
    ]


def close_servers(servers: dict, keep: bool = False) -> list[str]:
    """Close every warm ``BenchServer`` unless the caller asked to keep them.

    ``--keep-servers`` is the documented escape hatch for a failed or timed-out
    gate: it has to preserve the server-side log that is otherwise lost when
    the teardown fires.  The teardown is the only caller, and it returns the
    tags it actually closed so the behaviour is observable without starting a
    server.  With ``keep`` false this is byte-for-byte the old close loop.
    """
    if keep:
        return []
    closed: list[str] = []
    for tag, server in servers.items():
        server.close()
        closed.append(tag)
    return closed


def main() -> None:
    args = parse_args()
    if args.rounds < MIN_ROUNDS_FOR_CONSISTENCY and not args.no_consistency:
        # Fail closed up front, before a worktree is materialised or an engine is
        # warmed: a single round cannot enforce the consistency rule, so the run
        # would have to certify a rule it never applied.  decide() carries the
        # same guard for programmatic callers that build the verdict directly.
        raise SystemExit(
            f"consistency_not_enforced:rounds={args.rounds}<{MIN_ROUNDS_FOR_CONSISTENCY}"
        )
    if not args.model:
        raise SystemExit("--model or MINI_VLLM_BENCH_MODEL is required")
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    run_id = args.run_id or time.strftime("%Y%m%d-%H%M%S")
    args.run_id = run_id
    # A1: a crashed predecessor's marker would be sampled as OUR dirty file.
    # Sweep it here -- after the mkdir, before the worktree sample and before
    # arming -- so a dead run's leftovers cannot fail this one.
    _sweep_stale_in_flight(out_dir)

    candidate_repo = Path(args.candidate_repo).resolve()
    candidate_sha = git(candidate_repo, "rev-parse", "HEAD")
    candidate_branch = git(candidate_repo, "rev-parse", "--abbrev-ref", "HEAD")
    candidate_dirty = bool(git(candidate_repo, "status", "--porcelain"))
    # A15: the marker may only appear once the worktree sample above is taken.
    # Written any earlier, an in-repo ``--out`` makes ``git status --porcelain``
    # report the marker itself and the gate fails with candidate_worktree_dirty
    # (D1).  It must still precede the measured window, which opens at ``start``.
    in_flight = _mark_in_flight(out_dir, run_id)
    baseline_sha = git(candidate_repo, "rev-parse", f"{args.baseline_ref}^{{commit}}")

    model_sha = subprocess.run(
        ["sha256sum", str(Path(args.model) / "model.safetensors")],
        capture_output=True, text=True, check=True,
    ).stdout.split()[0]

    tmp = Path(tempfile.mkdtemp(prefix="mini-vllm-baseline-"))
    worktree = tmp / "repo"
    # Sampled BEFORE the first sample of the first round: the close sample alone
    # (see `comparison["loadavg"]`) cannot separate "the box was already loaded"
    # from "the box became loaded inside the window".
    env_start = _loadavg()
    start = time.perf_counter()
    comparison: dict = {
        "schema_version": 2,
        "kind": "gate_comparison",
        "run_id": run_id,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "candidate": {
            "repo": str(candidate_repo),
            "sha": candidate_sha,
            "branch": candidate_branch,
            "dirty": candidate_dirty,
        },
        "baseline": {"ref": args.baseline_ref, "sha": baseline_sha, "worktree": str(worktree)},
        "model": args.model,
        "model_sha256": model_sha,
        "config": {
            "threads": args.threads,
            "reps": args.reps,
            "rounds": args.rounds,
            "order": "warm engines, ABBA x rounds, two passes with opposite start order",
            "prefix_cache": False,
            "cases": list(CASES),
            # The acceptance function: without these, a reader of the artifact
            # cannot tell which thresholds judged it (an undeclared sentinel or
            # a lax --min-perf-index used to survive only in prose).
            "min_perf_index": args.min_perf_index,
            "min_samples": args.min_samples,
            "max_cv": args.max_cv,
            "sentinel_min_ratio": args.sentinel_min_ratio,
            "sentinel_max_cv": args.sentinel_max_cv,
            "floors": dict(CASE_FLOORS),
            "consistency": {
                # ``enabled`` is the request, ``enforced`` whether enough rounds
                # exist for the rule to judge; they differ exactly on --rounds 1,
                # which main() now refuses without --no-consistency.
                "enforced": consistency_enforced(args),
                "enabled": not args.no_consistency,
                "rule": CONSISTENCY_RULE,
                "threshold": CONSISTENCY_THRESHOLD,
            },
            "burn_in": args.burn_in,
            "cooldown": args.cooldown,
            "golden": str(args.golden),
            "accuracy": bool(args.accuracy),
        },
        "rounds": [],
        "accuracy": None,
        "metrics": {},
        "perf_index": None,
        "passed": False,
        "failure_reasons": [],
    }

    try:
        git(candidate_repo, "worktree", "add", "--detach", str(worktree), baseline_sha)
        raw: dict[str, dict[str, list[dict]]] = {
            "baseline": {case: [] for case in CASES},
            "candidate": {case: [] for case in CASES},
        }
        # Both passes restart both engines; see pass_windows() for why the split
        # has to be equal length to cancel the second-server bias.
        passes = pass_windows(args.rounds)
        abba = [("baseline", 0), ("candidate", 0), ("candidate", 1), ("baseline", 1)]
        baab = [("candidate", 0), ("baseline", 0), ("baseline", 1), ("candidate", 1)]
        for pass_index, (label, lo, hi, start_order) in enumerate(passes):
            if lo >= hi:
                continue
            print(f"[gate] pass {pass_index + 1} ({label}): rounds {lo + 1}-{hi}", flush=True)
            servers = {}
            for tag in start_order:
                repo = worktree if tag == "baseline" else candidate_repo
                servers[tag] = BenchServer(
                    repo, tag, args, out_dir / f"{tag}_server_p{pass_index + 1}.log"
                )
            try:
                for _ in range(args.burn_in):
                    for case in CASES:
                        for tag in start_order:
                            servers[tag].run_case(case, reps=1)
                print(f"[gate] pass {pass_index + 1} burn-in done", flush=True)

                for round_index in range(lo, hi):
                    # ABBA: the two candidate samples sit between the two
                    # baseline samples, cancelling monotonic drift inside a
                    # round.  Alternate the pattern per round as well.
                    plan = abba if (round_index - lo) % 2 == 0 else baab
                    row: dict = {
                        "round": round_index + 1,
                        "order": "ABBA" if plan is abba else "BAAB",
                        "start_order": label,
                    }
                    for case_index, case in enumerate(CASES):
                        if case_index and args.cooldown > 0:
                            time.sleep(args.cooldown)
                        for tag, _ in plan:
                            reps = servers[tag].run_case(case, reps=args.reps)
                            raw[tag][case].extend(reps)
                        base = collect(raw["baseline"][case][-2 * args.reps:])
                        cand = collect(raw["candidate"][case][-2 * args.reps:])
                        row[case] = case_ratio(case, base, cand)
                    triad = [row.get("decode_b1"), row.get("decode_b8"), row.get("prefill_512")]
                    if all(finite(v) for v in triad):
                        row["perf_index"] = (triad[0] * triad[1] * triad[2]) ** (1.0 / 3.0)
                    comparison["rounds"].append(row)
                    print(f"[gate] round {round_index + 1}/{args.rounds}: {json.dumps(row)}", flush=True)
            finally:
                close_servers(servers, args.keep_servers)

        for case in CASES:
            base = collect(raw["baseline"][case])
            cand = collect(raw["candidate"][case])
            item = {"baseline": base, "candidate": cand,
                    "ratio_tok_s" if case != "prefill_512" else "ratio_ttft_base_over_candidate":
                        case_ratio(case, base, cand)}
            comparison["metrics"][case] = item

        (out_dir / "raw.json").write_text(json.dumps(raw, indent=2) + "\n")

        if candidate_dirty:
            comparison["failure_reasons"].append("candidate_worktree_dirty")

        comparison["loadavg"] = _loadavg()

        # Provenance: ``argv`` alone captures every CLI override, so the config
        # block above can be audited against what was actually typed.
        comparison["provenance"] = {
            "argv": [str(ROOT / "scripts" / "run_gate.py"), *sys.argv[1:]],
            "gate_script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "python_version": platform.python_version(),
            "torch_version": _torch_version(),
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            # G4 field list (RELEASE_STANDARD.md "开始/结束 loadavg") -- the same
            # pair, taken at the two ends of the measured window, kept inside
            # provenance so record_ledger.py copies it verbatim into the ledger.
            "env_start": env_start,
            "env_end": comparison["loadavg"],
        }

        sentinel_cases = {c.strip() for c in args.sentinel_cases.split(",") if c.strip()}
        if sentinel_cases - set(CASES):
            raise SystemExit(f"unknown sentinel cases: {sorted(sentinel_cases - set(CASES))}")
        comparison["config"]["sentinel_cases"] = sorted(sentinel_cases)

        comparison["perf_index"], gate_reasons = decide(
            comparison["metrics"], comparison["rounds"], args, sentinel_cases
        )
        comparison["failure_reasons"].extend(sample_failure_reasons(raw))
        comparison["failure_reasons"].extend(gate_reasons)

        if args.accuracy:
            acc_path = out_dir / "accuracy.json"
            # A reused --out directory can still hold the PREVIOUS run's payload.
            # Delete it before the check runs: a stale ``passed: true`` copied next
            # to ``accuracy_failed`` is a green accuracy square for a check that
            # never completed in this run.
            try:
                acc_path.unlink()
            except FileNotFoundError:
                pass
            cmd = [
                sys.executable, str(ROOT / "benchmarks" / "check_accuracy.py"),
                "--repo", str(candidate_repo),
                "--model", args.model,
                "--golden", args.golden,
                "--out", str(acc_path),
                "--threads", str(args.threads),
            ]
            proc = subprocess.run(cmd)
            # Only this run's own success may bind the payload to the comparison.
            if proc.returncode == 0 and acc_path.exists():
                comparison["accuracy"] = json.loads(acc_path.read_text())
            if proc.returncode != 0:
                comparison["failure_reasons"].append("accuracy_failed")
            elif not acc_path.exists():
                comparison["failure_reasons"].append("accuracy_missing")

        comparison["passed"] = verdict(comparison["failure_reasons"])
        comparison["duration_s"] = time.perf_counter() - start
        (out_dir / "comparison.json").write_text(json.dumps(comparison, indent=2) + "\n")
        print(json.dumps(
            {
                "perf_index": comparison["perf_index"],
                "passed": comparison["passed"],
                "failure_reasons": comparison["failure_reasons"],
            },
            indent=2,
        ))
        if not comparison["passed"]:
            raise SystemExit(1)
    finally:
        # A15: first, and outside the worktree teardown that can raise.  Cleared
        # only when ``comparison.json`` was actually written: a marker that
        # outlives a crashed gate is the reader's evidence that this dir has no
        # record, and the reader (dead pid / age > ttl) turns it into a judged
        # dir instead of a permanent A15-inflight-skip.
        if in_flight:
            _clear_in_flight(out_dir, out_dir / "comparison.json", run_id)
        try:
            git(candidate_repo, "worktree", "remove", "--force", str(worktree))
        except Exception:
            pass
        try:
            tmp.rmdir()
        except OSError:
            pass


if __name__ == "__main__":
    main()
