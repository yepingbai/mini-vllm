"""A86: the published G4 table must be the projection of its own JSON."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _entry(run_id, decision="rejected", recorded=True, structural=None,
           metrics="null", status="recorded_true_unmeasured",
           evidence="no_gate.json"):
    return {"run_id": run_id, "decision": decision, "recorded_g4": recorded,
            "structural_g4": structural, "metrics": metrics, "status": status,
            "evidence": evidence}


def _cell(value):
    if value is True:
        return "true"
    if value is False:
        return "false"
    return "—"


def _md(entries, digest="sha256:abc", rows=None, drop=None):
    lines = ["# G4 可复现性登记（GATE_REGISTRY）", "", "## 全表", "",
             "| run_id | decision | recorded G4 | structural G4 | metrics | 状态 | 证据 |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for e in (entries if rows is None else rows):
        if drop and e["run_id"] == drop:
            continue
        rec = "**true ⚠**" if e["status"] == "recorded_true_unmeasured" else _cell(e["recorded_g4"])
        lab = ce.A86_STATUS_LABELS[e["status"]]
        lines.append(f"| {e['run_id']} | {e['decision']} | {rec} | {_cell(e['structural_g4'])} "
                     f"| {e['metrics']} | {lab} | {e['evidence']} |")
    lines += ["", f"ledger digest: `{digest}`", ""]
    return "\n".join(lines)


def _repo(tmp_path, entries, md=None, digest="sha256:abc"):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    (repo / "benchmarks" / "results").mkdir(parents=True, exist_ok=True)
    (repo / ce.A86_REGISTRY_JSON).write_text(
        json.dumps({"entries": entries, "ledger_digest": digest}), encoding="utf-8")
    if md is not False:
        (repo / ce.A86_REGISTRY_MD).write_text(
            md if md is not None else _md(entries, digest), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_registry_table(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


ONE = [_entry("a", structural=True, metrics="measured", status="measured_clean",
              evidence="comparison.json")]


def test_a_table_that_projects_its_json_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ONE))
    assert rep == []
    # 1 row-count + 1 presence + 6 cells + 1 digest
    assert counts == [1, 9, 0]


def test_two_rows_count_separately(tmp_path):
    rows = [_entry("a", structural=True, metrics="measured", status="measured_clean"),
            _entry("b")]
    rep, counts = _scan(_repo(tmp_path, rows))
    assert rep == []
    assert counts == [2, 16, 0]


def test_a_wrong_decision_cell_is_flagged(tmp_path):
    md = _md(ONE).replace("| rejected |", "| accepted |")
    rep, counts = _scan(_repo(tmp_path, ONE, md=md))
    assert len(rep) == 1
    assert rep[0]["check"] == "A86-registry-table-drift"
    assert rep[0]["level"] == "WARN"
    assert "decision='accepted'" in rep[0]["msg"]
    assert counts == [1, 9, 1]


def test_a_wrong_structural_cell_is_flagged(tmp_path):
    md = _md(ONE).replace("| true | true | measured |", "| true | — | measured |")
    rep, _ = _scan(_repo(tmp_path, ONE, md=md))
    assert len(rep) == 1
    assert "structural" in rep[0]["msg"]


def test_a_wrong_metrics_cell_is_flagged(tmp_path):
    md = _md(ONE).replace("| measured | 已实测", "| null | 已实测")
    rep, _ = _scan(_repo(tmp_path, ONE, md=md))
    assert len(rep) == 1
    assert "metrics='null'" in rep[0]["msg"]


def test_a_wrong_status_label_is_flagged(tmp_path):
    md = _md(ONE).replace("已实测·干净", "已实测·不稳定")
    rep, _ = _scan(_repo(tmp_path, ONE, md=md))
    assert len(rep) == 1
    assert "status=" in rep[0]["msg"]


def test_a_wrong_evidence_cell_is_flagged(tmp_path):
    md = _md(ONE).replace("| comparison.json |", "| no_gate.json |")
    rep, _ = _scan(_repo(tmp_path, ONE, md=md))
    assert len(rep) == 1
    assert "evidence=" in rep[0]["msg"]


def test_a_missing_row_is_flagged(tmp_path):
    rows = [_entry("a"), _entry("b")]
    md = _md(rows, drop="b")
    rep, counts = _scan(_repo(tmp_path, rows, md=md))
    assert len(rep) == 2  # the missing row, and the table now holding one row less
    assert any("no row for it" in r["msg"] for r in rep)
    assert any("table row" in r["msg"] for r in rep)
    assert counts == [1, 10, 2]  # row-count + a's 7 + b's presence + digest


def test_a_stale_digest_is_flagged(tmp_path):
    md = _md(ONE, digest="sha256:dead")
    rep, counts = _scan(_repo(tmp_path, ONE, md=md))
    assert len(rep) == 1
    assert "digest" in rep[0]["msg"]
    assert counts == [1, 9, 1]


def test_a_missing_table_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ONE, md=False))
    assert rep == []
    assert counts == [0, 0, 0]
