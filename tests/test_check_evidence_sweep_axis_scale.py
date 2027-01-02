"""A258 -- a sweep figure's axis labels must lie on the scale its gridlines draw."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _svg(ticks):
    body = ""
    for y, label in ticks:
        body += ('<line x1="62" y1="%s" x2="604" y2="%s" stroke="#e5e7eb" stroke-width="1"/>'
                 '<text x="54" y="%s" text-anchor="end" fill="#52606d">%s</text>'
                 % (y, y, y, label))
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
    ce.check_sweep_axis_scale(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


EVEN = [(296, "0"), (222, "10"), (148, "20"), (74, "30")]


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, {})
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_even_scale_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"s1_threads": _svg(EVEN)})
    assert counts == [1, 4, 4, 0]
    assert rep == []


def test_relabelled_tick_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"s2_batch": _svg([(296, "0"), (222, "10"), (148, "25"), (74, "30")])})
    assert counts == [1, 4, 3, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A258-sweep-axis-scale"
    assert rep[0]["level"] == "WARN"


def test_thousands_suffix_is_read(tmp_path):
    rep, counts = _scan(tmp_path, {"s3_prompt": _svg([(296, "0"), (175, "2k"), (54, "4k")])})
    assert counts == [1, 3, 3, 0]
    assert rep == []


def test_inverted_axis_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"s1_threads": _svg([(74, "0"), (148, "10"), (222, "20"), (296, "30")])})
    assert counts[0] == 1
    assert counts[2] == 4
    assert len(rep) == 3
    assert all(r["check"] == "A258-sweep-axis-scale" for r in rep)


def test_single_label_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"s1_threads": _svg([(296, "0")])})
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_non_numeric_label_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, {"s1_threads": _svg([(296, "0"), (222, "x"), (148, "20"), (74, "30")])})
    assert counts == [1, 3, 3, 0]
    assert rep == []


def test_other_figure_names_are_ignored(tmp_path):
    rep, counts = _scan(tmp_path, {"perf_trend": _svg(EVEN)})
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_message_names_the_figure_and_label(tmp_path):
    rep, _ = _scan(tmp_path, {"s2_batch": _svg([(296, "0"), (222, "10"), (148, "25"), (74, "30")])})
    assert "s2_batch.svg" in rep[0]["msg"]
    assert "25" in rep[0]["msg"]


def test_message_points_at_the_figure(tmp_path):
    rep, _ = _scan(tmp_path, {"s2_batch": _svg([(296, "0"), (222, "10"), (148, "25"), (74, "30")])})
    assert rep[0]["path"].endswith(os.path.join("figs", "s2_batch.svg"))


def test_two_labels_define_their_own_scale(tmp_path):
    rep, counts = _scan(tmp_path, {"s3_prompt": _svg([(296, "0"), (54, "4k")])})
    assert counts == [1, 2, 2, 0]
    assert rep == []


def test_scale_tolerance_absorbs_rounding(tmp_path):
    rep, counts = _scan(tmp_path, {"s1_threads": _svg([(296, "0"), (228.5, "100"), (161.1, "200"), (93.6, "300")])})
    assert counts == [1, 4, 4, 0]


def test_half_unit_off_still_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"s1_threads": _svg([(296, "0"), (222, "10"), (148, "20"), (74, "30.4")])})
    assert counts == [1, 4, 4, 0]


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_sweep_axis_scale(rep, [str(tmp_path / "nope.json")], counts)
    assert counts == [0, 0, 0, 0]
    assert rep == []
