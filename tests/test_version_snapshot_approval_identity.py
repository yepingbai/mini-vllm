"""A frozen release bundle must name the approval it cites.

``build_bundle`` copies ``cycle["proposal_id"]`` into the immutable
``versions/vNNN/manifest.json``.  ``load_cycles`` turns a missing row value into
``""``, and 46 archived ledger rows carry exactly that because
``record_ledger.py --proposal-id`` defaults to the empty string.  For a rejected
cycle a blank citation is inert; for an *accepted* one it freezes a release
whose only record of what the TL approved is the empty string, next to a
``tl_approval`` the next reader would have to compare against nothing.  The
version directory can never be rewritten, so the freeze is the last place it can
be refused.

The archive measurement is part of the contract: all 11 accepted rows name a
proposal, so the refusal is a guard against a future row and not a repair.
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


def _row(**overrides) -> dict:
    row = json.loads(ACCEPTED_ROW.read_text())
    row.update(overrides)
    return row


def _ledger(tmp_path: Path, row: dict) -> Path:
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    (ledger / f"{row['run_id']}.json").write_text(json.dumps(row, indent=1))
    return ledger


def _snapshot(ledger: Path, tmp_path: Path, **kwargs) -> dict:
    return snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions", **kwargs)


# --------------------------------------------------------------------------- #
# a blank citation refuses the freeze
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("value", ["", "   ", None])
def test_a_bundle_without_a_proposal_id_is_refused(tmp_path, value):
    row = _row(proposal_id=value)
    ledger = _ledger(tmp_path, row)

    with pytest.raises(snap.BundleError) as excinfo:
        _snapshot(ledger, tmp_path)

    message = str(excinfo.value)
    assert "proposal_id" in message
    assert row["run_id"] in message
    assert "approval" in message
    versions = tmp_path / "versions"
    assert not versions.exists() or not any(versions.iterdir())


def test_a_missing_key_is_refused_too(tmp_path):
    row = _row()
    row.pop("proposal_id")
    ledger = _ledger(tmp_path, row)

    with pytest.raises(snap.BundleError):
        _snapshot(ledger, tmp_path)


# --------------------------------------------------------------------------- #
# the refusal is about emptiness, not about the field's presence
# --------------------------------------------------------------------------- #


def test_a_real_proposal_still_freezes_and_is_recorded(tmp_path):
    row = _row()
    ledger = _ledger(tmp_path, row)
    result = _snapshot(ledger, tmp_path)

    assert [item["run_id"] for item in result["created"]] == [row["run_id"]]
    version = result["created"][0]["version"]
    manifest = json.loads((tmp_path / "versions" / version / "manifest.json").read_text())
    assert manifest["proposal_id"] == row["proposal_id"]


def test_the_dry_run_still_reports_the_pending_slot(tmp_path):
    """``dry_run`` never builds a bundle; the refusal belongs to the freeze."""
    row = _row(proposal_id="")
    ledger = _ledger(tmp_path, row)

    result = _snapshot(ledger, tmp_path, dry_run=True)
    assert [item["run_id"] for item in result["created"]] == [row["run_id"]]
    assert result["created"][0]["dry_run"] is True


# --------------------------------------------------------------------------- #
# the archive contract the guard is allowed to be free
# --------------------------------------------------------------------------- #


def test_every_accepted_row_in_the_archive_names_a_proposal():
    ledger = ROOT / "benchmarks" / "ledger"
    blank = []
    for path in sorted(ledger.glob("*.json")):
        row = json.loads(path.read_text())
        if row.get("decision") != "accepted":
            continue
        if not str(row.get("proposal_id") or "").strip():
            blank.append(row.get("run_id") or path.name)
    assert blank == [], f"accepted rows with a blank proposal_id: {blank}"
