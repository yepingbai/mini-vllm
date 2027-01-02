"""A212 -- a snapshot board's heat cells must be the run's own case numbers."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

CASES = [("B1 decode", "decode_b1", "primary_tok_s", 14.733007270895929, 16.013452265388235, "1.09"),
         ("B8 decode", "decode_b8", "decode_tok_s", 80.30323841966828, 78.7643590802359, "0.98"),
         ("prefill 512", "prefill_512", "ttft_p50_ms", 1157.4533, 901.6267, "1.28")]
DASH = "\u2014"


def _cell(run, label, base, cand, text):
    return ('<td style="background:transparent" data-tip="#1 %s \u00b7 %s \u00b7 %s \u2192 %s">%s</td>'
            % (run, label, base, cand, text))


def _table(cells=None, rows=None):
    rows = rows if rows is not None else [
        ("B1 decode", [_cell("r1", "B1 decode", "14.733007270895929", "16.013452265388235", "1.09")]),
        ("B8 decode", [_cell("r1", "B8 decode", "80.30323841966828", "78.7643590802359", "0.98")]),
        ("prefill 512", [_cell("r1", "prefill 512", "1157.4533", "901.6267", "1.28")]),
    ]
    body = "".join('<tr><th class="rowhead">%s</th>%s</tr>' % (head, "".join(cs)) for head, cs in rows)
    return '<table class="heat"><tbody>%s</tbody></table>' % body


def _ledger(tmp_path, run="r1", metrics=None):
    d = tmp_path / "benchmarks" / "ledger"
    d.mkdir(parents=True, exist_ok=True)
    if metrics is None:
        metrics = {case: {"baseline": {field: base}, "candidate": {field: cand}}
                   for _l, case, field, base, cand, _r in CASES}
    (d / ("%s.json" % run)).write_text(json.dumps({"run_id": run, "metrics": metrics}),
                                       encoding="utf-8")


def _bundle(tmp_path, html=None, name="v001"):
    vdir = tmp_path / "benchmarks" / "results" / "versions" / name
    vdir.mkdir(parents=True, exist_ok=True)
    (vdir / "dashboard.html").write_text(html if html is not None else _table(), encoding="utf-8")


def _scan(tmp_path):
    rep = []
    counts = []
    ce.check_version_dashboard_heat(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def _clean(tmp_path):
    _ledger(tmp_path)
    _bundle(tmp_path)


def test_a_heat_table_its_rows_hold_is_clean(tmp_path):
    _clean(tmp_path)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 3, 6, 0]


def test_a_drifted_baseline_fires(tmp_path):
    _ledger(tmp_path)
    _bundle(tmp_path, _table(rows=[("B1 decode", [_cell("r1", "B1 decode", "14.733", "16.013452265388235", "1.09")])]))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 2, 1]
    assert rep[0]["check"] == "A212-dashboard-heat"
    assert rep[0]["level"] == "WARN"
    assert "r1 B1 decode quotes baseline 14.733 but the run holds 14.733007270895929" in rep[0]["msg"]


def test_a_drifted_candidate_fires(tmp_path):
    _ledger(tmp_path)
    _bundle(tmp_path, _table(rows=[("B8 decode", [_cell("r1", "B8 decode", "80.30323841966828", "80.0", "0.98")])]))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 2, 1]
    assert "quotes candidate 80.0 but the run holds 78.7643590802359" in rep[0]["msg"]


def test_a_ratio_the_pair_does_not_give_fires(tmp_path):
    _ledger(tmp_path)
    _bundle(tmp_path, _table(rows=[("B1 decode", [_cell("r1", "B1 decode", "14.733007270895929", "16.013452265388235", "1.10")])]))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 2, 1]
    assert "r1 prints '1.10' for B1 decode but its own pair gives '1.09'" in rep[0]["msg"]


def test_an_em_dash_where_the_run_holds_a_pair_fires(tmp_path):
    _ledger(tmp_path)
    _bundle(tmp_path, _table(rows=[("B1 decode", [_cell("r1", "B1 decode", "14.733007270895929", "16.013452265388235", DASH)])]))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 2, 1]
    assert "r1 prints '\u2014' for B1 decode but its own pair gives '1.09'" in rep[0]["msg"]


def test_a_number_where_the_run_holds_none_fires(tmp_path):
    _ledger(tmp_path, metrics={"decode_b1": {"baseline": {}, "candidate": {}}})
    _bundle(tmp_path, _table(rows=[("B1 decode", [_cell("r1", "B1 decode", "14.7", "16.0", "1.09")])]))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 2, 3]
    assert "r1 B1 decode quotes baseline 14.7 but the run holds None" in rep[0]["msg"]
    assert "r1 prints '1.09' where the run holds no pair" in rep[0]["msg"]


def test_an_em_dash_where_the_run_holds_no_pair_is_clean(tmp_path):
    _ledger(tmp_path, metrics={"decode_b1": {"baseline": {}, "candidate": {}}})
    _bundle(tmp_path, _table(rows=[("B1 decode", [_cell("r1", "B1 decode", "None", "None", DASH)])]))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 2, 0]


def test_prefill_is_read_baseline_over_candidate(tmp_path):
    _ledger(tmp_path)
    _bundle(tmp_path, _table(rows=[("prefill 512", [_cell("r1", "prefill 512", "1157.4533", "901.6267", "1.28")])]))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 2, 0]


def test_a_cell_naming_a_run_with_no_row_is_skipped(tmp_path):
    _ledger(tmp_path)
    _bundle(tmp_path, _table(rows=[("B1 decode", [_cell("ghost", "B1 decode", "14.7", "16.0", "9.99")])]))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_a_board_without_a_heat_table_is_skipped(tmp_path):
    _ledger(tmp_path)
    _bundle(tmp_path, html="<p>no heat</p>")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_rowhead_that_is_not_a_case_is_skipped(tmp_path):
    _ledger(tmp_path)
    _bundle(tmp_path, _table(rows=[("Overall", [_cell("r1", "Overall", "1.0", "2.0", "2.00")])]))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_every_drifting_cell_is_counted_and_five_problems_are_named(tmp_path):
    _ledger(tmp_path)
    cells = [_cell("r1", "B1 decode", "1.0", "2.0", "9.99") for _ in range(6)]
    _bundle(tmp_path, _table(rows=[("B1 decode", cells)]))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 6, 12, 18]
    assert len(rep) == 1
    assert rep[0]["msg"].count("quotes") == 4
    assert "its own pair gives" in rep[0]["msg"]
