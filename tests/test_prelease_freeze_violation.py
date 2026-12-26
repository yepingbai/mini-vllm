"""A G4 violation must be found before the freeze hands out an immutable vNNN.

``registry_blocks_publish`` decides on the ledger row ``--run-id`` names, but
``version_snapshot --latest`` picks its own target -- the newest accepted cycle
with no bundle -- so a violating row could be frozen for a run the publisher
never checked, and ``--no-registry`` skipped the only check that saw it.  A
frozen bundle is immutable and its version number cannot be given back, so this
is refused ahead of step 1, like the manifest preflight ahead of it.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import prelease_publish as pp  # noqa: E402


def _violating(monkeypatch, run_id="123456"):
    monkeypatch.setattr(
        pp.gate_registry, "build_registry", lambda *_a, **_k: {"invariant": {"violations": [run_id]}}
    )
    monkeypatch.setattr(
        pp.version_snapshot,
        "snapshot",
        lambda **_k: {"created": [{"run_id": run_id, "version": "v009"}]},
    )


def _argv(monkeypatch, tmp_path, *extra):
    monkeypatch.setattr(pp, "git", lambda *a, **k: "prerelease")
    monkeypatch.setattr(pp, "GATES", tmp_path / "gates")
    monkeypatch.setattr(pp, "LEDGER", tmp_path / "ledger")
    monkeypatch.setattr(pp, "VERSIONS", tmp_path / "versions")
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--no-trend", "--no-dashboard", *extra])


def test_the_freeze_target_is_checked_even_without_a_run_id(tmp_path, monkeypatch, capsys):
    calls = []

    def boom(*a, **k):
        raise AssertionError("a refused publish wrote something")

    _argv(monkeypatch, tmp_path)
    _violating(monkeypatch)
    monkeypatch.setattr(pp, "py", boom)
    monkeypatch.setattr(pp, "run", boom)
    monkeypatch.setattr(pp, "write_registry", boom, raising=False)
    assert pp.main() == 1
    out = capsys.readouterr().out
    assert "123456" in out and "refusing to publish" in out


def test_no_registry_does_not_bypass_the_invariant(tmp_path, monkeypatch, capsys):
    """The flag skips the artifacts, not the invariant they record."""

    def boom(*a, **k):
        raise AssertionError("a refused publish wrote something")

    _argv(monkeypatch, tmp_path, "--no-registry")
    _violating(monkeypatch)
    monkeypatch.setattr(pp, "py", boom)
    monkeypatch.setattr(pp, "run", boom)
    assert pp.main() == 1
    assert "vNNN" in capsys.readouterr().out


def test_a_clean_registry_still_freezes(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(pp.gate_registry, "build_registry", lambda *_a, **_k: {"invariant": {"violations": []}})
    monkeypatch.setattr(pp.version_snapshot, "snapshot", lambda **_k: {"created": []})
    _argv(monkeypatch, tmp_path, "--no-registry")
    monkeypatch.setattr(pp, "py", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(pp, "run", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(pp, "unfrozen_bundles", lambda: [])
    monkeypatch.setattr(pp, "ledger_history_violations", lambda: [])
    assert pp.main() == 0
    assert ("scripts/version_snapshot.py", "--latest") in calls
