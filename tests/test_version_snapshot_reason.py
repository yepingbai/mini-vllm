"""The frozen bundle must say when it cut the reason it states.

``manifest["reason"]`` is the release's own account of why it was cut.  The
writer froze ``row["reason"][:600]`` with no marker, so a reason longer than the
cap became a partial sentence indistinguishable from a complete one -- and the
bundle is never rewritten.  Nine of the eleven archived reasons fit under the
cap; v010's does not (600 of 634 characters, frozen that way, with nothing in the
archive saying so).  The ledger keeps the whole string.

The cap stays: the text is for display and the archived bundles are immutable.
What changes is that the writer now records how long the reason really was and
whether it cut, and A13 re-reads both.  A frozen reason that is not a prefix of
the row's is drift in every era; the length and the flag are checked only where
the keys exist, so v001-v011 are skipped rather than accused of a silence the
writer produced.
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
# the writer records the cut
# --------------------------------------------------------------------------- #


def test_a_short_reason_is_frozen_whole_and_marked_uncut(tmp_path):
    manifest = _freeze(tmp_path, _row(reason="short and complete"))

    assert manifest["reason"] == "short and complete"
    assert manifest["reason_chars"] == len("short and complete")
    assert manifest["reason_truncated"] is False


def test_a_long_reason_is_capped_and_counts_as_cut(tmp_path):
    reason = "x" * (snap.REASON_LIMIT + 34)
    manifest = _freeze(tmp_path, _row(reason=reason))

    assert len(manifest["reason"]) == snap.REASON_LIMIT
    assert manifest["reason"] == reason[: snap.REASON_LIMIT]
    assert manifest["reason_chars"] == len(reason)
    assert manifest["reason_truncated"] is True


def test_the_cap_boundary_is_not_truncation(tmp_path):
    reason = "y" * snap.REASON_LIMIT
    manifest = _freeze(tmp_path, _row(reason=reason))

    assert manifest["reason"] == reason
    assert manifest["reason_chars"] == snap.REASON_LIMIT
    assert manifest["reason_truncated"] is False


def test_an_empty_reason_stays_empty_and_counts_zero(tmp_path):
    manifest = _freeze(tmp_path, _row(reason=""))

    assert manifest["reason"] == ""
    assert manifest["reason_chars"] == 0
    assert manifest["reason_truncated"] is False


# --------------------------------------------------------------------------- #
# the checker re-reads it
# --------------------------------------------------------------------------- #


def test_a_reason_that_is_not_the_rows_prefix_is_drift():
    row = _row()
    manifest = dict(_frozen_manifest(), reason="a fabricated justification")

    out = _drift(row, manifest)

    assert any(item.startswith("reason:") for item in out), out


def test_a_recorded_length_that_disagrees_is_drift():
    row = _row()
    manifest = dict(_frozen_manifest(), reason_chars=len(row["reason"]) + 5)

    out = _drift(row, manifest)

    assert any(item.startswith("reason_chars:") for item in out), out


def test_a_truncation_flag_that_hides_the_cut_is_drift():
    row = dict(_row(), reason="z" * (snap.REASON_LIMIT + 10))
    manifest = dict(_frozen_manifest(), reason=row["reason"][: snap.REASON_LIMIT],
                    reason_chars=len(row["reason"]), reason_truncated=False)

    out = _drift(row, manifest)

    assert any(item.startswith("reason_truncated:") for item in out), out


def test_the_matching_reason_is_not_drift():
    row = _row()

    assert _drift(row, _frozen_manifest()) == []


def test_a_bundle_without_the_keys_is_skipped():
    row = _row()
    manifest = dict(_frozen_manifest())
    manifest.pop("reason_chars", None)
    manifest.pop("reason_truncated", None)

    assert _drift(row, manifest) == []


# --------------------------------------------------------------------------- #
# the archive contract
# --------------------------------------------------------------------------- #


def test_every_frozen_reason_is_a_prefix_of_its_row():
    """Era-independent: the frozen text is the row's text, or the head of it."""
    invented, cut = [], []
    for version in sorted(VERSIONS.glob("v*")):
        manifest = json.loads((version / "manifest.json").read_text())
        row = json.loads((LEDGER / f"{manifest['run_id']}.json").read_text())
        frozen = manifest.get("reason") or ""
        if not str(row.get("reason") or "").startswith(frozen):
            invented.append(version.name)
        elif frozen != (row.get("reason") or ""):
            cut.append(version.name)

    assert invented == [], invented
    assert cut == ["v010"], cut


def test_the_modern_bundles_record_the_cut_and_pass_their_row():
    missing = []
    for version in sorted(VERSIONS.glob("v*")):
        manifest = json.loads((version / "manifest.json").read_text())
        if "reason_chars" in manifest:
            row = json.loads((LEDGER / f"{manifest['run_id']}.json").read_text())
            assert _drift(row, manifest) == [], version.name
        else:
            missing.append(version.name)

    assert missing == [f"v{i:03d}" for i in range(1, 12)], missing
