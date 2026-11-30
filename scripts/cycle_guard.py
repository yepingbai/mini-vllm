"""Atomic-ish cycle lock + branch bootstrap for the 10-minute optimizer.

Why not ``flock``?  The scheduled session is not one long-lived process: the PM
runs separate shell commands across the cycle.  An atomic ``mkdir`` lock with a
TTL and an explicit release is the simplest thing that prevents two cycles from
benchmarking at the same time (which would invalidate the numbers).

Commands::

    python scripts/cycle_guard.py start --agent agent1
    python scripts/cycle_guard.py heartbeat --run-id 20261130-113000  # required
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


def _owner_of(lock_dir: Path) -> dict | None:
    """Read owner.json from an already-detached lock directory."""
    try:
        return json.loads((lock_dir / "owner.json").read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _detach_lock() -> tuple[Path | None, dict]:
    """Atomically take the live lock dir out of the way.

    ``rename`` is atomic, so exactly one process can win it: whoever wins
    becomes the sole holder of the tree and is the only one allowed to delete
    it.  Nobody can be looking at a directory that is deleted underneath them,
    because the deletion target is a private name, not ``LOCK``.
    """
    if not LOCK.exists():
        return None, {"released": True, "note": "no_lock"}
    aside = STATE / f".releasing-{os.getpid()}-{time.time_ns()}"
    try:
        LOCK.rename(aside)
    except FileNotFoundError:  # lost the race to another release
        return None, {"released": True, "note": "already_released"}
    except OSError as exc:  # e.g. LOCK is a stray regular file
        return None, {"released": False, "reason": "detach_failed", "error": str(exc)}
    return aside, {}


def _drop(path: Path) -> None:
    """Delete a detached lock tree without ever raising."""
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=True)
        return
    try:
        path.unlink()
    except OSError:
        pass


def _reattach(aside: Path) -> bool:
    """Put a detached lock back, never replacing a dir someone re-acquired.

    ``mkdir`` is the atomic claim: if it raises, another owner already holds
    ``LOCK`` and we leave their directory alone (our copy stays on disk as
    ``aside`` for forensics instead of being destroyed).
    """
    try:
        LOCK.mkdir()
    except OSError:
        return False
    try:
        for child in aside.iterdir():
            child.rename(LOCK / child.name)
        aside.rmdir()
    except OSError:
        return False
    return True


def release_checked(expected_run_id: str | None = None, *, force: bool = False) -> dict:
    """Release only the lock this run owns; verify ownership *after* detaching.

    The old code read OWNER, compared run_id and then deleted ``LOCK`` as a
    separate step, so an owner that acquired in between had its fresh lock
    deleted.  Here the comparison happens on the directory we have already
    moved aside: if it turns out to belong to someone else, it is put back and
    nothing is deleted.
    """
    aside, info = _detach_lock()
    if aside is None:
        return info

    owner = _owner_of(aside)
    if force:
        ok = True
    elif expected_run_id is None:
        # start()'s failure paths: we own an ownerless lock dir, so an
        # owner.json appearing here means someone else now holds the lock.
        ok = owner is None
    else:
        ok = owner is not None and owner.get("run_id") == expected_run_id

    if not ok:
        restored = _reattach(aside)
        payload = {
            "released": False,
            "reason": "run_id_mismatch" if owner else "owner_unverifiable",
            "holder": owner,
            "restored": restored,
        }
        if not restored:
            payload["held_as"] = str(aside)
        return payload

    _drop(aside)
    return {"released": True, "run_id": (owner or {}).get("run_id")}


def release_lock() -> dict:
    """Unconditional recovery release (no ownership proof). Rename-first only."""
    return release_checked(force=True)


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


def _release_failed_start() -> dict | None:
    """Release the ownerless lock we took, or report why it was not ours."""
    res = release_checked(None)
    return None if res.get("released") else res


def cmd_start(args: argparse.Namespace) -> None:
    acquired, owner = acquire(args.ttl_min)
    if not acquired:
        emit({"acquired": False, "reason": "lock_busy", "holder": owner,
              "age_s": round(lock_age_s(), 1)})
        return

    try:
        status = git("status", "--porcelain=v1")
        if status:
            warn = _release_failed_start()
            payload = {
                "acquired": False,
                "reason": "dirty_worktree",
                "files": status.splitlines(),
                "hint": "commit/stash manually; the cycle will not touch your changes",
            }
            if warn:
                payload["lock_warning"] = warn
            emit(payload)
            return

        try:
            git("rev-parse", "--verify", "prerelease")
        except RuntimeError:
            warn = _release_failed_start()
            payload = {"acquired": False, "reason": "missing_prerelease_branch"}
            if warn:
                payload["lock_warning"] = warn
            emit(payload)
            return

        git("checkout", "prerelease")
        ensure_branch(args.agent, args.run_id)
    except Exception as exc:  # noqa: BLE001
        warn = _release_failed_start()
        payload = {"acquired": False, "reason": "bootstrap_failed", "error": str(exc)}
        if warn:
            payload["lock_warning"] = warn
        emit(payload)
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
    # No --run-id keeps the documented break-glass behaviour (unconditional
    # release); with --run-id the check happens after the atomic detach.
    res = release_checked(args.run_id, force=args.run_id is None)
    if not res.get("released"):
        emit(res)
        return
    if res.get("run_id") is None:
        emit({"released": True, "note": "no owner.json; removed lock dir"})
        return
    emit({"released": True, "run_id": res.get("run_id")})


def cmd_heartbeat(args: argparse.Namespace) -> None:
    """Refresh a lock's TTL, but only for the run that owns it.

    Fail-closed: a missing ``--run-id`` or a run id that does not match
    ``owner.json`` refuses with exit 1 instead of assuming ownership.  The old
    behaviour skipped the owner check when ``--run-id`` was omitted, so any
    process could keep an arbitrary (possibly dead) cycle's lock alive forever.
    """
    owner = read_owner()
    if owner is None:
        emit({"ok": False, "reason": "no_lock"})
        sys.exit(1)
    run_id = getattr(args, "run_id", None)
    if not run_id:
        emit({
            "ok": False,
            "reason": "missing_run_id",
            "hint": "heartbeat must prove ownership: pass --run-id <run_id>",
        })
        sys.exit(1)
    if owner.get("run_id") != run_id:
        emit({"ok": False, "reason": "run_id_mismatch", "holder": owner})
        sys.exit(1)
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
    heartbeat.add_argument("--run-id", required=True)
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
