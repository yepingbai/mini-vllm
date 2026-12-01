"""``--latest`` must not hand an unbundled accepted cycle's number to a newer one.

``versions/vNNN`` is immutable and numbered by the *allocator*, so the order in
which cycles are minted decides who owns which number.  ``--latest`` (the only
mode ``prelease_publish.py`` ever calls for real writes) snapshotted
``pending[-1]`` -- the newest accepted cycle with no bundle -- without looking at
the older ones.  A publish that dies before the mint leaves its ledger row
committed (the cycle's own ``git add -A`` stages it), so one skipped publish plus
the next cycle's ordinary publish is enough to make the allocator hand the
skipped cycle's number to the newer one:

* the newer cycle is minted into the freed slot and ``index.json`` is rebuilt
  with one entry per accepted cycle, so ``prelease_publish`` prints
  "vNNN (8 个快照)" and exits 0 -- the archive now *looks* complete;
* the skipped accepted cycle has no bundle at all;
* the mis-numbered bundle is committed and pushed before
  ``check_release_state`` reports it, and a ``vNNN`` cannot be renumbered.

``--backfill`` is the mode that fills a gap in order, so ``--latest`` refuses --
before any write -- while more than one accepted cycle is unbundled.  These
tests pin the refusal, the untouched archive it leaves behind, and the two
normal paths that must not change: a single pending cycle still mints the next
number, and a fully bundled archive stays a no-op.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import version_snapshot as snap  # noqa: E402

ACCEPTED_ROW = ROOT / "benchmarks" / "ledger" / "172002.json"


def _row(run_id: str, created_at: str) -> dict:
    row = json.loads(ACCEPTED_ROW.read_text())
    row.update({"run_id": run_id, "created_at": created_at})
    return row


def _ledger_dir(tmp_path: Path, *run_ids: str) -> Path:
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    for offset, run_id in enumerate(run_ids):
        (ledger / f"{run_id}.json").write_text(
            json.dumps(_row(run_id, f"2026-12-01T0{offset}:00:00+0800"))
        )
    return ledger


def _bundle(versions: Path, version: str, run_id: str) -> Path:
    """A complete bundle, as ``build_bundle`` publishes it."""
    directory = versions / version
    directory.mkdir(parents=True)
    (directory / "ledger.jsonl").write_text(json.dumps(_row(run_id, "2026-12-01T00:00:00+0800")))
    for name in ("metrics.csv", "trend.json", "dashboard.html", "README.md"):
        (directory / name).write_text("")
    (directory / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "version": version,
                "run_id": run_id,
                "created_at": "2026-12-01T00:00:00+0800",
            }
        )
    )
    return directory


def _fingerprint(directory: Path) -> dict[str, str]:
    if not directory.exists():
        return {}
    return {
        str(path.relative_to(directory)): path.read_bytes().hex()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


# --------------------------------------------------------------------------- #
# the gap is a refusal, and it writes nothing
# --------------------------------------------------------------------------- #


def test_latest_refuses_while_an_older_accepted_cycle_has_no_bundle(tmp_path):
    """Two unbundled accepted cycles: the newest must not take the older's slot."""
    ledger = _ledger_dir(tmp_path, "900001", "900002")
    versions = tmp_path / "versions"
    before = _fingerprint(versions)

    with pytest.raises(snap.BundleError) as excinfo:
        snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=True)

    message = str(excinfo.value)
    assert "900001" in message and "900002" in message  # names both, oldest first
    assert "--backfill" in message  # says how to repair it
    assert _fingerprint(versions) == before  # no vNNN, no index.json, no staging dir
    assert not (versions / "v001").exists()
    assert not (versions / "index.json").exists()


def test_gap_refusal_happens_before_any_bundle_is_minted(tmp_path):
    """The refusal is a pre-flight: the healthy catalogue on disk is untouched."""
    ledger = _ledger_dir(tmp_path, "900001", "900002", "900003")
    versions = tmp_path / "versions"
    _bundle(versions, "v001", "900001")  # 900002 is the gap, 900003 is newest
    before = _fingerprint(versions)

    with pytest.raises(snap.BundleError):
        snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=True)

    assert _fingerprint(versions) == before
    assert not (versions / "v002").exists()  # the freed slot was not handed out
    assert not (versions / "v003").exists()


def test_cli_refuses_with_exit_1_and_writes_nothing(tmp_path):
    ledger = _ledger_dir(tmp_path, "900001", "900002")
    versions = tmp_path / "versions"
    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "version_snapshot.py"),
            "--ledger-dir", str(ledger),
            "--versions-dir", str(versions),
            "--latest",
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "--backfill" in proc.stderr
    assert "nothing was changed" in proc.stderr
    assert not versions.exists() or _fingerprint(versions) == {}


# --------------------------------------------------------------------------- #
# the normal paths are unchanged
# --------------------------------------------------------------------------- #


def test_latest_still_mints_the_only_pending_cycle(tmp_path):
    ledger = _ledger_dir(tmp_path, "900001")
    versions = tmp_path / "versions"

    result = snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=True)

    assert [item["version"] for item in result["created"]] == ["v001"]
    manifest = json.loads((versions / "v001" / "manifest.json").read_text())
    assert manifest["run_id"] == "900001"
    assert json.loads((versions / "index.json").read_text())["latest"] == "v001"


def test_latest_is_a_noop_when_every_accepted_cycle_is_bundled(tmp_path):
    ledger = _ledger_dir(tmp_path, "900001", "900002")
    versions = tmp_path / "versions"
    _bundle(versions, "v001", "900001")
    _bundle(versions, "v002", "900002")
    # A published archive always carries its catalogue; without it the render
    # below would legitimately write index.json and the fingerprint would move
    # for a reason that has nothing to do with this pre-flight.
    snap.update_index(versions, list(snap._existing(versions).values()))
    before = _fingerprint(versions)

    result = snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=True)

    assert result["created"] == []
    assert _fingerprint(versions) == before  # not even index.json is rewritten


def test_backfill_still_fills_a_gap_in_order(tmp_path):
    """``--backfill`` is the repair, so it must keep minting oldest-first."""
    ledger = _ledger_dir(tmp_path, "900001", "900002")
    versions = tmp_path / "versions"

    result = snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=False)

    assert [(item["version"], item["run_id"]) for item in result["created"]] == [
        ("v001", "900001"),
        ("v002", "900002"),
    ]
    assert json.loads((versions / "index.json").read_text())["count"] == 2
