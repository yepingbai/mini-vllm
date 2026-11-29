"""Atomic-ish cycle lock + branch bootstrap for the 10-minute optimizer.

Why not ``flock``?  The scheduled session is not one long-lived process: the PM
runs separate shell commands across the cycle.  An atomic ``mkdir`` lock with a
TTL and an explicit release is the simplest thing that prevents two cycles from
benchmarking at the same time (which would invalidate the numbers).

Commands::

    python scripts/cycle_guard.py start --agent agent1
    python scripts/cycle_guard.py heartbeat --run-id 20261130-113000
    python scripts/cycle_guard.py release --run-id 20261130-113000
    python scripts/cycle_guard.py status
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".orchestrator"
LOCK = STATE / "cycle.lock"
OWNER = LOCK / "owner.json"


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def git(*args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(ROOT), *args],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {out.stderr.strip()}")
    return out.stdout.strip()


def emit(payload: dict) -> None:
    print(json.dumps(payload, ensure_ascii=False))


def read_owner() -> dict | None:
    try:
        return json.loads(OWNER.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def lock_age_s() -> float:
    try:
        return time.time() - LOCK.stat().st_mtime
    except OSError:
        return 0.0


def release_lock() -> None:
    shutil.rmtree(LOCK, ignore_errors=True)


def acquire(ttl_min: int) -> tuple[bool, dict | None]:
    STATE.mkdir(parents=True, exist_ok=True)
    if LOCK.exists():
        owner = read_owner()
        age = lock_age_s()
        if age <= ttl_min * 60:
            return False, owner
        # Stale: the previous cycle crashed or exceeded the TTL. Move it aside
        # atomically, then retry mkdir; never remove a lock that may be active.
        stale = STATE / f"stale-{int(time.time())}"
        try:
            LOCK.rename(stale)
        except OSError:
            return False, owner
        shutil.rmtree(stale, ignore_errors=True)
    try:
        LOCK.mkdir()
        return True, None
    except FileExistsError:
        return False, read_owner()


def cmd_start(args: argparse.Namespace) -> None:
    acquired, owner = acquire(args.ttl_min)
    if not acquired:
        emit({"acquired": False, "reason": "lock_busy", "holder": owner,
              "age_s": round(lock_age_s(), 1)})
        return

    try:
        status = git("status", "--porcelain=v1")
        if status:
            release_lock()
            emit({
                "acquired": False,
                "reason": "dirty_worktree",
                "files": status.splitlines(),
                "hint": "commit/stash manually; the cycle will not touch your changes",
            })
            return

        try:
            git("rev-parse", "--verify", "prerelease")
        except RuntimeError:
            release_lock()
            emit({"acquired": False, "reason": "missing_prerelease_branch"})
            return

        git("checkout", "prerelease")
        ensure_branch(args.agent, args.run_id)
    except Exception as exc:  # noqa: BLE001
        release_lock()
        emit({"acquired": False, "reason": "bootstrap_failed", "error": str(exc)})
        return


def ensure_branch(agent: str, run_id: str | None) -> None:
    if not run_id:
        run_id = time.strftime("%H%M%S")
    base_sha = git("rev-parse", "HEAD")
    branch = f"bench-dev-improved-{run_id}-{agent}"
    existing = git("branch", "--list", branch).strip()
    if existing:
        suffix = 2
        while git("branch", "--list", f"{branch}-r{suffix}").strip():
            suffix += 1
        branch = f"{branch}-r{suffix}"
    git("checkout", "-b", branch, base_sha)
    owner = {
        "run_id": run_id,
        "agent": agent,
        "branch": branch,
        "base_sha": base_sha,
        "started_at": now_iso(),
        "pid": os.getpid(),
        "host": os.uname().nodename,
    }
    OWNER.write_text(json.dumps(owner, indent=2) + "\n")
    emit({
        "acquired": True,
        "run_id": run_id,
        "branch": branch,
        "base_sha": base_sha,
        "repo": str(ROOT),
        "lock_ttl_min": 30,
        "hint": "release with: python scripts/cycle_guard.py release --run-id " + run_id,
    })


def cmd_release(args: argparse.Namespace) -> None:
    owner = read_owner()
    if owner is None:
        release_lock()
        emit({"released": True, "note": "no owner.json; removed lock dir"})
        return
    if args.run_id and owner.get("run_id") != args.run_id:
        emit({"released": False, "reason": "run_id_mismatch", "holder": owner})
        return
    release_lock()
    emit({"released": True, "run_id": owner.get("run_id")})


def cmd_heartbeat(args: argparse.Namespace) -> None:
    owner = read_owner()
    if owner is None:
        emit({"ok": False, "reason": "no_lock"})
        return
    if args.run_id and owner.get("run_id") != args.run_id:
        emit({"ok": False, "reason": "run_id_mismatch", "holder": owner})
        return
    LOCK.touch()
    OWNER.touch()
    emit({"ok": True, "run_id": owner.get("run_id"), "age_s": round(lock_age_s(), 1)})


def cmd_status(_: argparse.Namespace) -> None:
    owner = read_owner()
    emit({"locked": LOCK.exists(), "age_s": round(lock_age_s(), 1), "owner": owner})


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)

    start = sub.add_parser("start")
    start.add_argument("--agent", default="agent1")
    start.add_argument("--run-id", default=None)
    start.add_argument("--ttl-min", type=int, default=30)
    start.set_defaults(func=cmd_start)

    release = sub.add_parser("release")
    release.add_argument("--run-id", default=None)
    release.set_defaults(func=cmd_release)

    heartbeat = sub.add_parser("heartbeat")
    heartbeat.add_argument("--run-id", default=None)
    heartbeat.set_defaults(func=cmd_heartbeat)

    status = sub.add_parser("status")
    status.set_defaults(func=cmd_status)

    args = parser.parse_args()
    try:
        args.func(args)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(exc)}))
        sys.exit(1)


if __name__ == "__main__":
    main()
