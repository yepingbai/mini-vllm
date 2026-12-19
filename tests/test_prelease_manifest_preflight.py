"""The release manifests must be loadable before publication writes anything.

``version_snapshot`` (step 1), ``gate_registry`` (step 2) and ``make_trend``
(step 3) all write, and the two boards that read ``versions/vNNN/manifest.json``
only run as step 4.  So a manifest that is present but unusable used to be
refused with the bundle, the registry and the trend already on disk: a refusal
that leaves half a publish behind.  The preflight is two pure reads over a
handful of small files, and it refuses ahead of the first write.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import prelease_publish as pp  # noqa: E402


def _versions(tmp_path, names=("v001", "v002")):
    root = tmp_path / "versions"
    for name in names:
        (root / name).mkdir(parents=True)
        (root / name / "manifest.json").write_text(json.dumps({"version": name}))
    return root


def test_a_readable_release_passes_silently(tmp_path, capsys):
    root = _versions(tmp_path)
    assert pp.unreadable_release_manifest(root) is None
    assert capsys.readouterr().out == "", "the preflight must print nothing on success"


def test_a_corrupt_manifest_is_named_before_anything_is_written(tmp_path, monkeypatch, capsys):
    root = _versions(tmp_path)
    (root / "v002" / "manifest.json").write_text('{"version": "v002"')

    def boom(*_a, **_k):
        raise AssertionError("a refused publish wrote something")

    monkeypatch.setattr(pp, "git", lambda *a, **k: "prerelease")
    monkeypatch.setattr(pp, "py", boom)
    monkeypatch.setattr(pp, "run", boom)
    monkeypatch.setattr(pp, "GATES", tmp_path / "gates")
    monkeypatch.setattr(pp, "LEDGER", tmp_path / "ledger")
    monkeypatch.setattr(pp, "VERSIONS", root)
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--check"])
    assert pp.main() == 1
    out = capsys.readouterr().out
    assert "v002" in out and "refusing to publish" in out


def test_both_readers_are_asked(tmp_path, monkeypatch):
    """The board and the live seed must agree; the message says which refused."""
    root = _versions(tmp_path)
    (root / "v001" / "manifest.json").write_text("[]")

    def only_seed(_dir=None):
        raise ValueError("seed refused")

    monkeypatch.setattr(pp, "load_versions", lambda _dir=None: [])
    monkeypatch.setattr(pp.make_live_dashboard, "collect_seed", only_seed)
    message = pp.unreadable_release_manifest(root)
    assert message is not None and "seed refused" in message


def test_no_dashboard_does_not_bypass_the_preflight(tmp_path, monkeypatch):
    """``--no-dashboard`` skips the boards, not the release manifests they read."""
    root = _versions(tmp_path)
    (root / "v001" / "manifest.json").write_text("{}")  # parses, carries no version

    def boom(*_a, **_k):
        raise AssertionError("a refused publish wrote something")

    monkeypatch.setattr(pp, "git", lambda *a, **k: "prerelease")
    monkeypatch.setattr(pp, "py", boom)
    monkeypatch.setattr(pp, "run", boom)
    monkeypatch.setattr(pp, "GATES", tmp_path / "gates")
    monkeypatch.setattr(pp, "LEDGER", tmp_path / "ledger")
    monkeypatch.setattr(pp, "VERSIONS", root)
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--no-dashboard"])
    assert pp.main() == 1
