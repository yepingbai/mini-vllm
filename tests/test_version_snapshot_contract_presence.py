"""A frozen bundle must state its contract, and the freeze is the last place to say so.

``manifest["contract"]`` is the release's statement of the conditions every ratio
in the bundle was produced under.  ``_contract`` builds it -- two keys copied from
the row (``provenance.argv``'s ``--model``, ``config.threads``) and two writer
constants (``dtype``, ``device``) -- and ``build_bundle`` drops the dict straight
into the manifest literal, so nothing ever asked whether it was complete.  A
version directory is immutable, so a partial contract can only be accused
afterwards: A20 reports ``contract does not state dtype`` with the sentence "a key
absent from an immutable version can never be added", i.e. after the one moment
the archive could still have been repaired.

The refusal goes into ``_freeze_preconditions``, the single rules object both
write callers use, so it fires in ``snapshot()``'s pre-pass -- before the
``--refresh-dashboards`` loop rewrites frozen boards and before ``build_bundle``
publishes any ``vNNN``.  That is why the refresh test below edits a frozen board
and then checks the marker survived: a refusal that runs after the loop would
pass a "raises" assertion while leaving immutable evidence rewritten.

Presence only.  ``dtype``'s *value* is still the writer's constant, because the
archive records it nowhere; refusing on the value would refuse every row, which
is why the last test sweeps the real archive instead of asserting a literal --
and why that sweep is a *guard*: it passes on the unfixed code too (all 11 frozen
bundles already state four keys), and its only red is the missing constant.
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
RECORDED = "172002"
MARKER = "<!-- frozen by an older template -->\n"


def _row(run_id: str = RECORDED, created_at: str = "2026-12-12T12:00:00+0800") -> dict:
    row = json.loads((LEDGER / f"{RECORDED}.json").read_text())
    row.update({"run_id": run_id, "created_at": created_at})
    return row


def _write_ledger(tmp_path: Path, *rows: dict) -> Path:
    ledger = tmp_path / "ledger"
    ledger.mkdir(exist_ok=True)
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row, indent=1))
    return ledger


def _versions(tmp_path: Path) -> list[Path]:
    base = tmp_path / "versions"
    return sorted(base.glob("v*")) if base.exists() else []


# --------------------------------------------------------------------------- #
# the freeze refuses a contract it cannot state in full
# --------------------------------------------------------------------------- #


def test_a_contract_missing_a_key_is_refused_before_writing(tmp_path, monkeypatch):
    monkeypatch.setattr(
        snap, "_contract", lambda cycle: {"model": "Qwen3-0.6B", "device": "cpu", "threads": 8}
    )
    ledger = _write_ledger(tmp_path, _row())

    with pytest.raises(snap.BundleError) as excinfo:
        snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")

    assert "does not state dtype" in str(excinfo.value)
    assert _versions(tmp_path) == []


def test_a_contract_whose_key_is_explicitly_none_is_refused_too(tmp_path, monkeypatch):
    monkeypatch.setattr(
        snap,
        "_contract",
        lambda cycle: {"model": "Qwen3-0.6B", "dtype": None, "device": "cpu", "threads": 8},
    )
    ledger = _write_ledger(tmp_path, _row())

    with pytest.raises(snap.BundleError) as excinfo:
        snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")

    assert "does not state dtype" in str(excinfo.value)
    assert _versions(tmp_path) == []


def test_every_absent_key_is_named_in_one_message(tmp_path, monkeypatch):
    monkeypatch.setattr(snap, "_contract", lambda cycle: {"model": "Qwen3-0.6B"})
    ledger = _write_ledger(tmp_path, _row())

    with pytest.raises(snap.BundleError) as excinfo:
        snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")

    message = str(excinfo.value)
    assert "dtype, device, threads" in message


def test_a_contract_that_is_not_an_object_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(snap, "_contract", lambda cycle: None)
    ledger = _write_ledger(tmp_path, _row())

    with pytest.raises(snap.BundleError) as excinfo:
        snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")

    assert "NoneType" in str(excinfo.value)
    assert _versions(tmp_path) == []


# --------------------------------------------------------------------------- #
# the refusal is write-free, and does not jump the queue of earlier refusals
# --------------------------------------------------------------------------- #


def test_the_refusal_does_not_refresh_frozen_boards_first(tmp_path, monkeypatch):
    ledger = _write_ledger(tmp_path, _row())
    first = snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")
    version = first["created"][0]["version"]
    board = tmp_path / "versions" / version / "dashboard.html"
    board.write_text(MARKER)

    row = _row(run_id="999001", created_at="2026-12-12T13:00:00+0800")
    ledger = _write_ledger(tmp_path, row)
    monkeypatch.setattr(
        snap, "_contract", lambda cycle: {"model": "Qwen3-0.6B", "device": "cpu", "threads": 8}
    )

    with pytest.raises(snap.BundleError):
        snap.snapshot(
            ledger_dir=ledger, versions_dir=tmp_path / "versions", refresh_dashboards=True
        )

    assert board.read_text() == MARKER
    assert [path.name for path in _versions(tmp_path)] == [version]


def test_the_proposal_id_refusal_still_comes_first(tmp_path, monkeypatch):
    row = _row()
    row.pop("proposal_id", None)
    ledger = _write_ledger(tmp_path, row)
    monkeypatch.setattr(snap, "_contract", lambda cycle: {})

    with pytest.raises(snap.BundleError) as excinfo:
        snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")

    assert "names no proposal_id" in str(excinfo.value)


# --------------------------------------------------------------------------- #
# what the clause must not refuse: everything already in the archive
# --------------------------------------------------------------------------- #


def test_every_frozen_bundle_states_all_four_keys():
    manifests = sorted(VERSIONS.glob("v*/manifest.json"))
    assert manifests, "no frozen bundles to sweep"

    for path in manifests:
        contract = json.loads(path.read_text())["contract"]
        absent = [key for key in ("model", "dtype", "device", "threads")
                  if contract.get(key) is None]
        assert not absent, f"{path} does not state {absent}"


def test_the_writer_and_the_checker_agree_on_the_four_names():
    assert snap.CONTRACT_KEYS == ce.A20_CONTRACT_KEYS
