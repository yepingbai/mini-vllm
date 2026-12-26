"""The cycle's base sha must equal the published ``origin/prerelease`` tip.

``cmd_start`` used to check only that a ref called ``prerelease`` *existed*
(``git rev-parse --verify prerelease``) and then recorded ``git rev-parse HEAD``
as ``base_sha``.  A local ref lagging ``origin/prerelease`` therefore cut the
cycle one merge behind and published the stale sha as ``baseline_sha`` inside an
immutable version bundle — cycle 073003 started at ``c684538`` while
``origin/prerelease`` was ``b78bbc7`` (2 commits behind) and had to be repaired
by hand.

The fix compares the two refs for *equality*.  Ancestry is not enough and these
tests pin that: ``git merge-base --is-ancestor c684538 b78bbc7`` exits 0, so an
ancestry-shaped implementation reports "fine" for exactly the broken state.

Hermetic: every test builds a throwaway repository under ``tmp_path`` and points
the guard's ``ROOT``/``STATE`` at it.  No test touches the real checkout, the
real lock, or the network (the tracking ref is written with ``git update-ref``,
i.e. it simulates what a push/fetch would have left behind).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess

import pytest

from scripts import cycle_guard


def _run(repo, *args, check=True):
    """Run git in ``repo`` with a fully hermetic environment."""
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_AUTHOR_DATE": "2026-01-01T00:00:00+0000",
        "GIT_COMMITTER_DATE": "2026-01-01T00:00:00+0000",
    }
    out = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, env=env,
    )
    if check and out.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {out.stderr}")
    return out


def _commit(repo, message):
    _run(repo, "commit", "--allow-empty", "-q", "-m", message)
    return _run(repo, "rev-parse", "HEAD").stdout.strip()


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    """Throwaway git repo on branch ``prerelease`` + isolated lock state."""
    root = tmp_path / "repo"
    root.mkdir()
    _run(root, "init", "-q", "-b", "prerelease")
    _run(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("base\n")
    _run(root, "add", "README.md")
    _run(root, "commit", "-q", "-m", "c0")
    c0 = _run(root, "rev-parse", "HEAD").stdout.strip()
    # Every push advances the tracking ref; update-ref simulates that offline.
    _run(root, "update-ref", "refs/remotes/origin/prerelease", c0)

    state = tmp_path / "state"
    monkeypatch.setattr(cycle_guard, "ROOT", root)
    monkeypatch.setattr(cycle_guard, "STATE", state)
    monkeypatch.setattr(cycle_guard, "LOCK", state / "cycle.lock")
    monkeypatch.setattr(cycle_guard, "OWNER", state / "cycle.lock" / "owner.json")
    return root, state, c0


def _start_capture(monkeypatch):
    """Run cmd_start, returning (emitted payload, process exit code)."""
    captured: dict = {}
    monkeypatch.setattr(cycle_guard, "emit", lambda payload: captured.update(payload))
    code = 0
    try:
        cycle_guard.cmd_start(
            argparse.Namespace(agent="agent1", run_id="074006", ttl_min=30)
        )
    except SystemExit as exc:
        code = exc.code
    return captured, code


def _no_side_effects(repo, state):
    """A refused start must not create a branch, a lock, or an owner file."""
    branches = _run(repo, "branch", "--list", "bench-dev-improved-*").stdout.strip()
    assert branches == "", f"refused start created a branch: {branches}"
    assert not (state / "cycle.lock").exists(), "refused start left a lock behind"
    assert _run(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "prerelease"


def test_refuses_when_local_prerelease_lags_origin(repo, monkeypatch):
    """The 073003 shape: local is an ancestor of the tip, and still refused."""
    root, state, c0 = repo
    tip = _commit(root, "c1 landed on prerelease")
    _run(root, "update-ref", "refs/remotes/origin/prerelease", tip)
    _run(root, "update-ref", "refs/heads/prerelease", c0)  # local one commit behind

    out, code = _start_capture(monkeypatch)

    assert code == 1, "a stale base must exit non-zero, not just print JSON"
    assert out["acquired"] is False
    assert out["reason"] == "prerelease_stale"
    assert out["local_sha"] == c0
    assert out["origin_sha"] == tip
    assert out["behind_by"] == 1
    assert out["ahead_by"] == 0
    _no_side_effects(root, state)


def test_diverged_ref_is_refused_too(repo, monkeypatch):
    """Not only a strict lag: any inequality is fatal, ahead included."""
    root, state, c0 = repo
    other = _commit(root, "c1 on the published tip")
    _run(root, "update-ref", "refs/remotes/origin/prerelease", other)
    _run(root, "update-ref", "refs/heads/prerelease", c0)
    local = _commit(root, "c2 diverging locally")

    out, code = _start_capture(monkeypatch)

    assert code == 1, "a stale base must exit non-zero, not just print JSON"
    assert out["acquired"] is False
    assert out["reason"] == "prerelease_stale"
    assert out["behind_by"] == 1
    assert out["ahead_by"] == 1
    assert out["local_sha"] == local
    _no_side_effects(root, state)


def test_missing_origin_ref_fails_closed(repo, monkeypatch):
    """Unverifiable base refuses instead of publishing whatever HEAD is."""
    root, state, c0 = repo
    _run(root, "update-ref", "-d", "refs/remotes/origin/prerelease")

    out, code = _start_capture(monkeypatch)

    assert code == 1, "a stale base must exit non-zero, not just print JSON"
    assert out["acquired"] is False
    assert out["reason"] == "missing_origin_prerelease"
    assert out["local_sha"] == c0
    _no_side_effects(root, state)


def test_absent_local_prerelease_is_refused(repo, monkeypatch):
    """Detached HEAD with no local branch: nothing to verify, refuse."""
    root, state, c0 = repo
    _run(root, "checkout", "-q", "--detach")
    _run(root, "update-ref", "-d", "refs/heads/prerelease")

    out, code = _start_capture(monkeypatch)

    assert code == 1, "a stale base must exit non-zero, not just print JSON"
    assert out["acquired"] is False
    assert out["reason"] == "missing_prerelease_branch"
    assert not (state / "cycle.lock").exists()
    assert _run(root, "branch", "--list", "bench-dev-improved-*").stdout.strip() == ""


def test_equal_refs_start_the_cycle(repo, monkeypatch):
    """Positive control: an in-sync base must still acquire and branch."""
    root, _, c0 = repo

    out, code = _start_capture(monkeypatch)

    assert code == 0
    assert out["acquired"] is True
    assert out["base_sha"] == c0
    branch = out["branch"]
    assert branch == "bench-dev-improved-074006-agent1"
    assert _run(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == branch
    owner = json.loads((cycle_guard.OWNER).read_text())
    assert owner["base_sha"] == c0


def test_negative_control_ancestry_cannot_detect_a_behind_ref(repo):
    """Pins why equality is required: ancestry passes on the broken state.

    This is the negative control for the fix — it asserts the *rejected*
    predicate (``--is-ancestor``) really does answer "OK" here, so the refusal
    in ``test_refuses_when_local_prerelease_lags_origin`` cannot be an artifact
    of the two shas merely being unrelated, and an ancestry-based implementation
    would be caught by this suite.
    """
    root, _, c0 = repo
    tip = _commit(root, "c1 landed on prerelease")
    _run(root, "update-ref", "refs/remotes/origin/prerelease", tip)
    _run(root, "update-ref", "refs/heads/prerelease", c0)

    ancestry = _run(root, "merge-base", "--is-ancestor", c0, tip, check=False)
    assert ancestry.returncode == 0, "ancestry unexpectedly rejects a strict lag"

    local = _run(root, "rev-parse", "refs/heads/prerelease").stdout.strip()
    origin = _run(root, "rev-parse", "refs/remotes/origin/prerelease").stdout.strip()
    assert cycle_guard.base_ref_refusal() is not None
    assert local != origin
