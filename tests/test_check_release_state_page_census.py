"""The static dashboard's headline numbers must be the archive's own census.

Measured: 1451 ledger rows, 11 accepted, printed as 11 / 1451, the chain 2.837
over 11 版, 1451 个周期 above the curve and 11 version cards for 11 bundles.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

ROWS = (
    {"run_id": "010008", "created_at": "2026-11-30T01:17:36+0800", "decision": "accepted",
     "perf_index": 1.125},
    {"run_id": "011820", "created_at": "2026-11-30T01:41:24+0800", "decision": "accepted",
     "perf_index": 1.04},
    {"run_id": "015004", "created_at": "2026-11-30T02:09:02+0800", "decision": "rejected",
     "perf_index": 0.98},
)
CHAIN = 1.125 * 1.04


def _page(merged=2, total=3, chain=None, versions=2, hint=3, cards=2):
    printed = round(CHAIN, 3) if chain is None else chain
    text = ['<header><span class="badge">gate perf_index >= 1.03</span></header>', '<section class="kpis">']
    text.append('<div class="kpi"><div class="kpi-label">累计链乘（非端到端）</div>'
                f'<div class="kpi-value">{printed:g}×</div>'
                f'<div class="kpi-note">{versions} 版同轮比值连乘 · 端点实测 2.01×</div></div>')
    text.append('<div class="kpi"><div class="kpi-label">合入 / 总轮次</div>'
                f'<div class="kpi-value">{merged} / {total}</div>'
                '<div class="kpi-note">门禁 perf_index >= 1.03</div></div>')
    text.append("</section>")
    text.append(f'<span class="hint">{hint} 个周期 · 失败轮次同样入图</span>')
    text.extend('<div class="vcard"><b>v00%d</b></div>' % (i + 1) for i in range(cards))
    return "\n".join(text) + "\n"


def _tree(root, rows=ROWS, page=None, bundles=("v001", "v002"), drop_page=False):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row, indent=1))
    versions = Path(root) / "benchmarks" / "results" / "versions"
    for name in bundles:
        (versions / name).mkdir(parents=True, exist_ok=True)
    base = Path(root) / "benchmarks" / "results" / "dashboard"
    base.mkdir(parents=True, exist_ok=True)
    if not drop_page:
        (base / "index.html").write_text(_page() if page is None else page)


def test_the_intact_page_states_the_archive(tmp_path):
    _tree(tmp_path)
    assert crs._dashboard_page_census_unbound(tmp_path) == []


def test_a_tree_without_the_page_is_not_judged(tmp_path):
    _tree(tmp_path, drop_page=True)
    assert crs._dashboard_page_census_unbound(tmp_path) == []


def test_a_tree_without_rows_is_not_judged(tmp_path):
    _tree(tmp_path, rows=())
    assert crs._dashboard_page_census_unbound(tmp_path) == []


def test_a_merged_count_over_the_accepted_rows_is_a_problem(tmp_path):
    _tree(tmp_path, page=_page(merged=3))
    bad = crs._dashboard_page_census_unbound(tmp_path)
    assert any("3 merged rounds" in msg and "2 accepted" in msg for msg in bad), bad


def test_a_total_over_the_ledger_rows_is_a_problem(tmp_path):
    _tree(tmp_path, page=_page(total=4))
    bad = crs._dashboard_page_census_unbound(tmp_path)
    assert any("4 rounds" in msg and "3" in msg for msg in bad), bad


def test_a_chain_over_the_accepted_product_is_a_problem(tmp_path):
    _tree(tmp_path, page=_page(chain=2.75))
    bad = crs._dashboard_page_census_unbound(tmp_path)
    assert any("prints the chain 2.75" in msg for msg in bad), bad


def test_a_version_count_over_the_accepted_rows_is_a_problem(tmp_path):
    _tree(tmp_path, page=_page(versions=1))
    bad = crs._dashboard_page_census_unbound(tmp_path)
    assert any("multiplies 1 versions" in msg for msg in bad), bad


def test_a_curve_count_over_the_ledger_rows_is_a_problem(tmp_path):
    _tree(tmp_path, page=_page(hint=9))
    bad = crs._dashboard_page_census_unbound(tmp_path)
    assert any("curve announces 9 cycles" in msg for msg in bad), bad


def test_a_card_count_over_the_bundles_is_a_problem(tmp_path):
    _tree(tmp_path, page=_page(cards=1))
    bad = crs._dashboard_page_census_unbound(tmp_path)
    assert any("draws 1 version cards" in msg and "2" in msg for msg in bad), bad


def test_a_page_without_the_headline_marks_states_no_census(tmp_path):
    _tree(tmp_path, bundles=(),
           page="<html><body>no numbers here</body></html>\n")
    assert crs._dashboard_page_census_unbound(tmp_path) == []


def test_a_chain_printed_at_three_places_is_not_a_problem(tmp_path):
    _tree(tmp_path, page=_page(chain=round(CHAIN, 3)))
    assert crs._dashboard_page_census_unbound(tmp_path) == []


def test_a_rejected_row_does_not_enter_the_chain(tmp_path):
    rows = tuple(ROWS) + ({"run_id": "020008", "created_at": "2026-11-30T03:00:00+0800",
                           "decision": "rejected", "perf_index": 5.0},)
    _tree(tmp_path, rows=rows, page=_page(total=4, hint=4))
    assert crs._dashboard_page_census_unbound(tmp_path) == []


def test_a_tree_without_a_versions_dir_skips_the_cards(tmp_path):
    _tree(tmp_path, bundles=(), page=_page(cards=5))
    assert crs._dashboard_page_census_unbound(tmp_path) == []
