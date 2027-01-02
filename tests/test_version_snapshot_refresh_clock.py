"""`--refresh-dashboards` must not re-date a frozen vNNN, because a vNNN is immutable.

`_version_dashboard()` renders a version board through `build_model()`, and
`build_model()` stamps `generated_at` from the wall clock
(`benchmarks/make_dashboard.py:874`).  That is right for today's board and wrong
for a frozen one: the refresh path (`version_snapshot.py:687-695`) rewrites
`versions/vNNN/dashboard.html` in place to apply a template fix, so every frozen
board it touches comes back carrying today's date.

Measured before the fix, on a copy of the real archive: `snapshot(
refresh_dashboards=True)` reported `refreshed=11` and moved every badge, e.g.
`v011` `2026-12-03T03:37:08+0800` -> the day of the run, while the sibling
`README.md` in the same bundle kept stamping `manifest['snapshot_at']` and says
`内容不可回改`.  Two files in one immutable bundle then disagree about when it
was frozen, and the CLI help scopes the flag to "template fixes only".

The fix pins `generated_at` to the bundle's own clock (`manifest['snapshot_at']`,
already set before the render at `build_bundle`), which makes the refresh
byte-idempotent for any bundle whose renderer is already current.

These tests force a clock difference with a sentinel instead of hoping two
renders straddle a second boundary: a same-second build+refresh would pass
against the unfixed code by luck, and that is exactly the false green this file
exists to prevent.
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
from scripts import version_snapshot as snap  # noqa: E402

ACCEPTED_ROW = ROOT / "benchmarks" / "ledger" / "172002.json"
SENTINEL = "2099-01-02T03:04:05+0000"


class _FrozenClock:
    """Stands in for `make_dashboard.time`: only `strftime` is ever used."""

    def __init__(self, stamp: str) -> None:
        self.stamp = stamp

    def strftime(self, *_args, **_kwargs) -> str:
        return self.stamp


def _row(run_id: str = "900001", created_at: str = "2026-12-01T00:00:00+0800") -> dict:
    row = json.loads(ACCEPTED_ROW.read_text())
    row.update({"run_id": run_id, "created_at": created_at})
    return row


def _ledger_dir(tmp_path: Path, *run_ids: str) -> Path:
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    for offset, run_id in enumerate(run_ids):
        (ledger / f"{run_id}.json").write_text(
            json.dumps(_row(run_id, f"2026-12-01T0{offset}:00:00+0800")), encoding="utf-8")
    return ledger


def _built(tmp_path: Path, run_id: str = "900001") -> tuple[Path, Path, str]:
    ledger = _ledger_dir(tmp_path, run_id)
    versions = tmp_path / "versions"
    versions.mkdir()
    result = snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=True)
    return ledger, versions, result["created"][0]["version"]


def test_refresh_does_not_restamp_a_frozen_board(tmp_path, monkeypatch):
    """The badge must keep the bundle's own clock, not the day of the refresh."""
    ledger, versions, version = _built(tmp_path)
    board = versions / version / "dashboard.html"
    frozen = board.read_text(encoding="utf-8")
    snapshot_at = json.loads((versions / version / "manifest.json").read_text())["snapshot_at"]
    assert snapshot_at in frozen, "the build itself must already stamp the bundle clock"

    # The refresh runs on a different day: without the pin, build_model's clock
    # walks the badge forward and this assertion is what catches it.
    monkeypatch.setattr(dash, "time", _FrozenClock(SENTINEL))
    refreshed = snap.snapshot(
        ledger_dir=ledger, versions_dir=versions, latest_only=False, refresh_dashboards=True)
    assert refreshed["refreshed"] == 1, refreshed

    after = board.read_text(encoding="utf-8")
    assert SENTINEL not in after, (
        "refresh re-dated an immutable board to the day it ran; the badge must be "
        "pinned to manifest['snapshot_at']")
    assert after == frozen, "a template-current bundle must refresh to identical bytes"
    assert snapshot_at in after


def test_refresh_is_byte_idempotent_across_days(tmp_path, monkeypatch):
    """Two refreshes on two different days must both be no-ops on disk."""
    ledger, versions, version = _built(tmp_path, "900002")
    board = versions / version / "dashboard.html"
    frozen = board.read_bytes()

    for stamp in (SENTINEL, "2099-06-07T08:09:10+0000"):
        monkeypatch.setattr(dash, "time", _FrozenClock(stamp))
        result = snap.snapshot(
            ledger_dir=ledger, versions_dir=versions, latest_only=False, refresh_dashboards=True)
        assert result["refreshed"] == 1, result
        assert board.read_bytes() == frozen, f"refresh on {stamp} changed a frozen board"

    # And the sibling README keeps the same clock the board now shows: the two
    # files of one immutable bundle must not disagree about when it was frozen.
    manifest = json.loads((versions / version / "manifest.json").read_text())
    assert manifest["snapshot_at"] in board.read_text(encoding="utf-8")
    assert manifest["snapshot_at"] in (versions / version / "README.md").read_text(encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
