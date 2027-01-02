"""A13 re-read the bundle's copied scalars except the CV ceiling.

``version_snapshot`` freezes nine scalars into ``manifest.json``; A13 compared
eight of them and skipped ``cv_max``.  The bundle is the only in-archive witness
of the dispersion the gate was judged on, so a rewritten ``cv_max`` -- the number
that decides whether a draw was refused -- left every verdict untouched.  It is
now re-derived from the row's own cases (``primary_tok_s_cv`` for the token-rate
cases, ``ttft_cv`` for ``prefill_512``) and compared at the writer's 2dp
resolution.

No archived bundle is affected: all 11 measured today match exactly.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402

LEDGER = ROOT / "benchmarks" / "ledger"
VERSIONS = ROOT / "benchmarks" / "results" / "versions"


def _pair(run_id: str = "172002"):
    row = json.loads((LEDGER / f"{run_id}.json").read_text())
    for version in sorted(VERSIONS.glob("v*")):
        manifest = json.loads((version / "manifest.json").read_text())
        if manifest.get("run_id") == run_id:
            return row, manifest
    raise AssertionError(f"no frozen bundle for {run_id}")


def _drift(row, manifest, run_id="172002") -> list[str]:
    return ce._a13_manifest_drift(row, manifest, run_id)


# --------------------------------------------------------------------------- #
# the rewritten ceiling is now visible
# --------------------------------------------------------------------------- #


def test_a_rewritten_cv_max_is_drift():
    row, manifest = _pair()
    manifest = dict(manifest, cv_max=1.0)

    out = _drift(row, manifest)

    assert any(item.startswith("cv_max:") for item in out), out


def test_dropping_the_ceiling_is_drift():
    row, manifest = _pair()
    manifest = dict(manifest)
    manifest.pop("cv_max")

    out = _drift(row, manifest)

    assert any(item.startswith("cv_max:") for item in out), out


def test_a_ceiling_the_row_never_had_must_stay_absent():
    row, manifest = _pair()
    row = json.loads(json.dumps(row))
    for block in row["metrics"].values():
        for side in ("baseline", "candidate"):
            block[side].pop("primary_tok_s_cv", None)
            block[side].pop("ttft_cv", None)
    manifest = dict(manifest, cv_max=None)

    assert _drift(row, manifest) == []

    invent = dict(manifest, cv_max=3.27)
    assert any(item.startswith("cv_max:") for item in _drift(row, invent))


def test_the_writers_rounding_is_not_drift():
    row, manifest = _pair()
    frozen = manifest["cv_max"]

    assert _drift(row, dict(manifest, cv_max=frozen + 0.004)) == []
    assert any(item.startswith("cv_max:") for item in _drift(row, dict(manifest, cv_max=frozen + 0.02)))


# --------------------------------------------------------------------------- #
# the archive contract
# --------------------------------------------------------------------------- #


def test_every_frozen_bundle_still_matches_its_row():
    checked, bad = [], []
    for version in sorted(VERSIONS.glob("v*")):
        manifest = json.loads((version / "manifest.json").read_text())
        run_id = manifest.get("run_id")
        path = LEDGER / f"{run_id}.json"
        if not path.is_file():
            continue
        checked.append(version.name)
        out = _drift(json.loads(path.read_text()), manifest, run_id)
        if out:
            bad.append((version.name, out))
    assert checked, "no frozen bundle was checked"
    assert bad == [], bad
