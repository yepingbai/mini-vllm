"""The frozen bundle must name the baseline its ratios were measured against.

``version_snapshot`` wrote the string literal ``"prerelease"`` into
``manifest["baseline_ref"]``.  That is the right answer whenever the gate ran
against prerelease -- every archived cycle did -- but it is a constant the writer
cannot check, so a gate measured against another ref would freeze a manifest
naming a comparison it never made.

The row's ``provenance.argv`` is the record of what ``run_gate.py`` was actually
asked for.  The writer now copies that flag when present and keeps the literal as
the fallback for the rows that predate provenance (or omitted the flag, whose
default is prerelease).  A13 re-reads it for every row that recorded one.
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
RECORDED = "172002"  # an accepted row whose provenance.argv carries --baseline-ref


def _row(**overrides) -> dict:
    row = json.loads((LEDGER / f"{RECORDED}.json").read_text())
    row.update(overrides)
    return row


def _with_ref(row: dict, ref: str) -> dict:
    argv = list((row.get("provenance") or {}).get("argv") or [])
    assert "--baseline-ref" in argv
    argv[argv.index("--baseline-ref") + 1] = ref
    row["provenance"] = dict(row["provenance"], argv=argv)
    return row


def _freeze(tmp_path: Path, row: dict) -> dict:
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    (ledger / f"{row['run_id']}.json").write_text(json.dumps(row, indent=1))
    result = snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")
    version = result["created"][0]["version"]
    return json.loads((tmp_path / "versions" / version / "manifest.json").read_text())


# --------------------------------------------------------------------------- #
# the writer copies what the gate was asked for
# --------------------------------------------------------------------------- #


def test_the_manifest_records_the_rows_own_ref(tmp_path):
    row = _with_ref(_row(), "main")

    assert _freeze(tmp_path, row)["baseline_ref"] == "main"


def test_the_equals_form_of_the_flag_is_read_too(tmp_path):
    row = _row()
    argv = [a for a in row["provenance"]["argv"] if a != "--baseline-ref"]
    argv = [a for a in argv if a != "prerelease"]
    argv.append("--baseline-ref=bench-dev-improved-x")
    row["provenance"] = dict(row["provenance"], argv=argv)

    assert _freeze(tmp_path, row)["baseline_ref"] == "bench-dev-improved-x"


def test_a_row_without_provenance_keeps_the_literal(tmp_path):
    row = _row()
    row.pop("provenance")

    assert _freeze(tmp_path, row)["baseline_ref"] == "prerelease"


# --------------------------------------------------------------------------- #
# the checker re-reads it
# --------------------------------------------------------------------------- #


def _frozen_manifest() -> dict:
    for version in sorted(VERSIONS.glob("v*")):
        manifest = json.loads((version / "manifest.json").read_text())
        if manifest.get("run_id") == RECORDED:
            return manifest
    raise AssertionError(f"no frozen bundle for {RECORDED}")


def _drift(row, manifest) -> list[str]:
    return ce._a13_manifest_drift(row, manifest, row["run_id"])


def test_a_bundle_naming_a_different_ref_is_drift():
    row = _with_ref(_row(), "main")
    manifest = dict(_frozen_manifest(), baseline_ref="prerelease")

    out = _drift(row, manifest)

    assert any(item.startswith("baseline_ref:") for item in out), out


def test_a_bundle_with_the_recorded_ref_is_not_drift():
    row = _with_ref(_row(), "main")
    manifest = dict(_frozen_manifest(), baseline_ref="main")

    assert _drift(row, manifest) == []


def test_a_row_without_the_flag_is_skipped():
    row = _row()
    argv = [a for a in row["provenance"]["argv"] if a != "--baseline-ref"]
    argv = [a for a in argv if a != "prerelease"]
    row["provenance"] = dict(row["provenance"], argv=argv)

    assert _drift(row, dict(_frozen_manifest(), baseline_ref="something-else")) == []


# --------------------------------------------------------------------------- #
# the archive contract
# --------------------------------------------------------------------------- #


def test_every_frozen_bundle_matches_the_ref_its_row_recorded():
    checked = []
    for version in sorted(VERSIONS.glob("v*")):
        manifest = json.loads((version / "manifest.json").read_text())
        path = LEDGER / f"{manifest.get('run_id')}.json"
        if not path.is_file():
            continue
        row = json.loads(path.read_text())
        want = ce._a13_baseline_ref(row)
        if want is None:
            continue
        checked.append(version.name)
        assert manifest.get("baseline_ref") == want, (version.name, manifest.get("baseline_ref"), want)
    assert checked == ["v008", "v011"], checked
