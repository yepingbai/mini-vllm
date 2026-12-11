"""A catalogue that is not a JSON object must be named, not traceback.

``prelease_publish.py`` step 6 reads ``versions/index.json`` to print the
``versions  : vNNN`` line of its summary::

    latest = json.loads(index.read_text()).get("latest")
    except json.JSONDecodeError

The handler covers malformed JSON but not a *well-formed* top-level value of
the wrong type, so ``[]``/``"v001"``/``null``/``3``/``true`` raise
``AttributeError: 'list' object has no attribute 'get'`` out of the summary --
and the summary is reached by every ``--check`` run, after steps 1-5 and
before ``if args.commit:``.  An unreadable file raises ``PermissionError``
from ``read_text()`` for the same reason.

The summary is the only place that decides whether the catalogue can be
summarised at all, so it must say so in one line and leave ``latest``
unknown: the snapshots under ``vNNN/`` are what the boards actually read, and
they are unaffected by a damaged index.  ``--check`` writes nothing and its
exit code stays 0 (as it is today for a healthy tree).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import prelease_publish as pp  # noqa: E402

NON_OBJECTS = [
    ([], "list"),
    ("v001", "str"),
    (None, "NoneType"),
    (3, "int"),
    (True, "bool"),
]

HEALTHY = {
    "schema_version": 1,
    "updated_at": "2026-12-12T06:23:11+0800",
    "count": 1,
    "latest": "v011",
    "versions": [{"version": "v011"}],
}


def _fake_run(cmd, *, check=True):
    return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")


def _fake_git(*args, check=True):
    """Only ``rev-parse --abbrev-ref HEAD`` matters: report a prerelease checkout."""
    if args and args[0] == "rev-parse":
        return "prerelease"
    return ""


@pytest.fixture
def publishing(tmp_path, monkeypatch):
    """Drive ``main() --check`` to the summary with everything outside it stubbed.

    Each stub is a step the summary does not depend on: the substitutes,
    the pre-resolved refusals, the derived-artifact comparison and the
    registry.  Patching them is what makes this a test of the summary line
    rather than of the whole publish.
    """
    versions = tmp_path / "versions"
    versions.mkdir()
    monkeypatch.setattr(pp, "VERSIONS", versions)
    monkeypatch.setattr(pp, "LEDGER", tmp_path / "ledger")
    monkeypatch.setattr(pp, "GATES", tmp_path / "gates")
    monkeypatch.setattr(pp, "git", _fake_git)
    monkeypatch.setattr(pp, "run", _fake_run)
    monkeypatch.setattr(pp, "py", lambda *a, **k: None)
    monkeypatch.setattr(pp, "read_ledger", lambda *a, **k: [])
    monkeypatch.setattr(pp, "unrecorded_gate_dir", lambda *a, **k: None)
    monkeypatch.setattr(pp, "unreadable_release_manifest", lambda *a, **k: None)
    monkeypatch.setattr(pp, "violation_before_freeze", lambda *a, **k: None)
    monkeypatch.setattr(pp, "archive_proposal_mismatches", lambda *a, **k: [])
    monkeypatch.setattr(pp, "unfrozen_bundles", lambda *a, **k: [])
    monkeypatch.setattr(pp, "stale_derived_paths", lambda *a, **k: [])
    monkeypatch.setattr(pp, "ledger_history_violations", lambda *a, **k: [])
    monkeypatch.setattr(
        pp.gate_registry,
        "build_registry",
        lambda *a, **k: {"summary": {"entries": 0}, "invariant": {"violations": []}},
    )
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--check"])
    return versions


@pytest.mark.parametrize("payload,typename", NON_OBJECTS)
def test_a_non_object_catalogue_is_named_in_the_summary(publishing, capsys, payload, typename):
    (publishing / "index.json").write_text(json.dumps(payload))

    assert pp.main() == 0

    out = capsys.readouterr().out
    assert f"! versions/index.json is not a JSON object (got {typename})" in out
    # The summary still prints, with the latest version left unknown rather
    # than guessed from a payload it cannot read.
    assert "versions  : —" in out
    # --check writes nothing, and it must not "repair" the catalogue here.
    assert json.loads((publishing / "index.json").read_text()) == payload


def test_an_unreadable_catalogue_is_named_in_the_summary(publishing, capsys):
    index = publishing / "index.json"
    index.write_text(json.dumps(HEALTHY))
    index.chmod(0o000)
    if os.access(index, os.R_OK):  # running as root: chmod cannot deny the read
        pytest.skip("cannot make a file unreadable as this user")

    assert pp.main() == 0

    out = capsys.readouterr().out
    assert "! versions/index.json cannot be read (PermissionError)" in out
    assert "versions  : —" in out


def test_a_healthy_catalogue_is_unchanged(publishing, capsys):
    (publishing / "index.json").write_text(json.dumps(HEALTHY))

    assert pp.main() == 0

    out = capsys.readouterr().out
    assert "versions  : v011" in out
    assert "! versions/index.json" not in out
