"""A page that ships its own snapshot must be stamped after the rows in it."""

import json

from pathlib import Path

from scripts import check_release_state as crs

ROOT = Path(__file__).resolve().parents[1]


def build(tmp_path, rows=("2026-12-25T09:00:46+0800",), data_stamp="2026-12-25T09:07:31+0800",
          seed_stamp="2026-12-25T09:07:31+0800", data=True, page=True):
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    for i, stamp in enumerate(rows):
        (ledger / f"08593{i}.json").write_text(json.dumps({"created_at": stamp}),
                                               encoding="utf-8")
    board = tmp_path / "benchmarks" / "results" / "dashboard"
    board.mkdir(parents=True)
    if data:
        payload = {"built_at": data_stamp, "cycles": [{"cycle": "085939"}]}
        (board / "live-cycles-data.js").write_text(
            "window.BOARD = " + json.dumps(payload) + ";\n", encoding="utf-8")
    if page:
        seed = {"built_at": seed_stamp, "versions_dir": "benchmarks/results/versions",
                "index": {"count": 1}, "manifests": {}}
        (board / "live.html").write_text(
            '<html><body><script id="seed" type="application/json">' +
            json.dumps(seed) + "</script></body></html>", encoding="utf-8")
    return tmp_path


def arm(root):
    return crs._seeded_pages_are_stamped_after_the_rows_they_summarize_unbound(root)


def test_a_page_stamped_after_the_rows_passes(tmp_path):
    assert arm(build(tmp_path)) == []


def test_a_data_page_stamped_before_the_newest_row_breaks(tmp_path):
    root = build(tmp_path, data_stamp="2026-12-25T08:00:00+0800")
    assert "live-cycles-data.js" in " ".join(arm(root))


def test_a_seed_stamped_before_the_newest_row_breaks(tmp_path):
    root = build(tmp_path, seed_stamp="2026-12-25T08:00:00+0800")
    assert "seed" in " ".join(arm(root))


def test_the_newest_row_is_the_one_compared(tmp_path):
    root = build(tmp_path, rows=("2026-12-25T08:00:00+0800", "2026-12-25T09:00:46+0800"),
                 data_stamp="2026-12-25T08:30:00+0800")
    assert "live-cycles-data.js" in " ".join(arm(root))


def test_a_stamp_without_an_offset_breaks(tmp_path):
    root = build(tmp_path, data_stamp="2026-12-25T09:07:31")
    assert "offset" in " ".join(arm(root))


def test_an_absent_data_page_is_not_judged(tmp_path):
    assert arm(build(tmp_path, data=False)) == []


def test_an_absent_live_page_is_not_judged(tmp_path):
    assert arm(build(tmp_path, page=False)) == []


def test_a_page_with_no_stamp_is_not_judged(tmp_path):
    root = build(tmp_path, data_stamp=None, seed_stamp=None)
    assert arm(root) == []


def test_a_row_without_an_offset_cannot_order_the_pages(tmp_path):
    root = build(tmp_path, rows=("2026-12-25T09:00:46",))
    (root / "benchmarks" / "results" / "dashboard" / "live-cycles-data.js").write_text(
        "window.BOARD = " + json.dumps({"built_at": "2026-12-25T07:00:00+0800"}) + ";\n",
        encoding="utf-8")
    assert arm(root) == []


def test_no_ledger_is_not_judged(tmp_path):
    board = tmp_path / "benchmarks" / "results" / "dashboard"
    board.mkdir(parents=True)
    assert arm(tmp_path) == []


def test_an_unreadable_data_page_breaks(tmp_path):
    root = build(tmp_path)
    (root / "benchmarks" / "results" / "dashboard" / "live-cycles-data.js").write_text(
        "window.BOARD = not json;\n", encoding="utf-8")
    assert arm(root) == []


def test_the_arm_is_wired_and_reported():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert ("bad_seeded_pages_stamped_after_rows = "
            "_seeded_pages_are_stamped_after_the_rows_they_summarize_unbound(root)") in source
    assert "(not bad_seeded_pages_stamped_after_rows," in source
    assert ('"a page that ships its own snapshot is stamped before the rows it '
            'summarizes: "') in source


def test_the_published_pages_are_stamped_after_the_archive():
    assert arm(ROOT) == []
