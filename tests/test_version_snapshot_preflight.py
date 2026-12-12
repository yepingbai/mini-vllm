"""A refused freeze must be refused *before* it writes, not after.

`snapshot()` has two ways to put bytes on disk: the `--refresh-dashboards` loop
rewrites every frozen `vNNN/dashboard.html` in place (`version_snapshot.py:688-695`,
legitimately, to apply a template fix), and `build_bundle()` publishes a new
`vNNN` directory and then `update_index()` rewrites the catalogue.  The three
refusals that can still stop a freeze -- no ledger file, no sha, no proposal_id
-- all lived *inside* `build_bundle()` (`:502`, `:516`, `:530`), i.e. after both.

So a run that ended in `main()`'s
`version_snapshot: refusing to write; nothing was changed` (exit 1, `:753`) had
already mutated immutable evidence.  Measured on a copy of the real archive:
appending one accepted row with no `proposal_id` and running
`snapshot(refresh_dashboards=True)` changed 8 of the 11 frozen boards
(v001-v008, the ones whose renderer differs from today's template) and then
raised; and `--backfill` over one freezable plus one unfreezable pending row
published `v012` while `index.json` stayed at `count=11 / latest=v011` and never
listed it -- a bundle on disk that the catalogue does not name, with the same
"nothing was changed" line on stderr.  `check_evidence` A87 reports that drift
as a WARN, so the tree still passes and nothing in-run repairs it.

The fix evaluates every pending cycle's preconditions in a pre-pass, before the
refresh loop and before the first `build_bundle()`, and lets that one helper
stay the only copy of the rules (both callers go through it).  Fail-closed for
the whole run is the same doctrine `prelease_publish.py` already applies by
preflighting steps 0c-0f before step 1.  The success path is unchanged: same
refresh order, same bundle contents, same catalogue payload.

These tests force a *template* difference instead of hoping for one: the frozen
board is edited to carry a marker line, which is exactly what a stale template
looks like to the refresh loop.  A same-run build+refresh is byte-identical by
construction, so without the marker the unfixed code would pass by luck.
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

ACCEPTED_ROW = ROOT / "benchmarks" / "ledger" / "172002.json"
MARKER = "<!-- frozen by an older template -->\n"


def _row(run_id: str, created_at: str, *, drop: str | None = None) -> dict:
    row = json.loads(ACCEPTED_ROW.read_text())
    row.update({"run_id": run_id, "created_at": created_at})
    if drop is not None:
        row.pop(drop, None)
    return row


def _ledger(tmp_path: Path, rows: list[dict]) -> Path:
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(
            json.dumps(row, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return ledger


def _freeze_one(tmp_path: Path, run_id: str = "900001") -> tuple[Path, Path, Path]:
    """Freeze a single bundle and return (ledger, versions, board)."""
    ledger = _ledger(tmp_path, [_row(run_id, "2026-12-01T00:00:00+0800")])
    versions = tmp_path / "versions"
    versions.mkdir()
    created = snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=True)["created"]
    assert len(created) == 1, created
    return ledger, versions, versions / created[0]["version"] / "dashboard.html"


def test_refusal_does_not_rewrite_frozen_boards(tmp_path):
    """`--refresh-dashboards` must not touch a board on a run that then refuses."""
    ledger, versions, board = _freeze_one(tmp_path)
    board.write_text(board.read_text(encoding="utf-8") + MARKER, encoding="utf-8")
    frozen = board.read_bytes()
    (ledger / "900002.json").write_text(
        json.dumps(_row("900002", "2026-12-02T00:00:00+0800", drop="proposal_id")),
        encoding="utf-8")

    with pytest.raises(snap.BundleError) as excinfo:
        snap.snapshot(ledger_dir=ledger, versions_dir=versions,
                      latest_only=False, refresh_dashboards=True)
    assert "proposal_id" in str(excinfo.value), excinfo.value

    assert board.read_bytes() == frozen, (
        "the run refused the freeze and said 'nothing was changed', but the refresh "
        "loop had already rewritten an immutable vNNN board")
    assert not (versions / "v002").exists(), "a refused run must not publish a bundle"
    index = json.loads((versions / "index.json").read_text())
    assert (index["count"], index["latest"]) == (1, "v001"), index


def test_backfill_refusal_publishes_nothing(tmp_path):
    """One unfreezable pending row must not leave an earlier vNNN outside the index."""
    # The freezable row sorts first, so a run that refuses only at the second
    # bundle has already published the first one under the unfixed ordering.
    ledger = _ledger(tmp_path, [
        _row("900012", "2026-12-01T00:00:00+0800"),
        _row("900011", "2026-12-02T00:00:00+0800", drop="proposal_id"),
    ])
    versions = tmp_path / "versions"
    versions.mkdir()

    with pytest.raises(snap.BundleError) as excinfo:
        snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=False)
    assert "900011" in str(excinfo.value), excinfo.value

    published = sorted(p.name for p in versions.glob("v[0-9]*"))
    assert published == [], (
        f"a refused --backfill published {published} while the catalogue names none of them")
    catalogue = versions / "index.json"
    if catalogue.exists():
        index = json.loads(catalogue.read_text())
        assert index["versions"] == [], index


def test_covering_run_still_freezes_and_refreshes(tmp_path):
    """The pre-pass must not change the success path: freeze and refresh still work."""
    ledger, versions, board = _freeze_one(tmp_path, "900021")
    frozen = board.read_bytes()
    (ledger / "900022.json").write_text(
        json.dumps(_row("900022", "2026-12-02T00:00:00+0800")), encoding="utf-8")

    result = snap.snapshot(ledger_dir=ledger, versions_dir=versions,
                           latest_only=False, refresh_dashboards=True)
    assert [c["version"] for c in result["created"]] == ["v002"], result["created"]
    assert result["refreshed"] == 1, result
    assert board.read_bytes() == frozen, "refreshing a template-current bundle is a no-op"
    index = json.loads((versions / "index.json").read_text())
    assert (index["count"], index["latest"]) == (2, "v002"), index
    assert [v["run_id"] for v in index["versions"]] == ["900021", "900022"], index


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
