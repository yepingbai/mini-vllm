"""The frozen bundle must name the conditions it measured, not this writer's box.

``manifest.json`` carried ``contract`` as a literal: model ``Qwen3-0.6B``, fp32,
cpu, 8 threads.  It is the release's statement of what every ratio inside the
bundle was produced under, and nothing disputed it -- not the row it was copied
beside, not a checker.  A gate pointed at another checkpoint, or run with another
thread count, would have frozen a bundle naming conditions it never used, in a
directory that is never rewritten.

The row already records two of the four: ``provenance.argv`` names the ``--model``
the gate was given and ``config.threads`` the thread count.  Both are copied now,
and A13 re-reads both from the row, skipping rows that record neither (the seven
v001-v007 bundles predate ``provenance``/``config``; the literal was the writer's
only input there).  ``dtype`` and ``device`` are recorded nowhere in the archive
and remain writer constants.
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
MODEL = "/data/home/lucasbai/models/Qwen3-0.6B"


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
# the writer copies what the row recorded
# --------------------------------------------------------------------------- #


def test_the_contract_names_the_model_the_gate_was_pointed_at(tmp_path):
    manifest = _freeze(tmp_path, _row())

    assert manifest["contract"]["model"] == "Qwen3-0.6B"
    assert manifest["contract"]["threads"] == 8


def test_another_checkpoint_is_frozen_as_the_one_that_ran(tmp_path):
    row = _row()
    argv = list(row["provenance"]["argv"])
    argv[argv.index("--model") + 1] = "/data/home/lucasbai/models/Qwen3-1.7B"
    manifest = _freeze(tmp_path, _row(provenance=dict(row["provenance"], argv=argv)))

    assert manifest["contract"]["model"] == "Qwen3-1.7B"


def test_the_equals_form_of_the_model_flag_is_read_too(tmp_path):
    row = _row()
    argv = [item for i, item in enumerate(row["provenance"]["argv"])
            if item != "--model" and (i == 0 or row["provenance"]["argv"][i - 1] != "--model")]
    argv.append(f"--model={MODEL}")
    manifest = _freeze(tmp_path, _row(provenance=dict(row["provenance"], argv=argv)))

    assert manifest["contract"]["model"] == "Qwen3-0.6B"


def test_another_thread_count_is_frozen_as_the_one_that_ran(tmp_path):
    row = _row()
    manifest = _freeze(tmp_path, _row(config=dict(row["config"], threads=4)))

    assert manifest["contract"]["threads"] == 4


def test_a_row_that_records_neither_keeps_the_literal(tmp_path):
    row = _row()
    row.pop("provenance", None)
    row.pop("config", None)
    manifest = _freeze(tmp_path, row)

    assert manifest["contract"] == {
        "model": "Qwen3-0.6B", "dtype": "float32", "device": "cpu", "threads": 8
    }


# --------------------------------------------------------------------------- #
# the checker re-reads it
# --------------------------------------------------------------------------- #


def test_a_contract_naming_another_model_is_drift():
    row = _row()
    contract = dict(_frozen_manifest()["contract"], model="Qwen3-1.7B")

    out = _drift(row, dict(_frozen_manifest(), contract=contract))

    assert any(item.startswith("contract.model:") for item in out), out


def test_a_contract_naming_another_thread_count_is_drift():
    row = _row()
    contract = dict(_frozen_manifest()["contract"], threads=4)

    out = _drift(row, dict(_frozen_manifest(), contract=contract))

    assert any(item.startswith("contract.threads:") for item in out), out


def test_the_recorded_contract_matches_the_frozen_bundle():
    row = _row()

    assert _drift(row, _frozen_manifest()) == []


def test_a_legacy_row_does_not_accuse_the_literal():
    row = _row()
    row.pop("provenance", None)
    row.pop("config", None)

    assert _drift(row, _frozen_manifest()) == []


# --------------------------------------------------------------------------- #
# the archive contract
# --------------------------------------------------------------------------- #


def test_every_frozen_bundle_agrees_with_its_own_row():
    blamed = []
    for version in sorted(VERSIONS.glob("v*")):
        manifest = json.loads((version / "manifest.json").read_text())
        row = json.loads((LEDGER / f"{manifest['run_id']}.json").read_text())
        if _drift(row, manifest):
            blamed.append(version.name)

    assert blamed == [], blamed
