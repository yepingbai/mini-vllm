"""Who bills a board's unreadable parts, and which arms may not promise to.

Round 191648 settled the first half of this boundary: a page that cannot be
decoded is A27's finding, and every other reader of ``index.html`` abstains and
counts.  What it left standing was the other half, and it was a family of arms
whose docstring advertised an ``A##-...-unreadable`` code their body could never
emit -- a promise the code could not keep, invisible to the meta-audits because
those compare only the arm prefix (``A28``), not the companion code.

The rule pinned here is "the owner of the missing piece reports it":

* the page is A27's, so no structural loss of the page is re-billed by anybody;
* the heat *axis* -- the marker, the ``<thead>``, the
  ``<th title="...">#n</th>`` headers -- is A28's, because A28 stops at
  ``</thead>``; a heat table A28 cannot read emits
  ``A28-index-heat-unreadable``;
* the heat *body* -- the ``<tbody>`` and the ``<th class="rowhead">`` case rows
  below that axis -- is read only by A32, so a body-less table or a body with no
  recognisable case row emits ``A32-index-heat-cell-unreadable``, and the two
  arms never bill the same shape;
* ``<table class="cycles">`` is A29's, so A30 and A31 (which read cells inside
  it) declare no companion id at all and only count;
* the board's ``versions[]`` is read by A24 and nobody else, so its shape is
  ``A24-dashboard-versions-unreadable``;
* the live payload is billed by A25 and the board by A22/A33/A34, so A38's
  retired companion id is not replaced;
* the ledger directory belongs to the ledger, so a failed ``os.listdir`` is
  counted by each reader and reported by none.

The static assertion at the bottom is the point of the file: it re-derives the
whole family from the shipped source, so a future arm cannot re-introduce a
dead ``-unreadable`` code without reddening a test.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402

SOURCE = ROOT / "scripts" / "check_evidence.py"

RETIRED = (
    "A30-index-range-unreadable",
    "A31-index-cv-reason-unreadable",
    "A38-live-chain-unreadable",
)

REVIVED = (
    "A24-dashboard-versions-unreadable",
    "A28-index-heat-unreadable",
    "A32-index-heat-cell-unreadable",
)


# --------------------------------------------------------------------------- #
# a heat-table tree for A28
# --------------------------------------------------------------------------- #
def _rows(n=3):
    return [{"run_id": f"90000{i}",
             "created_at": f"2026-12-0{i + 1}T00:5{i}:00+0800",
             "decision": "rejected"} for i in range(n)]


def _head(cells):
    th = "".join(f'<th title="{rid} \u00b7 {stamp}">#{n}</th>' for n, rid, stamp in cells)
    return f'<table class="heat"><thead><tr><th></th>{th}</tr></thead><tbody></tbody></table>'


def _heat_page(cells=None):
    cells = cells if cells is not None else [
        (1, "900000", "12-01 00:50"), (2, "900001", "12-02 00:51"),
        (3, "900002", "12-03 00:52")]
    return '<section class="kpis"></section>' + _head(cells)


def _tree(tmp_path, page=None, rows=None) -> Path:
    root = tmp_path / "benchmarks"
    (root / "ledger").mkdir(parents=True, exist_ok=True)
    for row in (rows if rows is not None else _rows()):
        (root / "ledger" / f"{row['run_id']}.json").write_text(json.dumps(row))
    dash = root / "results" / "dashboard"
    dash.mkdir(parents=True, exist_ok=True)
    (dash / "index.html").write_text(page if page is not None else _heat_page())
    return root


def _scan28(tree: Path):
    rep, counts = [], []
    ce.check_index_heat(rep, [str(tree)], counts)
    return rep, counts


# --------------------------------------------------------------------------- #
# A28: the heat table is its own artifact, so its loss is a finding
# --------------------------------------------------------------------------- #
def test_a_page_without_a_heat_table_is_a_finding(tmp_path):
    rep, counts = _scan28(_tree(tmp_path, page="<html><body>none</body></html>"))

    assert [r["check"] for r in rep] == ["A28-index-heat-unreadable"]
    assert counts[4] == 1
    assert "benchmarks/results/dashboard/index.html" in rep[0]["msg"]
    assert "<table class=\"heat\">" in rep[0]["msg"] or "<table" in rep[0]["msg"]


def test_a_heat_head_that_never_closes_is_a_finding(tmp_path):
    page = ('<section class="kpis"></section><table class="heat"><thead>'
            '<th title="900000 \u00b7 12-01 00:50">#1</th>')
    rep, counts = _scan28(_tree(tmp_path, page=page))

    assert [r["check"] for r in rep] == ["A28-index-heat-unreadable"]
    assert counts[4] == 1
    assert "</thead>" in rep[0]["msg"]


def test_a_heat_head_with_no_headers_is_a_finding(tmp_path):
    page = ('<section class="kpis"></section><table class="heat">'
            '<thead><tr><th></th></tr></thead><tbody></tbody></table>')
    rep, counts = _scan28(_tree(tmp_path, page=page))

    assert [r["check"] for r in rep] == ["A28-index-heat-unreadable"]
    assert counts[4] == 1
    assert "<th" in rep[0]["msg"]


def test_an_undecodable_page_is_A27s_and_not_A28s(tmp_path):
    """One defect, one id: A27 reports the page, A28 only counts it."""
    tree = _tree(tmp_path)
    (tree / "results" / "dashboard" / "index.html").write_bytes(b"\xff\xfe<table>")
    rep, counts = _scan28(tree)

    assert rep == []
    assert counts[4] == 1


def test_a_failed_ledger_listdir_is_counted_not_reported(tmp_path, monkeypatch):
    """The ledger directory is not this arm's artifact: count once, never bill."""
    tree = _tree(tmp_path)

    def boom(_path):
        raise OSError("denied")

    monkeypatch.setattr(ce.os, "listdir", boom)
    rep, counts = _scan28(tree)

    assert rep == []
    assert counts == [0, 0, 0, 0, 1]


def test_a_healthy_heat_axis_is_still_bound(tmp_path):
    """The finding must not fire on a page that is right (this is the regression)."""
    rep, counts = _scan28(_tree(tmp_path))

    assert rep == []
    assert counts[0] == 1
    assert counts[1] == 3
    assert counts[2] == 3
    assert counts[3] == 3
    assert counts[4] == 0


# --------------------------------------------------------------------------- #
# A32: the body under A28's axis is this arm's own artifact
# --------------------------------------------------------------------------- #
def _heat_table(head=True, body="<tbody></tbody>"):
    th = ('<th title="900000 \u00b7 12-01 00:50">#1</th>'
          '<th title="900001 \u00b7 12-02 00:51">#2</th>'
          '<th title="900002 \u00b7 12-03 00:52">#3</th>')
    thead = f"<thead><tr><th></th>{th}</tr></thead>" if head else ""
    return f'<section class="kpis"></section><table class="heat">{thead}{body}</table>'


def _case_row(label="B8 decode"):
    return f'<tr><th class="rowhead">{label}</th><td>1.00</td></tr>'


def _scan32(tree: Path):
    rep, counts = [], []
    ce.check_index_heat_cells(rep, [str(tree)], counts)
    return rep, counts


def test_a_heat_table_with_no_body_is_a_finding(tmp_path):
    """A28 stops at </thead>; the tbody is read only here, so nobody else bills it."""
    rep, counts = _scan32(_tree(tmp_path, page=_heat_table(body="")))

    assert [r["check"] for r in rep] == ["A32-index-heat-cell-unreadable"]
    assert counts[4] == 1
    assert "<tbody>" in rep[0]["msg"]


def test_a_heat_body_with_no_case_row_is_a_finding(tmp_path):
    page = _heat_table(body="<tbody><tr><td>1.00</td></tr></tbody>")
    rep, counts = _scan32(_tree(tmp_path, page=page))

    assert [r["check"] for r in rep] == ["A32-index-heat-cell-unreadable"]
    assert counts[4] == 1
    assert "rowhead" in rep[0]["msg"]


def test_a_missing_heat_table_stays_A28s_finding(tmp_path):
    """The two arms split the heat table; neither may bill the other's half."""
    page = "<html><body>none</body></html>"
    rep28, _ = _scan28(_tree(tmp_path / "a", page=page))
    rep32, counts32 = _scan32(_tree(tmp_path / "b", page=page))

    assert [r["check"] for r in rep28] == ["A28-index-heat-unreadable"]
    assert rep32 == []
    assert counts32[4] == 1


def test_the_two_heat_arms_bill_disjoint_shapes(tmp_path):
    """Dispatch order over one tree must yield exactly one finding, not two."""
    for page, want in (
            ("<html><body>none</body></html>", "A28-index-heat-unreadable"),
            (_heat_table(body=""), "A32-index-heat-cell-unreadable"),
            (_heat_table(body="<tbody>" + _case_row() + "</tbody>"), None)):
        rep, _ = [], None
        ce.check_index_heat(rep, [str(_tree(tmp_path, page=page))])
        ce.check_index_heat_cells(rep, [str(_tree(tmp_path, page=page))])
        assert [r["check"] for r in rep] == ([want] if want else [])


# --------------------------------------------------------------------------- #
# A30/A31: cells of somebody else's container promise nothing
# --------------------------------------------------------------------------- #
def _cycles_page():
    cells = "".join("<td>%s</td>" % v for v in (
        "#1", "900000", "12-01 00:50", "rejected", "1.000", "12/12",
        "15.90 \u2192 16.00", "\u2014", "3.1%", "\u2014", "", ""))
    return ('<table class="cycles"><thead><tr><th>cycle</th></tr></thead><tbody>'
            f'<tr id="cycle-900000">{cells}</tr></tbody></table>')


@pytest.mark.parametrize("arm, key", [
    ("check_index_table_ranges", "range_counts"),
    ("check_index_table_cv_reason", "cv_counts"),
    ("check_index_heat_cells", "cell_counts"),
])
def test_a_missing_container_is_counted_and_not_re_billed(tmp_path, arm, key):
    """A29 bills the cycles table and A28 the heat table; these three only count."""
    tree = _tree(tmp_path, page="<html><body>none</body></html>")
    rep, counts = [], []
    getattr(ce, arm)(rep, [str(tree)], counts)

    assert rep == []
    assert counts[4] == 1


@pytest.mark.parametrize("arm", [
    "check_index_table_ranges",
    "check_index_table_cv_reason",
    "check_index_heat_cells",
])
def test_a_failed_ledger_listdir_is_counted_by_these_readers_too(
        tmp_path, monkeypatch, arm):
    """The shape used to return on a bare `return`, leaving the counter at zero."""
    tree = _tree(tmp_path, page=_cycles_page() + _heat_table(
        body="<tbody>" + _case_row() + "</tbody>"))

    def boom(_path):
        raise OSError("denied")

    monkeypatch.setattr(ce.os, "listdir", boom)
    rep, counts = [], []
    getattr(ce, arm)(rep, [str(tree)], counts)

    assert rep == []
    assert counts[4] == 1


# --------------------------------------------------------------------------- #
# the family, re-derived from the shipped source
# --------------------------------------------------------------------------- #
def _declared_but_never_emitted(source: str):
    """Every (function, code) where the docstring promises an id the body lacks."""
    tree = ast.parse(source)
    dead = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        doc = ast.get_docstring(node)
        if not doc:
            continue
        declared = set(re.findall(r"A\d+-[a-z0-9-]*-unreadable", doc))
        if not declared:
            continue
        body = (ast.get_source_segment(source, node) or "").replace(doc, "")
        emitted = set(re.findall(r'"(A\d+-[a-z0-9-]+)"', body))
        dead.extend((node.name, code) for code in sorted(declared - emitted))
    return dead


def test_no_arm_promises_a_code_it_cannot_fire():
    """The family that was six arms at 5905319d, and is empty now."""
    dead = _declared_but_never_emitted(SOURCE.read_text(encoding="utf-8"))

    assert dead == []


def test_every_revived_code_can_actually_fire():
    """The other half of the assertion: absence of a promise is not a fix."""
    source = SOURCE.read_text(encoding="utf-8")

    for code in REVIVED:
        assert source.count(f'"{code}"') == 1, code


def test_the_retired_companion_ids_are_gone_from_the_source():
    """Retired, not merely unreachable: the promise is no longer made anywhere."""
    source = SOURCE.read_text(encoding="utf-8")

    for code in RETIRED:
        assert code not in source


def test_the_real_page_still_reads_as_before():
    """The audit reads the repo's own board: no unreadable, no new finding."""
    tree = ROOT / "benchmarks"
    if not (tree / "ledger").is_dir():
        pytest.skip("no archive in this checkout")
    checks = ("check_index_heat", "check_index_table_ranges",
              "check_index_table_cv_reason", "check_index_heat_cells",
              "check_dashboard_versions", "check_live_cycles_chain")
    for arm in checks:
        rep = []
        getattr(ce, arm)(rep, [str(tree)])
        assert [r["check"] for r in rep if r["check"].endswith("-unreadable")] == []
    rep = []
    ce.check_index_heat(rep, [str(tree)])
    assert rep == []
