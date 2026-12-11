"""A vNNN under its final name must be complete, because nothing can repair it.

``build_bundle`` used to ``mkdir`` the final directory and then write the six
bundle files into it, evidence first.  An interruption between those writes left
``versions/vNNN/`` holding ``ledger.jsonl`` and no ``manifest.json`` -- and that
state is a permanent wedge, not a recoverable crash:

* ``_existing()`` refuses it, so every later ``--backfill`` and every
  ``prelease_publish.py --run-id`` exits 1 (measured: exit 1,
  "no manifest.json ... refusing to reuse or overwrite an immutable version
  directory");
* ``prelease_publish.py --check`` still prints "up to date ... 6 files match a
  fresh render" and exits 0, and the unit suite is green, so no gate names it;
* ``git add -A`` stages ``versions/vNNN/ledger.jsonl`` into prerelease, so the
  wedge is pushed and survives a fresh clone;
* ``vNNN`` is immutable, so the only repair is a manual ``rm -rf`` -- of a
  directory that is now tracked in history.

The fix writes the whole bundle into a hidden staging directory and publishes it
with one rename: a slot is either absent or complete, and a crash can only leave
``.tmp-vNNN-<pid>`` for ``snapshot()`` to sweep.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import version_snapshot as snap  # noqa: E402

ACCEPTED_ROW = ROOT / "benchmarks" / "ledger" / "172002.json"


def _row(run_id: str = "900001", created_at: str = "2026-12-01T00:00:00+0800") -> dict:
    row = json.loads(ACCEPTED_ROW.read_text())
    row.update({"run_id": run_id, "created_at": created_at})
    return row


def _ledger_dir(tmp_path: Path, *run_ids: str) -> Path:
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    for offset, run_id in enumerate(run_ids):
        (ledger / f"{run_id}.json").write_text(
            json.dumps(_row(run_id, f"2026-12-01T0{offset}:00:00+0800")), encoding="utf-8")
    return ledger


def _versions_dir(tmp_path: Path) -> Path:
    versions = tmp_path / "versions"
    versions.mkdir()
    return versions


def test_a_failed_build_publishes_no_partial_slot(tmp_path, monkeypatch):
    """The crash that used to leave a manifest-less vNNN now leaves nothing."""
    versions = _versions_dir(tmp_path)
    ledger = _ledger_dir(tmp_path, "900001")

    def boom(_manifest, _chain_versions):
        raise OSError("simulated crash between bundle writes")

    monkeypatch.setattr(snap, "_readme", boom)
    with pytest.raises(OSError):
        snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=True)

    assert sorted(p.name for p in versions.iterdir()) == [], "a failed build left something behind"
    # And the archive is still usable: a later run mints the slot normally.
    monkeypatch.undo()
    result = snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=True)
    assert [c["version"] for c in result["created"]] == ["v001"]
    assert sorted(p.name for p in (versions / "v001").iterdir()) == sorted(snap.BUNDLE_FILES)


def test_a_published_slot_holds_every_declared_file(tmp_path):
    """The rename publishes exactly the six files the manifest declares."""
    versions = _versions_dir(tmp_path)
    ledger = _ledger_dir(tmp_path, "900002")
    result = snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=True)
    version = result["created"][0]["version"]
    bundle = versions / version
    manifest = json.loads((bundle / "manifest.json").read_text())
    assert manifest["files"] == list(snap.BUNDLE_FILES)
    assert sorted(p.name for p in bundle.iterdir()) == sorted(snap.BUNDLE_FILES)


def test_a_leftover_staging_dir_is_swept_not_committed(tmp_path):
    """A crashed build's `.tmp-vNNN-<pid>` must not survive into `git add -A`."""
    versions = _versions_dir(tmp_path)
    ledger = _ledger_dir(tmp_path, "900003")
    stale = versions / ".tmp-v001-4242"
    stale.mkdir()
    (stale / "ledger.jsonl").write_text("{}", encoding="utf-8")

    result = snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=True)

    assert not stale.exists(), "the stale staging directory was left for git add -A"
    assert [c["version"] for c in result["created"]] == ["v001"]
    assert sorted(p.name for p in versions.iterdir()) == ["index.json", "v001"]


def test_a_wedged_slot_is_still_refused_and_untouched(tmp_path):
    """Defence in depth kept: an existing manifest-less vNNN is never reused."""
    versions = _versions_dir(tmp_path)
    ledger = _ledger_dir(tmp_path, "900004")
    wedged = versions / "v001"
    wedged.mkdir()
    (wedged / "ledger.jsonl").write_text("{}", encoding="utf-8")

    with pytest.raises(snap.BundleError):
        snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=True)
    assert sorted(p.name for p in versions.iterdir()) == ["v001"]
    assert sorted(p.name for p in wedged.iterdir()) == ["ledger.jsonl"]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
