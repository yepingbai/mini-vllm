"""The freeze judges a contract's *usability* where it can, not merely presence.

Cycle 232842 taught ``_freeze_preconditions`` to refuse a contract that omits one
of model/dtype/device/threads.  That check is presence-only, so ``""`` passes:
measured at HEAD, an injected ``{"dtype": "", ...}`` was frozen as ``v001`` with
the empty value on disk (CLI exit 0), and A20 then called the bundle *matched*
(counts ``[1, 1, 1, 0, 0]``) -- presence passes and dtype's value is deliberately
unbound.  A version directory is never rewritten, so the freeze is the only place
that can be caught.

Which keys ``_freeze_preconditions`` judges here: ``dtype`` and ``device`` only.  They
are this writer's own literals and no row records either, so a blank one can only be
a defect in the writer.  ``model`` and ``threads`` are copied from the accepted row and
fall back to those same literals for the seven legacy rows (v001-v007), and a *stated*
``threads`` is judged at the point it is copied -- ``_contract`` refuses anything that
is not a non-bool positive int instead of laundering it through ``_num()``/``int()``
(``tests/test_version_snapshot_contract_threads_stated.py``), while an absent key keeps
the literal.  The last two tests pin that side: a legacy-shaped row still freezes, and
every frozen bundle still passes.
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

LEDGER = ROOT / "benchmarks" / "ledger"
VERSIONS = ROOT / "benchmarks" / "results" / "versions"
RECORDED = "172002"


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


def _staging(tmp_path: Path) -> list[Path]:
    base = tmp_path / "versions"
    return sorted(base.glob(".tmp-*")) if base.exists() else []


# --------------------------------------------------------------------------- #
# a value that is stated but unusable is refused before anything is written
# --------------------------------------------------------------------------- #


def test_an_empty_dtype_is_refused_before_writing(tmp_path, monkeypatch):
    monkeypatch.setattr(
        snap,
        "_contract",
        lambda cycle: {"model": "Qwen3-0.6B", "dtype": "", "device": "cpu", "threads": 8},
    )
    ledger = _write_ledger(tmp_path, _row())

    with pytest.raises(snap.BundleError) as excinfo:
        snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")

    message = str(excinfo.value)
    assert "states dtype=''" in message
    assert "not a non-empty string" in message
    assert _versions(tmp_path) == []
    assert _staging(tmp_path) == []


def test_a_non_string_dtype_is_refused_too(tmp_path, monkeypatch):
    monkeypatch.setattr(
        snap,
        "_contract",
        lambda cycle: {"model": "Qwen3-0.6B", "dtype": 0, "device": "cpu", "threads": 8},
    )
    ledger = _write_ledger(tmp_path, _row())

    with pytest.raises(snap.BundleError) as excinfo:
        snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")

    assert "states dtype=0" in str(excinfo.value)
    assert _versions(tmp_path) == []


def test_a_whitespace_only_device_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(
        snap,
        "_contract",
        lambda cycle: {"model": "Qwen3-0.6B", "dtype": "float32", "device": "   ", "threads": 8},
    )
    ledger = _write_ledger(tmp_path, _row())

    with pytest.raises(snap.BundleError) as excinfo:
        snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")

    assert "states device='   '" in str(excinfo.value)
    assert _versions(tmp_path) == []


def test_the_presence_clause_still_speaks_first_for_none(tmp_path, monkeypatch):
    monkeypatch.setattr(
        snap,
        "_contract",
        lambda cycle: {"model": "Qwen3-0.6B", "dtype": "", "device": None, "threads": 8},
    )
    ledger = _write_ledger(tmp_path, _row())

    with pytest.raises(snap.BundleError) as excinfo:
        snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")

    # ``None`` is already a presence failure and is reported by that clause first;
    # the usability clause keeps the "does not state" wording for it.
    assert "does not state device" in str(excinfo.value)


def test_an_unusable_contract_leaves_earlier_bundles_untouched(tmp_path, monkeypatch):
    ledger = _write_ledger(tmp_path, _row())
    first = snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")
    version = first["created"][0]["version"]
    board = tmp_path / "versions" / version / "dashboard.html"
    marker = "<!-- frozen by an older template -->\n"
    board.write_text(marker)

    ledger = _write_ledger(
        tmp_path, _row(run_id="999001", created_at="2026-12-12T13:00:00+0800")
    )
    monkeypatch.setattr(
        snap,
        "_contract",
        lambda cycle: {"model": "Qwen3-0.6B", "dtype": "", "device": "cpu", "threads": 8},
    )

    with pytest.raises(snap.BundleError):
        snap.snapshot(
            ledger_dir=ledger, versions_dir=tmp_path / "versions", refresh_dashboards=True
        )

    assert board.read_text() == marker
    assert [path.name for path in _versions(tmp_path)] == [version]
    assert _staging(tmp_path) == []


# --------------------------------------------------------------------------- #
# what the clause must not refuse: the legacy rows and the real archive
# --------------------------------------------------------------------------- #


def test_a_legacy_row_without_config_or_provenance_still_freezes(tmp_path):
    row = _row()
    row.pop("config", None)
    row.pop("provenance", None)
    ledger = _write_ledger(tmp_path, row)

    result = snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")

    manifest = result["created"][0]
    assert manifest["contract"] == {
        "model": "Qwen3-0.6B",
        "dtype": "float32",
        "device": "cpu",
        "threads": 8,
    }
    assert (tmp_path / "versions" / manifest["version"] / "manifest.json").is_file()


def test_every_frozen_bundle_still_passes_the_usability_rule(tmp_path):
    manifests = sorted(VERSIONS.glob("v*/manifest.json"))
    assert manifests, "no frozen bundles to sweep"

    for path in manifests:
        contract = json.loads(path.read_text())["contract"]
        for key in snap.CONTRACT_LITERAL_KEYS:
            value = contract.get(key)
            assert isinstance(value, str) and value.strip(), f"{path} {key}={value!r}"


# --------------------------------------------------------------------------- #
# the residue §7.361 left open: a stated thread count that no run could have had
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("threads", [0, -1])
def test_a_non_positive_threads_count_is_refused_before_writing(tmp_path, monkeypatch, threads):
    """HEAD freezes ``threads: 0`` / ``-1``; A20 calls both *matched*.

    ``threads`` is copied from the row's ``config.threads``, so the value on disk
    is the row's own statement and A20's agreement check finds it equal -- the
    freeze is the last place that can notice the run could not have happened
    (torch refuses ``set_num_threads(0)`` and ``(-1)``; the gate arms the count at
    ``bench_gate.py:298``).  The clause asks about the value, never its
    provenance, so the seven legacy rows' literal 8 is untouched.
    """
    monkeypatch.setattr(
        snap,
        "_contract",
        lambda cycle: {
            "model": "Qwen3-0.6B",
            "dtype": "float32",
            "device": "cpu",
            "threads": threads,
        },
    )
    ledger = _write_ledger(tmp_path, _row())

    with pytest.raises(snap.BundleError) as excinfo:
        snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")

    message = str(excinfo.value)
    assert f"states threads={threads}" in message
    assert "not a positive integer" in message
    assert _versions(tmp_path) == []
    assert _staging(tmp_path) == []


def test_a_boolean_threads_count_is_refused_too(tmp_path, monkeypatch):
    # ``True`` is an ``int`` in Python and ``True == 1``, so a positivity rule that
    # does not name bools first would wave it through.  ``_contract`` now refuses a
    # stated boolean before it can emit one (see
    # ``test_version_snapshot_contract_threads_stated.py``), so this pins the
    # downstream check against a monkeypatched contract.
    monkeypatch.setattr(
        snap,
        "_contract",
        lambda cycle: {
            "model": "Qwen3-0.6B",
            "dtype": "float32",
            "device": "cpu",
            "threads": True,
        },
    )
    ledger = _write_ledger(tmp_path, _row())

    with pytest.raises(snap.BundleError) as excinfo:
        snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")

    assert "states threads=True" in str(excinfo.value)
    assert "not a positive integer" in str(excinfo.value)
    assert _versions(tmp_path) == []


@pytest.mark.parametrize("threads", [8, 4, 1])
def test_a_positive_threads_count_still_freezes(tmp_path, monkeypatch, threads):
    monkeypatch.setattr(
        snap,
        "_contract",
        lambda cycle: {
            "model": "Qwen3-0.6B",
            "dtype": "float32",
            "device": "cpu",
            "threads": threads,
        },
    )
    ledger = _write_ledger(tmp_path, _row())

    result = snap.snapshot(ledger_dir=ledger, versions_dir=tmp_path / "versions")

    manifest = result["created"][0]
    assert manifest["contract"]["threads"] == threads
    assert (tmp_path / "versions" / manifest["version"] / "manifest.json").is_file()


def test_every_frozen_bundle_states_a_positive_threads_count(tmp_path):
    manifests = sorted(VERSIONS.glob("v*/manifest.json"))
    assert manifests, "no frozen bundles to sweep"

    for path in manifests:
        contract = json.loads(path.read_text())["contract"]
        threads = contract.get("threads")
        assert isinstance(threads, int) and not isinstance(threads, bool), f"{path} {threads!r}"
        assert threads > 0, f"{path} threads={threads!r}"
