"""Pin the one fail-closed rule every ledger reader now shares.

``benchmarks/ledger/*.json`` is append-only, and every derived artifact
(``PERF_TREND.md``, the dashboard, the sparkline, ``gate_registry.json`` /
``GATE_REGISTRY.md``, the live boards and every ``versions/vNNN`` bundle) is
rebuilt from it.  Each reader used to ``continue`` past a row it could not
parse, so a truncated or half-written row made one cycle disappear from every
artifact with exit 0 and no message.

``scripts/ledger_integrity.py`` is the single implementation of the rule, and
these tests pin it at all four consumers plus the publish ordering: a corrupt
row aborts *before* ``version_snapshot.py`` can mint a ``vNNN`` bundle.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks import make_dashboard as dash  # noqa: E402
from benchmarks import make_trend  # noqa: E402
from scripts import gate_registry as reg  # noqa: E402
from scripts import ledger_integrity as li  # noqa: E402
from scripts import prelease_publish as pp  # noqa: E402
from scripts import version_snapshot as snap  # noqa: E402

LEDGER = ROOT / "benchmarks" / "ledger"
REAL_ROW = json.loads((LEDGER / "172002.json").read_text(encoding="utf-8"))


def _ledger(tmp_path: Path, edits: dict[str, object]) -> Path:
    """A one-row ledger directory built from the real accepted row 172002."""
    directory = tmp_path / "ledger"
    directory.mkdir()
    row = dict(REAL_ROW)
    row.update(edits)
    (directory / f"{row.get('run_id') or '172002'}.json").write_text(
        json.dumps(row, indent=2), encoding="utf-8"
    )
    return directory


def _corrupt(tmp_path: Path, body: str) -> Path:
    directory = tmp_path / "ledger"
    directory.mkdir()
    (directory / "172002.json").write_text(body, encoding="utf-8")
    return directory


# --------------------------------------------------------------------------- #
# the rule itself
# --------------------------------------------------------------------------- #


def test_intact_archive_is_accepted_whole():
    entries = li.load_entries(LEDGER)
    assert len(entries) == len(list(LEDGER.glob("*.json"))) >= 125
    assert all(isinstance(e["run_id"], str) and e["run_id"] for e in entries)


def test_truncated_row_is_refused_and_named(tmp_path):
    path = LEDGER / "172002.json"
    directory = _corrupt(tmp_path, path.read_text(encoding="utf-8")[: 3000])
    with pytest.raises(li.LedgerIntegrityError) as caught:
        li.load_entries(directory)
    assert "172002.json" in str(caught.value)
    assert "not valid JSON" in str(caught.value)


def test_a_non_utf8_row_is_refused_and_named(tmp_path):
    """The encoding is part of "can it be read at all", so it must be named.

    ``read_text(encoding="utf-8")`` raises ``UnicodeDecodeError`` -- a
    ``ValueError``, not an ``OSError`` -- so it escaped the ``except OSError``
    guard as a bare traceback with no path, instead of the one error type this
    module promises every reader.  ``record_ledger`` writes atomically, so this
    is the hand-edited row or the out-of-repo archive copy, not a torn write.
    """
    directory = tmp_path / "ledger"
    directory.mkdir()
    (directory / "172002.json").write_bytes(
        b'{"run_id": "172002", "created_at": "2026-12-09T00:15:18+0800", "note": "\xff\xfe"}'
    )

    with pytest.raises(li.LedgerIntegrityError) as caught:
        li.load_entries(directory)
    assert type(caught.value) is li.LedgerIntegrityError
    assert "172002.json" in str(caught.value)
    assert "unreadable" in str(caught.value)


def test_a_directory_named_like_a_row_is_refused_not_fatal(tmp_path):
    """The ``OSError`` half of the same line: a half-finished unpack, not a crash."""
    directory = tmp_path / "ledger"
    (directory / "172002.json").mkdir(parents=True)

    with pytest.raises(li.LedgerIntegrityError) as caught:
        li.load_entries(directory)
    assert "172002.json" in str(caught.value)


def test_non_object_row_is_refused(tmp_path):
    directory = _corrupt(tmp_path, "[]\n")
    with pytest.raises(li.LedgerIntegrityError) as caught:
        li.load_entries(directory)
    assert "not a JSON object" in str(caught.value)


@pytest.mark.parametrize("bad", [None, "", 17, ["172002"]])
def test_row_without_a_usable_run_id_is_refused(tmp_path, bad):
    directory = _ledger(tmp_path, {"run_id": bad})
    with pytest.raises(li.LedgerIntegrityError) as caught:
        li.load_entries(directory)
    assert "run_id" in str(caught.value)


# --------------------------------------------------------------------------- #
# every consumer aborts instead of dropping the cycle
# --------------------------------------------------------------------------- #


def test_all_three_artifact_readers_refuse_the_same_bad_row(tmp_path):
    directory = _corrupt(tmp_path, (LEDGER / "172002.json").read_text(encoding="utf-8")[:3000])
    for reader in (dash.load_cycles, reg.build_registry):
        with pytest.raises(li.LedgerIntegrityError):
            reader(directory)
    monkey = pytest.MonkeyPatch()
    try:
        monkey.setattr(make_trend, "LEDGER", directory)
        with pytest.raises(li.LedgerIntegrityError):
            make_trend.load()
    finally:
        monkey.undo()
    monkey = pytest.MonkeyPatch()
    try:
        monkey.setattr(pp, "LEDGER", directory)
        with pytest.raises(li.LedgerIntegrityError):
            pp.read_ledger()
    finally:
        monkey.undo()


# --------------------------------------------------------------------------- #
# the publish ordering trap: no vNNN may be minted for a corrupt ledger
# --------------------------------------------------------------------------- #


def test_prelease_aborts_before_version_snapshot_runs(tmp_path, monkeypatch):
    directory = _corrupt(tmp_path, (LEDGER / "172002.json").read_text(encoding="utf-8")[:3000])
    calls: list[list[str]] = []
    monkeypatch.setattr(pp, "LEDGER", directory)
    monkeypatch.setattr(pp, "VERSIONS", tmp_path / "versions")
    monkeypatch.setattr(pp, "git", lambda *a, **k: "")
    monkeypatch.setattr(pp, "run", lambda cmd, **k: calls.append(cmd))
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py"])

    with pytest.raises(li.LedgerIntegrityError):
        pp.main()
    assert calls == [], "version_snapshot must not start for a corrupt ledger"
    assert not (tmp_path / "versions").exists()


def test_version_snapshot_refuses_a_corrupt_ledger_and_writes_no_bundle(tmp_path):
    directory = _corrupt(tmp_path, (LEDGER / "172002.json").read_text(encoding="utf-8")[:3000])
    versions = tmp_path / "versions"
    versions.mkdir()
    with pytest.raises(li.LedgerIntegrityError):
        snap.snapshot(ledger_dir=directory, versions_dir=versions, latest_only=False)
    assert not [p for p in versions.iterdir() if p.name.startswith("v")]


# --------------------------------------------------------------------------- #
# zero retro-fail: the intact tree still renders the same bytes
# --------------------------------------------------------------------------- #


def test_registry_artifacts_are_byte_identical_on_the_intact_tree():
    payload = reg.render_artifacts(reg.build_registry())
    for name in ("gate_registry.json", "GATE_REGISTRY.md"):
        committed = ROOT / "benchmarks" / "results" / name
        assert payload[name] == committed.read_text(encoding="utf-8")
