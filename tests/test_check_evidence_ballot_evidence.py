"""A112: the ballot's option tables must be the numbers its evidence measured."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

BALLOT = """# 表决票
**cycle:** `143007`
输入全部来自实测：`sigma(pi) = 1.405%`；CV 放行率 0.4545（现行）/ 0.8182（只查判决字段，`140010`）；一次 draw 200 s。

## 1. 五个可选配置

| 选项 | bar | CV 规则 | 说明 |
|---|---|---|---|
| **A** | 1.030 | 现行（所有字段） | 现状 |
| B | 1.020 | 现行 | 只降 bar |

## 2. 两栏读数

| 选项 | CV 放行率 | 真 +3% 的落地率 | **看到 +3% 要几轮** | 等效墙钟 | 真 +2% 落地率 | **每 100 次抽样的假通过** |
|---|---|---|---|---|---|---|
| **A（现状）** | 45.5% | 22.7% | **4.40 轮** | 14.7 min | **23.8%** | **0.74** |
| B | 45.5% | 34.6% | 2.89 轮 | 9.6 min | 50.0% | 3.51 |
"""

COST = {
    "cv_clear_all_fields": 0.4545,
    "cv_clear_decision_fields": 0.8182,
    "draw_seconds": 200.0,
    "options": [
        {
            "id": "A", "bar": 1.03, "cv_clear": 0.4545,
            "cycle_cost_minutes_for_3pct": 14.7, "cycles_per_landing_3pct": 4.4,
            "false_accepts_per_100_draws": 0.74, "land_rate_true_3pct": 0.2272,
            "p_pass_true_2pct": 0.2383,
        },
        {
            "id": "B", "bar": 1.02, "cv_clear": 0.4545,
            "cycle_cost_minutes_for_3pct": 9.6, "cycles_per_landing_3pct": 2.89,
            "false_accepts_per_100_draws": 3.51, "land_rate_true_3pct": 0.3462,
            "p_pass_true_2pct": 0.5,
        },
    ],
}


def _repo(tmp_path, ballot=BALLOT, cost=COST, with_cost=True):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "benchmarks" / "results" / "gates" / "143007").mkdir(parents=True)
    (repo / "docs" / "BALLOT_GATE.md").write_text(ballot, encoding="utf-8")
    if with_cost:
        (repo / "benchmarks" / "results" / "gates" / "143007" / "ballot_cost.json").write_text(
            json.dumps(cost), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_ballot_evidence(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_the_priced_cells_that_match_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [17, 17, 0]


def test_a_bar_the_evidence_does_not_hold_is_flagged(tmp_path):
    ballot = BALLOT.replace("| **A** | 1.030 |", "| **A** | 1.040 |")
    rep, counts = _scan(_repo(tmp_path, ballot=ballot))
    assert len(rep) == 1
    assert "prices option A at 1.04 for bar" in rep[0]["msg"]
    assert counts == [17, 16, 1]


def test_a_cv_pass_rate_the_evidence_does_not_hold_is_flagged(tmp_path):
    ballot = BALLOT.replace("| **A（现状）** | 45.5% |", "| **A（现状）** | 50.0% |")
    rep, counts = _scan(_repo(tmp_path, ballot=ballot))
    assert len(rep) == 1
    assert "prices option A at 50 for cv_clear" in rep[0]["msg"]
    assert counts == [17, 16, 1]


def test_a_cycle_count_the_evidence_does_not_hold_is_flagged(tmp_path):
    ballot = BALLOT.replace("**4.40 轮**", "**4.10 轮**")
    rep, counts = _scan(_repo(tmp_path, ballot=ballot))
    assert len(rep) == 1
    assert "for cycles_per_landing_3pct" in rep[0]["msg"]
    assert counts == [17, 16, 1]


def test_a_false_accept_rate_the_evidence_does_not_hold_is_flagged(tmp_path):
    ballot = BALLOT.replace("| **0.74** |", "| **0.79** |")
    rep, counts = _scan(_repo(tmp_path, ballot=ballot))
    assert len(rep) == 1
    assert "for false_accepts_per_100_draws" in rep[0]["msg"]
    assert counts == [17, 16, 1]


def test_a_half_point_rounding_is_not_drift(tmp_path):
    ballot = BALLOT.replace("| 45.5% | 22.7% |", "| 45.4% | 22.7% |")
    rep, counts = _scan(_repo(tmp_path, ballot=ballot))
    assert rep == []
    assert counts == [17, 17, 0]


def test_a_prose_cv_rate_the_evidence_does_not_hold_is_flagged(tmp_path):
    ballot = BALLOT.replace("CV 放行率 0.4545", "CV 放行率 0.4000")
    rep, counts = _scan(_repo(tmp_path, ballot=ballot))
    assert len(rep) == 1
    assert "for cv_clear_all_fields" in rep[0]["msg"]
    assert counts == [17, 16, 1]


def test_a_prose_draw_time_the_evidence_does_not_hold_is_flagged(tmp_path):
    ballot = BALLOT.replace("一次 draw 200 s", "一次 draw 180 s")
    rep, counts = _scan(_repo(tmp_path, ballot=ballot))
    assert len(rep) == 1
    assert "for draw_seconds" in rep[0]["msg"]
    assert counts == [17, 16, 1]


def test_a_missing_evidence_file_is_not_a_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, with_cost=False))
    assert rep == []
    assert counts == [0, 0, 0]
