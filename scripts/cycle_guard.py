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

MAX_RUN_ID_SUFFIX = 32


class NoFreeRunId(RuntimeError):
    """No identifier is free in the ledger, the gate archive and the branches."""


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
        stamp = aside.stat()
    except OSError:
        stamp = None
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
    # ``mkdir`` and each ``rename`` bump the directory mtime, which is the only
    # staleness clock (``lock_age_s``, runbook "age 按锁目录 mtime 算").  Put the
    # old one back: a refused release is never progress -- it happens only when
    # the ownership proof failed -- so it must not rewind a lock that had
    # already aged past the TTL into looking brand new.
    if stamp is not None:
        try:
            os.utime(LOCK, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        except OSError:
            pass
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


def _lease_ttl_min(owner: dict | None, ttl_min: int) -> int:
    """The TTL that governs a *held* lock: its owner's declared lease.

    The caller's argument belongs to the caller; the record is the only place the
    holder's declaration survives (``ensure_branch`` writes it at start), so a
    ``--ttl-min 90`` cycle keeps its 90 minutes against a default peer.  A record
    without a usable lease -- every lock taken before the field existed -- falls
    back to the caller's value, which is also how a stuck lock stays reclaimable.
    """
    recorded = (owner or {}).get("lock_ttl_min")
    if isinstance(recorded, int) and not isinstance(recorded, bool) and recorded >= 1:
        return recorded
    return ttl_min


def acquire(ttl_min: int) -> tuple[bool, dict | None]:
    STATE.mkdir(parents=True, exist_ok=True)
    if LOCK.exists():
        owner = read_owner()
        age = lock_age_s()
        if age <= _lease_ttl_min(owner, ttl_min) * 60:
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


def _commit_sha(ref: str) -> str | None:
    """Resolve a fully qualified ref to a commit sha, or ``None`` if absent."""
    try:
        return git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    except RuntimeError:
        return None


def _rev_list_count(rev_range: str) -> int | None:
    """``git rev-list --count`` for the payload, or ``None`` if unanswerable."""
    try:
        return int(git("rev-list", "--count", rev_range))
    except (RuntimeError, ValueError):
        return None


def base_ref_refusal() -> dict | None:
    """Refuse to start unless local ``prerelease`` *equals* ``origin/prerelease``.

    Equality, deliberately not ancestry.  A local ref that lags the published
    tip is an *ancestor* of it, so ``git merge-base --is-ancestor`` answers
    "fine" for exactly the failure this guards: cycle 073003 cut at ``c684538``
    while ``origin/prerelease`` was ``b78bbc7`` (2 commits behind), and that
    stale sha was published as ``baseline_sha`` in an immutable version bundle.
    Ancestry cannot catch a behind ref; equality can.

    No threshold, no tunable, no override, and no fetch: the tracking ref is
    advanced by every push, so a stale tracking ref means the local clone has
    not been updated, which is precisely what must be fixed by hand.

    Returns ``None`` when the base is verifiable and current, otherwise the
    refusal payload to emit.  This runs before ``acquire()``: a refused start
    takes no lock and creates no branch, so it leaves nothing to clean up.
    """
    local = _commit_sha("refs/heads/prerelease")
    if local is None:
        return {
            "acquired": False,
            "reason": "missing_prerelease_branch",
            "hint": "create/fetch the local prerelease branch before starting a cycle",
        }

    origin = _commit_sha("refs/remotes/origin/prerelease")
    if origin is None:
        # Fail closed.  Skipping the check when origin is unreadable would
        # restore the silent-behind bug in its most likely form (a clone or
        # worktree that never fetched), and the base sha is immutable once
        # published.  The manual repair is one fetch, so refusing costs little.
        return {
            "acquired": False,
            "reason": "missing_origin_prerelease",
            "local_sha": local,
            "hint": "base unverifiable without origin/prerelease; run "
                    "git fetch origin prerelease:refs/remotes/origin/prerelease",
        }

    if local == origin:
        return None

    return {
        "acquired": False,
        "reason": "prerelease_stale",
        "local_sha": local,
        "origin_sha": origin,
        "behind_by": _rev_list_count(f"{local}..{origin}"),
        "ahead_by": _rev_list_count(f"{origin}..{local}"),
        "hint": "git checkout prerelease && "
                "git merge --ff-only refs/remotes/origin/prerelease",
    }


def cmd_start(args: argparse.Namespace) -> int:
    """Take the lock and cut the cycle branch.

    Returns 0 only when the cycle really started.  Every refusal path returns a
    non-zero code: ``main`` does ``sys.exit(args.func(args) or 0)``, so a bare
    ``return`` here would make a *refused* start exit 0 and a ``&&``-style
    shell would happily run the rest of the cycle on no branch at all.
    """
    refusal = base_ref_refusal()
    if refusal is not None:
        # Fail closed and loud: a shell that only checks $? must not see "0".
        emit(refusal)
        sys.exit(1)

    acquired, owner = acquire(args.ttl_min)
    if not acquired:
        # A busy lock is the documented "skip this cycle" answer, not a failure.
        emit({"acquired": False, "reason": "lock_busy", "holder": owner,
              "age_s": round(lock_age_s(), 1)})
        return 0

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
            return 1

        git("checkout", "prerelease")
        ensure_branch(args.agent, args.run_id, args.ttl_min)
    except NoFreeRunId as exc:
        # No identifier is provably free: refuse loudly instead of reusing an
        # archived one.  Release the lock taken above so the next cycle can run,
        # and let a shell that only checks $? see a failure.
        warn = _release_failed_start()
        payload = {"acquired": False, "reason": "run_id_exhausted", "error": str(exc)}
        if warn:
            payload["lock_warning"] = warn
        emit(payload)
        sys.exit(1)
    except Exception as exc:  # noqa: BLE001
        warn = _release_failed_start()
        payload = {"acquired": False, "reason": "bootstrap_failed", "error": str(exc)}
        if warn:
            payload["lock_warning"] = warn
        emit(payload)
        return 1


def ledger_path(run_id: str) -> Path:
    """Archived ledger entry for ``run_id`` (immutable once written)."""
    return ROOT / "benchmarks" / "ledger" / f"{run_id}.json"


def gate_dir(run_id: str) -> Path:
    """Archived gate-evidence directory for ``run_id``."""
    return ROOT / "benchmarks" / "results" / "gates" / run_id


def archive_taken(run_id: str) -> bool:
    """True when an immutable archive already owns ``run_id``.

    Both halves are checked.  Cycle 143001 found the *branch* taken but neither
    archive, so it reused the id and overwrote the archived ``no_gate.json`` /
    ``pytest.json`` under ``gates/143001/``.  A branch-only check cannot see that
    the evidence directory was already published.
    """
    return ledger_path(run_id).exists() or gate_dir(run_id).exists()


def resolve_run_id(base_run_id: str | None, agent: str, limit: int = MAX_RUN_ID_SUFFIX) -> str:
    """Return the single id used by the branch, receipt, lock owner and files.

    ``base_run_id`` defaults to the clock (``HHMMSS``).  A candidate is accepted
    only when the ledger, the gate archive *and* the branch are all free;
    otherwise it grows the same ``-rN`` suffix the branch used to grow alone, so
    the branch can never again say ``-r2`` while the receipt and the artifacts
    still say the base id.  Exhaustion is a hard failure: callers must not fall
    back to an archived identifier.
    """
    if not base_run_id:
        base_run_id = time.strftime("%H%M%S")
    for suffix in range(1, limit + 1):
        run_id = base_run_id if suffix == 1 else f"{base_run_id}-r{suffix}"
        if archive_taken(run_id):
            continue
        if git("branch", "--list", f"bench-dev-improved-{run_id}-{agent}").strip():
            continue
        return run_id
    raise NoFreeRunId(
        f"no free run id after {limit} suffixes for {base_run_id!r}"
    )


def ensure_branch(agent: str, run_id: str | None, ttl_min: int = 30) -> None:
    run_id = resolve_run_id(run_id, agent)
    base_sha = git("rev-parse", "HEAD")
    branch = f"bench-dev-improved-{run_id}-{agent}"
    git("checkout", "-b", branch, base_sha)
    owner = {
        "run_id": run_id,
        "agent": agent,
        "branch": branch,
        "base_sha": base_sha,
        "started_at": now_iso(),
        "pid": os.getpid(),
        "host": os.uname().nodename,
        "lock_ttl_min": ttl_min,
    }
    OWNER.write_text(json.dumps(owner, indent=2) + "\n")
    emit({
        "acquired": True,
        "run_id": run_id,
        "branch": branch,
        "base_sha": base_sha,
        "repo": str(ROOT),
        "lock_ttl_min": ttl_min,
        "hint": "release with: python scripts/cycle_guard.py release --run-id " + run_id,
    })


def cmd_release(args: argparse.Namespace) -> int:
    """Release the lock, failing closed when the ownership proof is refused.

    ``release_checked`` already restores the lock on both refusals
    (``run_id_mismatch`` / ``owner_unverifiable``) and says so in the payload,
    but this command used to emit that payload and fall through to exit 0 --
    the only refusal in this CLI that a ``$?``-checking wrapper could not see.
    ``cmd_start`` exits 1 for the same reason ("a shell that only checks $?
    must not see 0") and ``cmd_heartbeat`` exits 1 on both refusals.  A no-op
    release is not cosmetic: the lock stays held for the full TTL, every
    subsequent ``start`` answers ``lock_busy``, and the runbook's "lock busy ->
    exit immediately, do not queue" rule turns one silent success into three
    dead cycles.

    Deliberately returns the code instead of raising ``SystemExit`` here: the
    release tests call ``cmd_release`` directly and inspect the payload.
    """
    # No --run-id keeps the documented break-glass behaviour (unconditional
    # release); with --run-id the check happens after the atomic detach.
    res = release_checked(args.run_id, force=args.run_id is None)
    if not res.get("released"):
        emit(res)
        return 1
    if res.get("run_id") is None:
        emit({"released": True, "note": "no owner.json; removed lock dir"})
        return 0
    emit({"released": True, "run_id": res.get("run_id")})
    return 0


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
        # ``release`` returns its refusal code rather than exiting inside the
        # handler; every other handler returns None (or raises SystemExit).
        sys.exit(args.func(args) or 0)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(exc)}))
        sys.exit(1)


if __name__ == "__main__":
    main()
