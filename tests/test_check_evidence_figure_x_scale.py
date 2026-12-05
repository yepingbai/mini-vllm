"""A260 -- a figure's x labels must lie on the scale its tick marks draw."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _svg(ticks, title="cycle #"):
    body = ""
    for x, label in ticks:
        body += '<text x="%s" y="314" text-anchor="middle">%s</text>' % (x, label)
    body += '<text x="333" y="334" text-anchor="middle">%s</text>' % title
    return "<svg>%s</svg>" % body


def _repo(tmp_path, files):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    figs = root / "benchmarks" / "results" / "figs"
    figs.mkdir(parents=True)
    for name, body in files.items():
        (figs / (name + ".svg")).write_text(body, encoding="utf-8")
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, files):
    rep = []
    counts = []
    ce.check_figure_x_scale(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


EVEN = [(206.2, "100"), (351.9, "200"), (497.6, "300")]


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, {})
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_even_ticks_are_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"perf_abs": _svg(EVEN)})
    assert counts == [1, 3, 3, 0]
    assert rep == []


def test_relabelled_tick_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"perf_abs": _svg([(206.2, "100"), (351.9, "250"), (497.6, "300")])})
    assert counts == [1, 3, 2, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A260-figure-x-scale"
    assert rep[0]["level"] == "WARN"


def test_thousands_suffix_is_read(tmp_path):
    rep, counts = _scan(tmp_path, {"s3_prompt": _svg([(167.0, "500"), (308.2, "1k"), (449.3, "1.5k"), (590.4, "2k")])})
    assert counts == [1, 4, 4, 0]
    assert rep == []


def test_backwards_axis_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"s1_threads": _svg([(107.2, "30"), (333.0, "20"), (558.8, "10")])})
    assert counts[0] == 1
    assert len(rep) == 2
    assert all(r["check"] == "A260-figure-x-scale" for r in rep)


def test_single_numeric_tick_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"perf_abs": _svg([(206.2, "100")])})
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_axis_title_is_not_a_tick(tmp_path):
    rep, counts = _scan(tmp_path, {"perf_abs": _svg(EVEN)})
    assert counts == [1, 3, 3, 0]


def test_other_figure_names_are_ignored(tmp_path):
    rep, counts = _scan(tmp_path, {"mystery": _svg(EVEN)})
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_message_names_the_figure_and_label(tmp_path):
    rep, _ = _scan(tmp_path, {"perf_trend": _svg([(223.2, "200"), (385.3, "450"), (547.3, "600")])})
    assert "perf_trend.svg" in rep[0]["msg"]
    assert "450" in rep[0]["msg"]


def test_message_points_at_the_figure(tmp_path):
    rep, _ = _scan(tmp_path, {"perf_trend": _svg([(223.2, "200"), (385.3, "450"), (547.3, "600")])})
    assert rep[0]["path"].endswith(os.path.join("figs", "perf_trend.svg"))


def test_two_ticks_define_their_own_scale(tmp_path):
    rep, counts = _scan(tmp_path, {"s2_batch": _svg([(206.5, "5"), (567.9, "15")])})
    assert counts == [1, 2, 2, 0]
    assert rep == []


def test_tolerance_absorbs_rounding(tmp_path):
    rep, counts = _scan(tmp_path, {"s2_batch": _svg([(206.5, "5"), (387.2, "10"), (567.9, "15")])})
    assert counts == [1, 3, 3, 0]


def test_all_five_pages_are_read(tmp_path):
    files = {n: _svg(EVEN) for n in ("s1_threads", "s2_batch", "s3_prompt", "perf_abs", "perf_trend")}
    rep, counts = _scan(tmp_path, files)
    assert counts == [5, 15, 15, 0]
    assert rep == []


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_figure_x_scale(rep, [str(tmp_path / "nope.json")], counts)
    assert counts == [0, 0, 0, 0]
    assert rep == []
