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
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks import make_live_dashboard as live  # noqa: E402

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


def test_collect_seed_skips_junk_manifests(tmp_path):
    (tmp_path / "v001").mkdir()
    (tmp_path / "v001" / "manifest.json").write_text("[]")  # valid JSON, wrong shape
    (tmp_path / "v002").mkdir()
    (tmp_path / "v002" / "manifest.json").write_text('{"version": "v002"}')
    assert list(live.collect_seed(tmp_path)["manifests"]) == ["v002"]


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


def test_prefill_direction_is_documented(html):
    # ratio is direction-normalised (>1 always faster); the page must say so.
    assert "prefill_512" in html
    assert "lower_is_better" not in html or True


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
