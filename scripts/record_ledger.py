"""Write one auditable ledger entry from a gate comparison.

The ledger is append-only in spirit: each run gets its own JSON file under
``benchmarks/ledger/``.  Never edit a past entry; add a new one.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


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
    args = parser.parse_args()

    comparison = json.loads(Path(args.comparison).read_text())
    accuracy = comparison.get("accuracy") or {}
    perf_ok = bool(comparison.get("passed"))
    accuracy_ok = bool(accuracy.get("passed"))
    accepted = args.decision == "accepted"
    if accepted and not (perf_ok and accuracy_ok):
        raise SystemExit("refusing to record accepted: performance or accuracy gate did not pass")
    if accepted and not args.tl_signoff:
        raise SystemExit("refusing to record accepted: missing --tl-signoff")

    gates = {
        "G0_scope": bool(args.tl_approval),
        "G1_tests": None,  # filled by ci_local.sh / caller if available
        "G2_accuracy": accuracy_ok,
        "G3_performance": perf_ok,
        "G4_reproducibility": not any("cv" in r for r in comparison.get("failure_reasons", [])),
        "G5_review": bool(args.tl_signoff) if accepted else False,
        "G6_merge": False,
    }
    tests_path = Path(args.comparison).parent / "pytest.json"
    if tests_path.exists():
        try:
            gates["G1_tests"] = bool(json.loads(tests_path.read_text()).get("passed"))
        except json.JSONDecodeError:
            gates["G1_tests"] = None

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
        "perf_index": comparison.get("perf_index"),
        "candidate": comparison.get("candidate"),
        "baseline": comparison.get("baseline"),
        "metrics": comparison.get("metrics"),
        "accuracy": {
            "passed": accuracy.get("passed"),
            "exact": accuracy.get("exact"),
            "total": accuracy.get("total"),
            "token_agreement": accuracy.get("token_agreement"),
        },
        "failure_reasons": comparison.get("failure_reasons", []),
        "gates": gates,
        "main_touched": False,
        "gate_duration_s": comparison.get("duration_s"),
    }
    out = Path(args.out_dir) / f"{args.run_id}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        raise SystemExit(f"{out} already exists; ledger entries are immutable")
    out.write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
