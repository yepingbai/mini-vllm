"""A frozen version bundle must name the code it measured.

``load_cycles`` derives ``sha``/``base_sha`` with ``_short_sha``, which turns an
empty or missing sha into the em-dash sentinel, and ``build_bundle`` copied that
straight into ``manifest.json``.  The directory is immutable, and the only
checker that re-reads it (``check_evidence`` A13) re-applies the *same*
``_short_sha`` substitution to the row -- so a bundle that named no code at all
compared equal to its row forever.  The sentinel made the silence look like an
answer.

These tests pin the refusal and the happy path beside it: a real sha still
freezes, and the manifest records the full value.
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
# an empty code identity refuses the freeze
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "identity, field",
    [
        ({"candidate": {}}, "candidate_sha"),
        ({"candidate": {"sha": ""}}, "candidate_sha"),
        ({"candidate": {"sha": None}}, "candidate_sha"),
        ({"candidate": {"branch": "x"}}, "candidate_sha"),
        ({"baseline": {"sha": ""}}, "baseline_sha"),
        ({"baseline": {"sha": None}}, "baseline_sha"),
    ],
)
def test_a_bundle_without_a_code_identity_is_refused(tmp_path, identity, field):
    row = _row()
    for block, value in identity.items():
        row[block] = value
    ledger = _ledger(tmp_path, row)

    with pytest.raises(snap.BundleError) as excinfo:
        _snapshot(ledger, tmp_path)

    message = str(excinfo.value)
    assert field in message
    assert row["run_id"] in message
    assert not (tmp_path / "versions").exists() or not any((tmp_path / "versions").iterdir())


def test_the_dry_run_still_reports_the_pending_slot(tmp_path):
    """``dry_run`` never builds a bundle, so the refusal belongs to the freeze.

    Pinned on purpose: if ``snapshot(dry_run=True)`` started raising, the two
    preflights that call it (``prelease_publish.violation_before_freeze`` and
    ``unfrozen_bundles``) would lose their "would create vNNN" report and the
    real refusal would arrive with half a publish already on disk.
    """
    row = _row()
    row["candidate"] = {"sha": ""}
    ledger = _ledger(tmp_path, row)

    result = _snapshot(ledger, tmp_path, dry_run=True)
    assert [item["run_id"] for item in result["created"]] == [row["run_id"]]
    assert result["created"][0]["dry_run"] is True


# --------------------------------------------------------------------------- #
# the refusal is about emptiness, not about the field's presence
# --------------------------------------------------------------------------- #


def test_a_real_sha_still_freezes_and_is_recorded_in_full(tmp_path):
    row = _row()
    ledger = _ledger(tmp_path, row)
    result = _snapshot(ledger, tmp_path)

    assert [item["run_id"] for item in result["created"]] == [row["run_id"]]
    version = result["created"][0]["version"]
    manifest = json.loads((tmp_path / "versions" / version / "manifest.json").read_text())
    assert manifest["candidate_sha"] == snap_short(row["candidate"]["sha"])
    assert manifest["baseline_sha"] == snap_short(row["baseline"]["sha"])


def snap_short(sha: str) -> str:
    """What ``load_cycles`` hands ``build_bundle`` (``make_dashboard._short_sha``)."""
    from benchmarks.make_dashboard import _short_sha

    return _short_sha(sha)
