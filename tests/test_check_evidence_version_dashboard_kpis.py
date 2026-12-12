"""A210 -- a snapshot board's KPI tiles must be the values its bundle holds."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

CUM_OLD = "\u7d2f\u8ba1\u94fe\u4e58\uff08\u975e\u7aef\u5230\u7aef\uff09"
CUM_NEW = "\u7d2f\u8ba1\u52a0\u901f"
COUNT = "\u5408\u5165 / \u603b\u8f6e\u6b21"
PRE = "\u5f53\u524d prerelease"


def _tile(label, value):
    return '<div class="kpi-label">%s</div><div class="kpi-value">%s</div>' % (label, value)


def _bundle(tmp_path, tiles=None, manifest=None, row=None, points=None,
            name="v001", kpis=True, ledger=True):
    vdir = tmp_path / "benchmarks" / "results" / "versions" / name
    vdir.mkdir(parents=True, exist_ok=True)
    body = "".join(tiles if tiles is not None else _default_tiles())
    (vdir / "dashboard.html").write_text(
        '<section class="kpis">%s</section>' % body if kpis else "<p>no strip</p>",
        encoding="utf-8")
    (vdir / "manifest.json").write_text(json.dumps(manifest if manifest is not None else
                                  {"cumulative": 2.8371683108159402,
                                   "candidate_sha": "8c9c26df1234"}), encoding="utf-8")
    if ledger:
        (vdir / "ledger.jsonl").write_text(json.dumps(row if row is not None else
                                        {"metrics": {"decode_b1": {"candidate": {"primary_tok_s": 44.375}},
                                                     "decode_b8": {"candidate": {"decode_tok_s": 78.76}},
                                                     "prefill_512": {"candidate": {"ttft_p50_ms": 512.4}}}}),
                                        encoding="utf-8")
    (vdir / "trend.json").write_text(json.dumps(
        {"points": points if points is not None else [{"decision": "accepted"},
                                                      {"decision": "rejected"}]}), encoding="utf-8")


def _default_tiles():
    return [_tile(CUM_OLD, "2.837\u00d7"), _tile("B1 decode", "44.4"),
            _tile("B8 decode", "78.8"), _tile("prefill 512", "512"),
            _tile(COUNT, "1 / 2"), _tile(PRE, "8c9c26df")]


def _scan(tmp_path):
    rep = []
    counts = []
    ce.check_version_dashboard_kpis(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def _clean(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    _bundle(tmp_path)


def test_a_strip_its_bundle_holds_is_clean(tmp_path):
    _clean(tmp_path)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 6, 6, 0]


def test_a_stale_multiplier_fires(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, tiles=[_tile(CUM_OLD, "2.900\u00d7")] + _default_tiles()[1:])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 6, 6, 1]
    assert rep[0]["check"] == "A210-dashboard-kpis"
    assert rep[0]["level"] == "WARN"
    assert "the cumulative tile prints '2.900\u00d7' but the bundle gives '2.837\u00d7'" in rep[0]["msg"]


def test_the_older_multiplier_label_is_read_as_the_same_tile(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, tiles=[_tile(CUM_NEW, "2.837\u00d7")] + _default_tiles()[1:])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 6, 6, 0]


def test_b1_is_compared_at_the_three_significant_digits_the_page_prints(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, tiles=_default_tiles()[:1] + [_tile("B1 decode", "44.4")] + _default_tiles()[2:])
    rep, _ = _scan(tmp_path)
    assert rep == []


def test_a_stale_b1_fires(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, tiles=_default_tiles()[:1] + [_tile("B1 decode", "45.0")] + _default_tiles()[2:])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 6, 6, 1]
    assert "the B1 decode tile prints '45.0' but the bundle gives '44.4'" in rep[0]["msg"]


def test_a_stale_b8_fires(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, tiles=_default_tiles()[:2] + [_tile("B8 decode", "80.1")] + _default_tiles()[3:])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 6, 6, 1]
    assert "the B8 decode tile prints '80.1' but the bundle gives '78.8'" in rep[0]["msg"]


def test_prefill_is_compared_in_whole_milliseconds(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, tiles=_default_tiles()[:3] + [_tile("prefill 512", "513")] + _default_tiles()[4:])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 6, 6, 1]
    assert "the prefill 512 tile prints '513' but the bundle gives '512'" in rep[0]["msg"]


def test_a_count_that_is_not_the_curve_fires(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, tiles=_default_tiles()[:4] + [_tile(COUNT, "2 / 2")] + _default_tiles()[5:])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 6, 6, 1]
    assert "the counts tile prints '2 / 2' but the bundle gives '1 / 2'" in rep[0]["msg"]


def test_a_superseded_commit_prefix_fires(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, tiles=_default_tiles()[:5] + [_tile(PRE, "1be391e4")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 6, 6, 1]
    assert "the prerelease tile prints '1be391e4' but the bundle gives '8c9c26df'" in rep[0]["msg"]


def test_a_board_without_a_kpi_strip_is_skipped(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, kpis=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_bundle_without_a_readable_ledger_copy_is_skipped(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    _bundle(tmp_path, ledger=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_every_drifting_tile_is_counted_and_five_are_named(tmp_path):
    _clean(tmp_path)
    tiles = [_tile(CUM_OLD, "9.999\u00d7"), _tile("B1 decode", "1.00"),
             _tile("B8 decode", "2.00"), _tile("prefill 512", "3"),
             _tile(COUNT, "5 / 6"), _tile(PRE, "deadbeef")]
    _bundle(tmp_path, tiles=tiles)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 6, 6, 6]
    assert len(rep) == 1
    assert rep[0]["msg"].count("but the bundle gives") == 5
