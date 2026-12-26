"""The frozen bundle's ``gate`` must be the bar the row was judged against.

``version_snapshot`` used to stamp the module constant ``GATE`` into the
manifest: a claim about the checkout that froze the bundle, not about the cycle.
If the threshold ever moves, a release frozen under the stricter bar would still
record that it cleared the looser one, and no checker compared the field at all.

The writer now prefers ``config.min_perf_index`` -- the value the row itself
recorded -- and falls back to the constant only for the seven legacy accepted
rows that predate ``config``.  A13 re-reads the field for every row that
recorded a bar, so the claim and its witness finally come from the same place.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402
from scripts import version_snapshot as snap  # noqa: E402

LEDGER = ROOT / "benchmarks" / "ledger"
VERSIONS = ROOT / "benchmarks" / "results" / "versions"
RECORDED = "172002"  # an accepted row that carries config.min_perf_index


def _row(**overrides) -> dict:
    row = json.loads((LEDGER / f"{RECORDED}.json").read_text())
    row.update(overrides)
    return row


def _ledger(tmp_path: Path, row: dict) -> Path:
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    (ledger / f"{row['run_id']}.json").write_text(json.dumps(row, indent=1))
    return ledger


def _freeze(tmp_path: Path, row: dict) -> dict:
    result = snap.snapshot(ledger_dir=_ledger(tmp_path, row), versions_dir=tmp_path / "versions")
    version = result["created"][0]["version"]
    return json.loads((tmp_path / "versions" / version / "manifest.json").read_text())


# --------------------------------------------------------------------------- #
# the writer records the row's bar
# --------------------------------------------------------------------------- #


def test_the_manifest_records_the_rows_own_bar(tmp_path):
    row = _row()
    row["config"] = dict(row["config"], min_perf_index=1.06)

    assert _freeze(tmp_path, row)["gate"] == 1.06


def test_a_row_without_config_falls_back_to_the_constant(tmp_path):
    row = _row()
    row.pop("config")

    assert _freeze(tmp_path, row)["gate"] == snap.GATE


# --------------------------------------------------------------------------- #
# the checker re-reads it
# --------------------------------------------------------------------------- #


def _drift(row, manifest) -> list[str]:
    return ce._a13_manifest_drift(row, manifest, row["run_id"])


def _frozen_manifest() -> dict:
    """The real v008 manifest: the row's other scalars must not drift here."""
    for version in sorted(VERSIONS.glob("v*")):
        manifest = json.loads((version / "manifest.json").read_text())
        if manifest.get("run_id") == RECORDED:
            return manifest
    raise AssertionError(f"no frozen bundle for {RECORDED}")


def test_a_bundle_claiming_a_looser_bar_than_the_row_is_drift():
    row = _row()
    row["config"] = dict(row["config"], min_perf_index=1.06)
    manifest = dict(_frozen_manifest(), gate=1.03)

    out = _drift(row, manifest)

    assert any(item.startswith("gate:") for item in out), out


def test_a_bundle_with_the_recorded_bar_is_not_drift():
    row = _row()
    row["config"] = dict(row["config"], min_perf_index=1.06)
    manifest = dict(_frozen_manifest(), gate=1.06)

    assert _drift(row, manifest) == []


def test_a_legacy_row_without_config_is_skipped():
    row = _row()
    row.pop("config")

    assert _drift(row, dict(_frozen_manifest(), gate=1.5)) == []


# --------------------------------------------------------------------------- #
# the archive contract
# --------------------------------------------------------------------------- #


def test_every_frozen_bundle_matches_the_bar_its_row_recorded():
    checked = []
    for version in sorted(VERSIONS.glob("v*")):
        manifest = json.loads((version / "manifest.json").read_text())
        path = LEDGER / f"{manifest.get('run_id')}.json"
        if not path.is_file():
            continue
        row = json.loads(path.read_text())
        want = ce._a13_gate(row)
        if want is None:
            continue
        checked.append(version.name)
        assert manifest.get("gate") == want, (version.name, manifest.get("gate"), want)
    assert checked == ["v008", "v009", "v010", "v011"], checked
