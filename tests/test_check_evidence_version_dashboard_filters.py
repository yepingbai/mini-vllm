"""A217 -- every decision a snapshot board can show must be a filter it offers."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

LABEL = {"accepted": "合入", "rejected": "否决", "inconclusive": "不确定"}


def _buttons(spec=None, all_active=True):
    spec = spec if spec is not None else [("all", "全部")] + [(d, w) for d, w in LABEL.items()]
    out = []
    for value, label in spec:
        attrs = ' class="active"' if (value == "all" and all_active) else ""
        out.append('<button%s data-filter="%s">%s</button>' % (attrs, value, label))
    return '<div class="filters">%s</div>' % "".join(out)


def _rows(decisions=("accepted", "rejected", "inconclusive")):
    return "".join(
        '<tr id="cycle-%06d" class="row %s" data-decision="%s"><td>%d</td></tr>'
        % (i + 1, d, d, i + 1) for i, d in enumerate(decisions))


def _board(bar=None, rows=None):
    return ("<html><body>%s<div class=\"table-wrap\"><table class=\"cycles\"><tbody>%s</tbody>"
            "</table></div></body></html>"
            % (bar if bar is not None else _buttons(), rows if rows is not None else _rows()))


def _bundle(tmp_path, text=None, name="v001", board=True):
    vdir = tmp_path / "benchmarks" / "results" / "versions" / name
    vdir.mkdir(parents=True, exist_ok=True)
    if board:
        (vdir / "dashboard.html").write_text(text if text is not None else _board(),
                                             encoding="utf-8")


def _scan(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_version_dashboard_filters(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_bar_its_rows_support_is_clean(tmp_path):
    _bundle(tmp_path)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 4, 10, 0]


def test_a_decision_without_a_button_fires(tmp_path):
    _bundle(tmp_path, text=_board(rows=_rows(("accepted", "rejected", "timeout"))))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 4, 10, 1]
    assert rep[0]["check"] == "A217-dashboard-filters"
    assert rep[0]["level"] == "WARN"
    assert "the table rows timeout but the bar offers no button for them" in rep[0]["msg"]


def test_a_button_labelled_with_another_word_fires(tmp_path):
    spec = [("all", "全部"), ("accepted", "合入"), ("rejected", "拒绝"), ("inconclusive", "不确定")]
    _bundle(tmp_path, text=_board(bar=_buttons(spec)))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 4, 10, 1]
    assert "the 'rejected' button is labelled '拒绝', not '否决'" in rep[0]["msg"]


def test_a_filter_that_is_not_a_decision_fires_once(tmp_path):
    spec = [("all", "全部")] + [(d, w) for d, w in LABEL.items()] + [("timeout", "超时")]
    _bundle(tmp_path, text=_board(bar=_buttons(spec),
                                  rows=_rows(("accepted", "rejected", "inconclusive", "timeout"))))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 5, 12, 1]
    assert "the bar offers a filter 'timeout' that is not a decision the archive records" in rep[0]["msg"]


def test_an_all_button_that_is_not_active_fires(tmp_path):
    _bundle(tmp_path, text=_board(bar=_buttons(all_active=False)))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 4, 10, 1]
    assert "the bar's 'all' button is not the one it opens on" in rep[0]["msg"]


def test_a_bar_without_an_all_button_fires(tmp_path):
    spec = [(d, w) for d, w in LABEL.items()]
    _bundle(tmp_path, text=_board(bar=_buttons(spec)))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 3, 8, 1]
    assert "the bar offers no 'all' button" in rep[0]["msg"]


def test_a_button_no_row_uses_is_allowed(tmp_path):
    _bundle(tmp_path, text=_board(rows=_rows(("accepted",))))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 4, 10, 0]


def test_a_board_without_a_filter_bar_is_skipped(tmp_path):
    _bundle(tmp_path, text=_board(bar="<div></div>"))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_board_without_rows_is_skipped(tmp_path):
    _bundle(tmp_path, text=_board(rows=""))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_bundle_without_a_board_is_skipped(tmp_path):
    _bundle(tmp_path, board=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_two_boards_are_counted_together(tmp_path):
    _bundle(tmp_path, name="v001")
    _bundle(tmp_path, name="v002", text=_board(bar=_buttons(all_active=False)))
    rep, counts = _scan(tmp_path)
    assert counts == [2, 8, 20, 1]
    assert rep[0]["cycle"] == "v002"


def test_the_chinese_labels_are_the_canonical_ones(tmp_path):
    spec = [("all", "全部"), ("accepted", "合入"), ("rejected", "否决"), ("inconclusive", "不确定")]
    _bundle(tmp_path, text=_board(bar=_buttons(spec)))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 4, 10, 0]
