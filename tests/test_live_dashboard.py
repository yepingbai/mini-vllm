"""Tests for the runtime-loading dashboard (``dashboard/live.html``).

Unlike ``index.html``, this page ships no numbers: it fetches ``versions/`` when
it opens.  So the tests check two separate contracts:

* the **seed** embedded at build time matches the committed version directory
  (otherwise ``file://`` readers see a lie);
* the **loader** is sound — no build-time placeholders left, no external assets,
  and it reads the documented paths rather than hard-coding version ids.

They run against the real committed artifacts on purpose, same as
``test_dashboard.py``.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks import make_live_dashboard as live  # noqa: E402

#: Node is only needed to *execute* the page; the source-level tests above and
#: the seed tests stay hermetic when it is absent.
NODE = shutil.which("node")
SHIM = ROOT / "tests" / "js" / "dom_shim.js"

#: The only legitimate difference between two renders: wall-clock stamps.
_TS = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:[+-]\d{2}:?\d{2}|Z)?")


def _mask(text: str) -> str:
    return _TS.sub("T", text)


# --------------------------------------------------------------------------- #
# seed
# --------------------------------------------------------------------------- #


def test_collect_seed_matches_version_directory():
    seed = live.collect_seed()
    versions = seed["index"]["versions"]
    assert versions, "no version snapshots on disk"
    assert len(seed["manifests"]) == len(versions)
    for item in versions:
        assert item["version"] in seed["manifests"]
    names = [v["version"] for v in versions]
    assert names == sorted(names), "catalogue must be ordered"
    assert names == [f"v{i:03d}" for i in range(1, len(names) + 1)], "versions must be contiguous"


def test_seed_carries_the_metrics_the_page_needs():
    seed = live.collect_seed()
    manifest = seed["manifests"][max(seed["manifests"])]
    for key in ("version", "run_id", "created_at", "cycle", "perf_index", "cumulative", "cases"):
        assert key in manifest, key
    for case in ("decode_b1", "decode_b8", "prefill_512"):
        block = manifest["cases"][case]
        assert set(block) == {"baseline", "candidate", "ratio"}
        assert block["candidate"] > 0


def test_collect_seed_survives_a_broken_index(tmp_path):
    (tmp_path / "v001").mkdir()
    (tmp_path / "v001" / "manifest.json").write_text(json.dumps({"version": "v001", "cases": {}}))
    (tmp_path / "index.json").write_text("{not json")
    seed = live.collect_seed(tmp_path)
    assert seed["manifests"] == {"v001": {"version": "v001", "cases": {}}}
    assert seed["index"] == {"versions": []}


@pytest.mark.skipif(NODE is None, reason="node is not installed; cannot execute page JS")
def test_seed_board_survives_a_broken_index(tmp_path):
    """An unreadable index.json must not blank the board.

    collect_seed() keeps every manifest and emits ``{"versions": []}`` for a
    corrupt index, but ``[]`` is truthy in JS, so a truthiness fallback in
    useSeed() resolves to an empty version list: no rows, no selection, and the
    reader sees 目录里还没有版本产物 even though the manifests are embedded.
    """
    seed = live.collect_seed()
    assert seed["manifests"], "the real seed must carry manifests"
    seed["index"] = {"versions": []}  # exactly what collect_seed emits on junk
    page = tmp_path / "live.html"
    page.write_text(live.build_html(seed))

    newest = max(seed["manifests"])
    proc = subprocess.run(
        [NODE, str(SHIM), str(page), newest], capture_output=True, text=True, timeout=60
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    report = json.loads(proc.stdout.strip().splitlines()[-1])
    assert report["rows"] == sorted(seed["manifests"], reverse=True), "embedded manifests must still fill the table"
    assert report["selB"] == newest


def test_a_junk_manifest_stops_the_seed(tmp_path):
    """The seed must not embed a board that lists one release fewer.

    155005 made ``make_dashboard.load_versions`` raise on a manifest it cannot
    read; this is the same artifact read by the second board.  Skipping kept the
    build green while ``live.html`` froze a missing release into its embedded
    seed, and ``--check`` would then report a stale board instead of the file
    that caused it.  A missing manifest is still legitimate -- the glob finds
    nothing -- so only present-but-unusable raises.
    """
    (tmp_path / "v002").mkdir()
    (tmp_path / "v002" / "manifest.json").write_text('{"version": "v002"}')
    assert list(live.collect_seed(tmp_path)["manifests"]) == ["v002"]

    (tmp_path / "v001").mkdir()
    (tmp_path / "v001" / "manifest.json").write_text("[]")  # valid JSON, wrong shape
    with pytest.raises(ValueError, match="v001/manifest.json"):
        live.collect_seed(tmp_path)

    (tmp_path / "v001" / "manifest.json").write_text('{"version": "v001"')  # truncated
    with pytest.raises(ValueError, match="present but unreadable"):
        live.collect_seed(tmp_path)

    (tmp_path / "v001" / "manifest.json").write_text("{}")  # parses, no version
    with pytest.raises(ValueError, match="carrying a version"):
        live.collect_seed(tmp_path)


def test_a_broken_index_is_still_tolerated(tmp_path):
    """The auxiliary index keeps its tolerance; only the manifest is load-bearing."""
    (tmp_path / "v001").mkdir()
    (tmp_path / "v001" / "manifest.json").write_text(json.dumps({"version": "v001"}))
    (tmp_path / "index.json").write_text("{not json")
    seed = live.collect_seed(tmp_path)
    assert list(seed["manifests"]) == ["v001"]
    assert seed["index"] == {"versions": []}


# --------------------------------------------------------------------------- #
# page
# --------------------------------------------------------------------------- #


@pytest.fixture(scope="module")
def html() -> str:
    return live.build_html(live.collect_seed())


def test_no_build_placeholders_survive(html):
    assert "@@" not in html
    assert "__REFRESH_MS__" not in html


def test_page_is_self_contained(html):
    assert not re.search(r'(?:src|href)="(?:https?:)?//', html), "no external assets"
    assert "cdn" not in html.lower()
    assert "@import" not in html


def test_seed_is_embedded_as_json(html):
    match = re.search(r'<script id="seed" type="application/json">(.*?)</script>', html, re.S)
    assert match, "seed block missing"
    seed = json.loads(match.group(1).replace("<\\/", "</"))
    assert seed["manifests"], "seed must not be empty"


def test_loader_reads_the_documented_paths(html):
    # The page must discover versions by fetching, not by hard-coding v001..v008.
    assert "'index.json'" in html
    assert "'/manifest.json'" in html
    assert "probeDirectory" in html
    assert "REFRESH_MS" in html
    for version in ("v001", "v008"):
        assert f"'{version}'" not in html


def test_loader_handles_file_protocol(html):
    assert "location.protocol === 'file:'" in html
    assert "内嵌" in html


def _page_body(html: str) -> str:
    """The page with the embedded ``#seed`` JSON stripped out.

    A string that survives only inside the seed blob is *data*, not something
    the page says to a reader, so it must not be able to witness a claim about
    the visible copy.  Mutant M4 below exists to keep this true.
    """
    return re.sub(
        r'<script id="seed" type="application/json">.*?</script>', "", html, flags=re.S
    )


def test_prefill_direction_is_documented(html):
    """The page must *say* that ratios are direction-normalised, and say it right.

    ``prefill_512`` is measured in ms (``better:'low'``) while the decode cases
    are tok/s (``better:'high'``); the loader's compare panel relies on that
    row to divide ``av / bv`` instead of ``bv / av``.  The contract is stated in
    ``benchmarks/make_live_dashboard.py`` -- "ratio 已按方向归一（>1 一律更快,
    prefill 亦然）" -- and this test pins three independent halves of it:

    1. the sentence is in the visible body (deleting or inverting it fails);
    2. the raw ``metrics.csv`` direction vocabulary never leaks into the page
       (it would tell a reader to invert the ms column);
    3. ``prefill_512`` is still classified ``better:'low'`` in the CASES table
       that feeds both the header labels and the compare delta.

    This is a source-level contract test: no JavaScript runs, so it proves the
    page carries the promise and the classification, not that a browser renders
    it -- the same limitation as the other source-level tests in this file.
    """
    body = _page_body(html)
    assert "prefill_512" in html
    assert "ratio 已按方向归一" in body, "页面正文必须说明 ratio 已按方向归一"
    assert "lower_is_better" not in html, "raw metrics.csv direction word leaked into the page"
    row = re.search(r"\{key:'prefill_512'[^}]*better:'low'", body)
    assert row is not None, "prefill_512 must stay better:'low' (ms: lower is faster)"


def _row_click_handler(html: str) -> str:
    """Source of the ``#versions tbody tr`` click handler, braces included."""
    start = html.index("tr.addEventListener('click'")
    end = html.index("\n    });", start)
    return html[start:end]


def test_row_click_routes_through_render(html):
    """A row click must repaint *every* panel, not a hand-picked subset.

    This is a source-level contract test, not behaviour: no JavaScript runs, so
    it cannot prove that a real browser repaints the panel.  It pins the shape
    of the defect that shipped -- the handler set ``S.selected``, repainted the
    table and the compare panel, and never touched ``inspectArtifacts()``, so
    产物清单 kept showing v008 after clicking v003.  Routing the handler through
    ``render()`` makes the artifact panel unconditional; the assertions below
    fail if that route is replaced by an enumeration of panels again.
    """
    handler = _row_click_handler(html)
    assert "S.selected = tr.dataset.v" in handler
    assert "render();" in handler, "row click must repaint via render()"
    for handpicked in ("renderTable();", "renderCompareOptions();", "renderCompare();"):
        assert handpicked not in handler, f"hand-picked repaint {handpicked} can forget a panel"


def test_row_click_retargets_the_compare_pair(html):
    """The note at the table promises 对比面板 follows too: B = clicked row."""
    handler = _row_click_handler(html)
    assert "$('selB').value = S.selected" in handler
    assert "$('selA').value = S.versions[idx - 1].version" in handler


def test_compare_pair_survives_a_rerender(html):
    """``renderCompareOptions`` must not snap the pair back to its defaults.

    Rebuilding the ``<option>`` list is fine; overwriting ``value`` with the
    "previous vs latest" default on every render is not, since a row click sets
    the pair and the 30 s poll re-renders on top of it.
    """
    body = html[html.index("function renderCompareOptions()"):]
    body = body[: body.index("\n}\n")]
    assert "keepA" in body and "keepB" in body, "selections must be preserved"
    assert body.index("keepA") < body.index("a.innerHTML = opts")


# --------------------------------------------------------------------------- #
# behaviour (no browser: the page's own JS, run under tests/js/dom_shim.js)
# --------------------------------------------------------------------------- #


@pytest.mark.skipif(NODE is None, reason="node is not installed; cannot execute page JS")
@pytest.mark.parametrize(
    ("clicked", "expect_a"),
    [("v003", "v002"), ("v001", "v002"), ("v008", "v007")],
)
def test_row_click_repaints_the_artifact_panel(tmp_path, html, clicked, expect_a):
    """The regression pin for the shipped defect: run the page, click a row.

    The shim boots the page on ``file:`` (embedded seed, zero fetch), builds the
    #versions rows out of the innerHTML the table just produced, dispatches a
    real click, and reports what 产物清单 and the A/B selects say afterwards.
    Before the fix this fails exactly as a reader saw it: clicking v003 left the
    panel on v008 and the selects on v007/v008.
    """
    page = tmp_path / "live.html"
    page.write_text(html)
    proc = subprocess.run(
        [NODE, str(SHIM), str(page), clicked], capture_output=True, text=True, timeout=60
    )
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout.strip().splitlines()[-1])
    assert report["errors"] == []
    assert clicked in report["panel_after"], "产物清单 must repaint to the clicked version"
    if clicked != "v008":
        assert "v008" not in report["panel_after"], "panel still shows the boot-time version"
    assert report["selB"] == clicked, "对比 (B) is the version under inspection"
    assert report["selA"] == expect_a, "基准 (A) is the row's predecessor"


# --------------------------------------------------------------------------- #
# writer
# --------------------------------------------------------------------------- #


def test_write_creates_the_page(tmp_path):
    target = live.write(tmp_path)
    assert target.name == "live.html"
    assert target.stat().st_size > 20000
    text = target.read_text()
    assert text.startswith("<!doctype html>")
    assert "@@" not in text


def test_write_is_deterministic_apart_from_the_build_stamp(tmp_path):
    first = live.write(tmp_path / "a").read_text()
    second = live.write(tmp_path / "b").read_text()
    assert _mask(first) == _mask(second)


def test_main_reports_the_version_count(tmp_path, capsys):
    argv = ["make_live_dashboard.py", "--out-dir", str(tmp_path)]
    import sys as _sys

    old = _sys.argv
    _sys.argv = argv
    try:
        assert live.main() == 0
    finally:
        _sys.argv = old
    out = capsys.readouterr().out
    assert re.search(r"live dashboard: .*\(\d+ versions, \d+ KB\)", out)
    assert (tmp_path / "live.html").exists()


def test_committed_page_is_up_to_date():
    """A stale committed page means ``file://`` readers see an old snapshot."""
    committed = live.DASHBOARD / "live.html"
    if not committed.exists():
        pytest.skip("live.html not generated yet")
    fresh = live.build_html(live.collect_seed())
    assert _mask(fresh) == _mask(committed.read_text()), (
        "live.html is stale: run python benchmarks/make_live_dashboard.py"
    )
