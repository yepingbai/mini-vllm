"""A13 must compare a bundle's rendered board with the manifest beside it.

``dashboard.html`` is the bundle's snapshot of the whole board frozen at its own
release -- the last artifact 184006 proved present but never read.  Its header
badge and its version card are where the page states this version's identity:
``run · ×perf_index · 截至第 N 轮``, then ``vNNN / <sha> / run · ×perf_index /
累计 X×``.  Both are rendered from values the manifest froze, so a board rendered
for another release, or a card whose multiplier was written by hand, shipped with
no reader.

Numbers are compared at the precision the page prints (four decimals in the
badge, three in the card) and the short sha as a prefix of the frozen candidate
commit.  All eleven archived bundles agree, so the arm is additive.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402

VERSIONS = ROOT / "benchmarks" / "results" / "versions"

BANNER = (
    '<span class="badge">033005 · ×1.0995 · 截至第 316 轮</span>\n'
    '<article class="vcard"><header><span class="vtag">v011</span>'
    '<span class="vsha">324e09d6</span></header><h3>033005 · ×1.100</h3>'
    '<p class="vsub">2026-12-03 03:37 · 累计 2.837×</p></article>\n'
)

MANIFEST = {
    "version": "v011",
    "run_id": "033005",
    "cycle": 316,
    "candidate_sha": "324e09d6",
    "perf_index": 1.0995477010754384,
    "cumulative": 2.8371683108159402,
}


def _drift(text: str, manifest=None) -> list[str]:
    return ce._a13_dashboard_drift(dict(manifest or MANIFEST), text)


def test_an_agreeing_board_has_no_problems():
    assert _drift(BANNER) == []


def test_a_badge_naming_another_run_is_named():
    problems = _drift(BANNER.replace(">033005 · ×1.0995", ">033006 · ×1.0995"))

    assert any("badge run" in p for p in problems), problems


def test_a_badge_naming_another_cycle_is_named():
    problems = _drift(BANNER.replace("截至第 316 轮", "截至第 315 轮"))

    assert any("badge cycle" in p for p in problems), problems


def test_a_card_showing_another_commit_is_named():
    problems = _drift(BANNER.replace("324e09d6", "deadbeef"))

    assert any("sha" in p for p in problems), problems


def test_a_card_showing_another_cumulative_is_named():
    problems = _drift(BANNER.replace("累计 2.837×", "累计 2.580×"))

    assert any("cumulative" in p for p in problems), problems


def test_a_board_without_the_versions_card_is_named():
    text = BANNER.split("<article")[0]

    problems = _drift(text)

    assert any("vcard" in p for p in problems), problems


def test_a_board_without_its_badge_is_named():
    text = "<article" + BANNER.split("<article", 1)[1]

    problems = _drift(text)

    assert any("badge" in p for p in problems), problems


def test_an_empty_board_renders_nothing():
    assert _drift("") != []


def _tree(tmp_path: Path) -> Path:
    """A minimal archive holding one real frozen bundle and its accepted row."""
    bundle = tmp_path / "benchmarks" / "results" / "versions" / "v011"
    bundle.parent.mkdir(parents=True)
    shutil.copytree(VERSIONS / "v011", bundle)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "033005.json").write_bytes((bundle / "ledger.jsonl").read_bytes())
    return tmp_path / "benchmarks"


def _scan(tree: Path):
    rep = []
    ce.check_ledger_bundles(rep, [str(tree)], [])
    return rep


def test_a_faithful_bundle_survives_the_render_arm(tmp_path):
    assert _scan(_tree(tmp_path)) == []


def test_a_bundle_whose_board_shows_another_multiplier_is_refused(tmp_path):
    tree = _tree(tmp_path)
    hpath = tree / "results" / "versions" / "v011" / "dashboard.html"
    hpath.write_text(hpath.read_text(encoding="utf-8").replace(
        "累计 2.837×", "累计 2.580×"), encoding="utf-8")

    rep = _scan(tree)

    assert [f["check"] for f in rep] == ["A13-dashboard-drift"], rep
    assert "cumulative" in rep[0]["msg"], rep[0]["msg"]


def test_every_frozen_bundle_agrees_with_its_own_board():
    blamed = []
    for manifest_path in sorted(VERSIONS.glob("v*/manifest.json")):
        manifest = json.loads(manifest_path.read_text())
        text = (manifest_path.parent / "dashboard.html").read_text(
            encoding="utf-8", errors="replace")
        if _drift(text, manifest):
            blamed.append(manifest_path.parent.name)

    assert blamed == [], blamed
