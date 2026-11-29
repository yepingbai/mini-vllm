"""Paired ABBA performance gate: baseline checkout vs candidate checkout.

The baseline is materialised as a detached git worktree at ``--baseline-ref``
(usually ``prerelease``), so the candidate and the control are measured on the
same host, model, thread count and workload in the same cycle.

Usage::

    python scripts/run_gate.py \
      --baseline-ref prerelease \
      --candidate-repo . \
      --model /data/home/lucasbai/models/Qwen3-0.6B \
      --out /tmp/gate

Artifacts: ``baseline_*.json``, ``candidate_*.json``, ``comparison.json``.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "benchmarks" / "bench_gate.py"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-ref", default="prerelease")
    parser.add_argument("--candidate-repo", default=str(ROOT))
    parser.add_argument("--model", default=os.environ.get("MINI_VLLM_BENCH_MODEL", ""))
    parser.add_argument("--golden", default=str(ROOT / "benchmarks/golden/golden.json"))
    parser.add_argument("--out", required=True)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--reps", type=int, default=2)
    parser.add_argument("--rounds", type=int, default=2,
                        help="ABBA rounds; each round contributes 2 processes per side")
    parser.add_argument("--run-id", default="")
    parser.add_argument("--accuracy", action="store_true", help="also run the golden accuracy gate")
    parser.add_argument("--min-perf-index", type=float, default=1.03)
    parser.add_argument("--max-cv", type=float, default=0.08)
    parser.add_argument("--no-consistency", action="store_true",
                        help="do not require every ABBA round to point the same way")
    return parser.parse_args()


def git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, timeout=15,
    )
    if out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {out.stderr.strip()}")
    return out.stdout.strip()


def median(values: list[float]) -> float | None:
    clean = [v for v in values if v is not None]
    return statistics.median(clean) if clean else None


def cv(values: list[float]) -> float | None:
    clean = [v for v in values if v is not None and v > 0]
    if len(clean) < 2:
        return None
    mean = statistics.fmean(clean)
    return statistics.pstdev(clean) / mean if mean else None


def run_one(repo: Path, tag: str, out: Path, args: argparse.Namespace, model_sha: str) -> dict:
    cmd = [
        sys.executable, str(BENCH),
        "--repo", str(repo),
        "--model", args.model,
        "--golden", args.golden,
        "--out", str(out),
        "--tag", tag,
        "--run-id", args.run_id,
        "--threads", str(args.threads),
        "--reps", str(args.reps),
        "--model-sha", model_sha,
    ]
    print(f"$ {' '.join(cmd)}")
    subprocess.run(cmd, check=True)
    return json.loads(out.read_text())


def collect(runs: list[dict], case: str) -> dict:
    """Pool every repetition from every process for one case."""
    out_values: list[float] = []
    ttft_values: list[float] = []
    for run in runs:
        for rep in run["cases"][case]["reps"]:
            if rep.get("out_tok_s") is not None:
                out_values.append(rep["out_tok_s"])
            if rep.get("ttft_p50_ms") is not None:
                ttft_values.append(rep["ttft_p50_ms"])
    return {
        "out_tok_s": median(out_values),
        "out_tok_s_values": out_values,
        "out_tok_s_cv": cv(out_values),
        "ttft_p50_ms": median(ttft_values),
        "ttft_values": ttft_values,
        "ttft_cv": cv(ttft_values),
    }


def ratio(candidate: float | None, baseline: float | None) -> float | None:
    if candidate is None or baseline is None or baseline <= 0:
        return None
    return candidate / baseline


def main() -> None:
    args = parse_args()
    if not args.model:
        raise SystemExit("--model or MINI_VLLM_BENCH_MODEL is required")
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    run_id = args.run_id or time.strftime("%Y%m%d-%H%M%S")
    args.run_id = run_id

    candidate_repo = Path(args.candidate_repo).resolve()
    candidate_sha = git(candidate_repo, "rev-parse", "HEAD")
    candidate_branch = git(candidate_repo, "rev-parse", "--abbrev-ref", "HEAD")
    candidate_dirty = bool(git(candidate_repo, "status", "--porcelain"))
    baseline_sha = git(candidate_repo, "rev-parse", f"{args.baseline_ref}^{{commit}}")

    model_sha = subprocess.run(
        ["sha256sum", str(Path(args.model) / "model.safetensors")],
        capture_output=True, text=True, check=True,
    ).stdout.split()[0]

    tmp = Path(tempfile.mkdtemp(prefix="mini-vllm-baseline-"))
    worktree = tmp / "repo"
    start = time.perf_counter()
    comparison: dict = {
        "schema_version": 1,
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
            "order": "ABBA x rounds",
            "cases": ["decode_b1", "decode_b8", "prefill_512"],
        },
        "accuracy": None,
        "metrics": {},
        "perf_index": None,
        "passed": False,
        "failure_reasons": [],
    }

    try:
        git(candidate_repo, "worktree", "add", "--detach", str(worktree), baseline_sha)
        baseline_runs: list[dict] = []
        candidate_runs: list[dict] = []
        # ABBA repeated over rounds: drift and frequency changes affect both
        # variants roughly equally, and each round yields an independent ratio
        # so a single lucky process cannot carry a merge.
        plan = [("baseline", 0), ("candidate", 0), ("candidate", 1), ("baseline", 1)]
        for round_index in range(args.rounds):
            round_runs: dict[str, list[dict]] = {"baseline": [], "candidate": []}
            for tag, _ in plan:
                index = round_index * 4 + len(round_runs[tag]) + 1
                repo = worktree if tag == "baseline" else candidate_repo
                path = out_dir / f"{tag}_r{round_index + 1}_{index}.json"
                data = run_one(repo, tag, path, args, model_sha)
                round_runs[tag].append(data)
            for tag in ("baseline", "candidate"):
                (baseline_runs if tag == "baseline" else candidate_runs).extend(round_runs[tag])
            comparison.setdefault("rounds", []).append({
                "round": round_index + 1,
                "baseline_runs": len(round_runs["baseline"]),
                "candidate_runs": len(round_runs["candidate"]),
            })

        for case in ("decode_b1", "decode_b8", "prefill_512"):
            base = collect(baseline_runs, case)
            cand = collect(candidate_runs, case)
            item = {"baseline": base, "candidate": cand}
            if case == "prefill_512":
                item["ratio_ttft_base_over_candidate"] = ratio(base["ttft_p50_ms"], cand["ttft_p50_ms"])
            else:
                item["ratio_tok_s"] = ratio(cand["out_tok_s"], base["out_tok_s"])
            comparison["metrics"][case] = item

        # Per-round direction check: a real win should reproduce, not depend on
        # one fast process. Recompute each round's ratio from its own samples.
        for round_index in range(args.rounds):
            b = baseline_runs[round_index * 2:(round_index + 1) * 2]
            c = candidate_runs[round_index * 2:(round_index + 1) * 2]
            row = comparison["rounds"][round_index]
            for case in ("decode_b1", "decode_b8", "prefill_512"):
                bs = collect(b, case)
                cs = collect(c, case)
                if case == "prefill_512":
                    row[case] = ratio(bs["ttft_p50_ms"], cs["ttft_p50_ms"])
                else:
                    row[case] = ratio(cs["out_tok_s"], bs["out_tok_s"])
            triad = [row.get("decode_b1"), row.get("decode_b8"), row.get("prefill_512")]
            if all(v is not None for v in triad):
                row["perf_index"] = (triad[0] * triad[1] * triad[2]) ** (1.0 / 3.0)

        if candidate_dirty:
            comparison["failure_reasons"].append("candidate_worktree_dirty")

        try:
            comparison["loadavg"] = os.getloadavg()
        except OSError:
            comparison["loadavg"] = None

        if not args.no_consistency and args.rounds > 1:
            values = [r.get("perf_index") for r in comparison["rounds"] if r.get("perf_index") is not None]
            if values and not all(v > 1.0 for v in values):
                comparison["failure_reasons"].append(
                    "rounds_not_consistent:" + ",".join(f"{v:.3f}" for v in values)
                )

        # Per-case CV: use the worst of throughput/TTFT across the four reps.
        for case, item in comparison["metrics"].items():
            for side in ("baseline", "candidate"):
                for key in ("out_tok_s_cv", "ttft_cv"):
                    value = item[side].get(key)
                    if value is not None and value > args.max_cv:
                        comparison["failure_reasons"].append(
                            f"{case}.{side}.{key}={value:.3f}>{args.max_cv}"
                        )

        r_b1 = comparison["metrics"]["decode_b1"].get("ratio_tok_s")
        r_b8 = comparison["metrics"]["decode_b8"].get("ratio_tok_s")
        r_pre = comparison["metrics"]["prefill_512"].get("ratio_ttft_base_over_candidate")
        if r_b1 is not None and r_b1 < 0.98:
            comparison["failure_reasons"].append(f"decode_b1_regressed:{r_b1:.3f}")
        if r_b8 is not None and r_b8 < 0.98:
            comparison["failure_reasons"].append(f"decode_b8_regressed:{r_b8:.3f}")
        if r_pre is not None and r_pre < 0.95:
            comparison["failure_reasons"].append(f"prefill_512_regressed:{r_pre:.3f}")

        if r_b1 and r_b8 and r_pre:
            comparison["perf_index"] = (r_b1 * r_b8 * r_pre) ** (1.0 / 3.0)
            if comparison["perf_index"] < args.min_perf_index:
                comparison["failure_reasons"].append(
                    f"perf_index={comparison['perf_index']:.3f}<{args.min_perf_index}"
                )
        else:
            comparison["failure_reasons"].append("missing_metric")

        if args.accuracy:
            acc_path = out_dir / "accuracy.json"
            cmd = [
                sys.executable, str(ROOT / "benchmarks" / "check_accuracy.py"),
                "--repo", str(candidate_repo),
                "--model", args.model,
                "--golden", args.golden,
                "--out", str(acc_path),
                "--threads", str(args.threads),
            ]
            proc = subprocess.run(cmd)
            if acc_path.exists():
                comparison["accuracy"] = json.loads(acc_path.read_text())
            if proc.returncode != 0:
                comparison["failure_reasons"].append("accuracy_failed")

        comparison["passed"] = not comparison["failure_reasons"]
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
