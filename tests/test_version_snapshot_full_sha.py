"""The frozen bundle must record which commit it measured, not only its prefix.

``manifest.json`` froze ``candidate_sha``/``baseline_sha`` as the 8-char display
prefix out of ``load_cycles``, and A13 re-truncated the row to the same 8 chars
before comparing.  Two things followed: a bundle can name a different commit that
shares the prefix, and -- because the only witness of the code was four bytes of
hex -- nothing in the archive could establish the rest.

The bundle now also records the full commit.  A13 requires the full value to
equal the row's and to start with the truncated one beside it, and skips the
eleven v001-v011 bundles that predate the key (they are immutable; accusing them
would report a silence the writer produced, not a contradiction).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402
from scripts import version_snapshot as snap  # noqa: E402

LEDGER = ROOT / "benchmarks" / "ledger"
VERSIONS = ROOT / "benchmarks" / "results" / "versions"
RECORDED = "172002"


def _row(**overrides) -> dict:
    row = json.loads((LEDGER / f"{RECORDED}.json").read_text())
    row.update(overrides)
    return row


def _freeze(tmp_path: Path, row: dict) -> dict:
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    (ledger / f"{row['run_id']}.json").write_text(json.dumps(row, indent=1))
    result = snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")
    version = result["created"][0]["version"]
    return json.loads((tmp_path / "versions" / version / "manifest.json").read_text())


def _frozen_manifest() -> dict:
    for version in sorted(VERSIONS.glob("v*")):
        manifest = json.loads((version / "manifest.json").read_text())
        if manifest.get("run_id") == RECORDED:
            return manifest
    raise AssertionError(f"no frozen bundle for {RECORDED}")


def _drift(row, manifest) -> list[str]:
    return ce._a13_manifest_drift(row, manifest, row["run_id"])


# --------------------------------------------------------------------------- #
# the writer records it
# --------------------------------------------------------------------------- #


def test_the_manifest_records_the_full_shas(tmp_path):
    row = _row()
    manifest = _freeze(tmp_path, row)

    assert manifest["candidate_sha_full"] == row["candidate"]["sha"]
    assert manifest["baseline_sha_full"] == row["baseline"]["sha"]
    assert manifest["candidate_sha_full"].startswith(manifest["candidate_sha"])


# --------------------------------------------------------------------------- #
# the checker re-reads it
# --------------------------------------------------------------------------- #


def test_a_tail_that_disagrees_with_the_row_is_drift():
    row = _row()
    full = row["candidate"]["sha"]
    manifest = dict(_frozen_manifest(), candidate_sha=full[:8],
                    candidate_sha_full=full[:8] + "f" * (len(full) - 8))

    out = _drift(row, manifest)

    assert any(item.startswith("candidate_sha_full:") for item in out), out


def test_a_full_sha_that_disagrees_with_its_own_prefix_is_drift():
    row = _row()
    full = row["candidate"]["sha"]
    manifest = dict(_frozen_manifest(), candidate_sha="deadbeef", candidate_sha_full=full)

    out = _drift(row, manifest)

    assert any("does not start with its own candidate_sha" in item for item in out), out


def test_the_matching_full_sha_is_not_drift():
    row = _row()
    full = row["candidate"]["sha"]
    manifest = dict(_frozen_manifest(), candidate_sha=full[:8], candidate_sha_full=full)

    assert _drift(row, manifest) == []


def test_a_bundle_without_the_key_is_skipped():
    row = _row()
    manifest = dict(_frozen_manifest())
    manifest.pop("candidate_sha_full", None)
    manifest.pop("baseline_sha_full", None)

    assert _drift(row, manifest) == []


# --------------------------------------------------------------------------- #
# the archive contract
# --------------------------------------------------------------------------- #


def test_the_legacy_bundles_are_skipped_and_future_ones_must_agree():
    legacy = []
    for version in sorted(VERSIONS.glob("v*")):
        manifest = json.loads((version / "manifest.json").read_text())
        if not manifest.get("candidate_sha_full"):
            legacy.append(version.name)
        else:
            row = json.loads((LEDGER / f"{manifest['run_id']}.json").read_text())
            assert _drift(row, manifest) == [], version.name
    assert legacy == [f"v{i:03d}" for i in range(1, 12)], legacy
