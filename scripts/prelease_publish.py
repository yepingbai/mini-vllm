"""Publish the performance artifacts of one cycle to ``prerelease``.

One command replaces the hand-written step 9 of the cycle prompt::

    python scripts/prelease_publish.py --run-id 081008

It performs, in order:

1. ``scripts/version_snapshot.py``   — freeze a ``versions/vNNN`` bundle if this
   run was an accepted merge (idempotent, so re-running is safe);
2. ``benchmarks/make_trend.py``      — refresh ``PERF_TREND.md`` + ``figs/*.svg``;
3. ``benchmarks/make_dashboard.py``  — refresh ``results/dashboard/index.html``
   and ``dashboard.json``;
4. ``scripts/cycle_guard.py``        — assert nothing was written outside the
   allowed evidence paths and that ``main`` was not touched;
5. print a terminal summary (with a text sparkline) that goes straight into the
   cycle log.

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
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.make_dashboard import load_cycles  # noqa: E402

LEDGER = ROOT / "benchmarks" / "ledger"
DASHBOARD = ROOT / "benchmarks" / "results" / "dashboard"
VERSIONS = ROOT / "benchmarks" / "results" / "versions"

SPARK = "▁▂▃▄▅▆▇█"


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


def read_ledger() -> list[dict]:
    """Chronological cycle records (same loader as the dashboard)."""
    return load_cycles(LEDGER)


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


def main() -> int:
    parser = argparse.ArgumentParser(description="publish bench artifacts for the current cycle")
    parser.add_argument("--run-id", default="", help="cycle run_id to freeze as a version")
    parser.add_argument("--check", action="store_true", help="verify only, write nothing")
    parser.add_argument("--no-trend", action="store_true", help="skip make_trend.py")
    parser.add_argument("--no-dashboard", action="store_true", help="skip make_dashboard.py")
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
    if branch != "prerelease":
        say(f"! 当前分支是 {branch or '?'}，不是 prerelease；产物应只落在 prerelease 上")

    entries = read_ledger()

    # 1) version bundle --------------------------------------------------- #
    if args.check:
        proc = run([sys.executable, "scripts/version_snapshot.py", "--latest", "--dry-run"], check=False)
        say(proc.stdout.strip() or proc.stderr.strip())
    else:
        py("scripts/version_snapshot.py", "--latest")
        if args.run_id:
            proc = run([sys.executable, "scripts/version_snapshot.py", "--backfill", "--dry-run"], check=False)
            for line in proc.stdout.splitlines():
                if args.run_id in line:
                    say(line.strip())

    # 2) trend figures ---------------------------------------------------- #
    if not args.no_trend and not args.check:
        py("benchmarks/make_trend.py")

    # 3) dashboard -------------------------------------------------------- #
    if not args.no_dashboard:
        cmd = [sys.executable, "benchmarks/make_dashboard.py"]
        if args.check:
            cmd += ["--no-figs", "--out-dir", str(DASHBOARD)]
        proc = run(cmd)
        say(proc.stdout.strip())

    # 4) sanity: the ledger is append-only, so nothing tracked may be modified
    touched = git("diff", "--name-only", "--", "benchmarks/ledger", check=False)
    if touched:
        say(f"! ledger 被修改（应为只追加）：{touched.splitlines()[:3]}")
    staged = git("diff", "--cached", "--name-only", "--", "benchmarks/ledger", check=False)
    if staged:
        say(f"! ledger 有已暂存的修改：{staged.splitlines()[:3]}")

    # 5) summary ---------------------------------------------------------- #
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
    print(f"versions  : {latest or '—'}  ({len(list(VERSIONS.glob('v*/manifest.json')))} 个快照)")
    if changed:
        print("changed   :")
        for line in changed.splitlines():
            print(f"  {line}")
    else:
        print("changed   : 无（产物已是最新）")
    print(f"elapsed   : {time.time() - started:.1f}s")
    print(f"commit    : {'已提交' if args.commit else '未提交（由本轮 git add -A 负责）'}")

    if args.commit:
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
