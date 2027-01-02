"""The day the trend summary prints is the day its round was created."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._the_trend_summary_s_date_is_the_day_its_round_ran_unbound

BULLET = "- 最新 B1：**15.94 tok/s**；B8：**78.76 tok/s**；prefill512 TTFT：**902 ms**（最后一条 accepted：`{run}` · {day}）\n"


def _repo(tmp_path, run="033005", day="2026-12-03", created="2026-12-03T03:37:06+0800",
          bullet=True, row=True):
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    page = "# mini-vllm CPU 性能变化曲线\n\n## 摘要\n\n"
    if bullet:
        page += BULLET.format(run=run, day=day)
    (results / "PERF_TREND.md").write_text(page, encoding="utf-8")
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    if row:
        (ledger / f"{run}.json").write_text(
            json.dumps({"created_at": created, "run_id": run}), encoding="utf-8")
    return tmp_path


def test_a_tree_without_the_page_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_tree_without_the_ledger_is_silent(tmp_path):
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True)
    (results / "PERF_TREND.md").write_text(BULLET.format(run="033005", day="2026-12-03"),
                                           encoding="utf-8")
    assert ARM(tmp_path) == []


def test_the_day_its_round_ran_is_silent(tmp_path):
    assert ARM(_repo(tmp_path)) == []


def test_a_stale_day_is_one_break(tmp_path):
    findings = ARM(_repo(tmp_path, day="2026-12-04"))
    assert len(findings) == 1


def test_the_break_names_the_page_the_day_and_the_row(tmp_path):
    finding = ARM(_repo(tmp_path, day="2026-12-04"))[0]
    assert "benchmarks/results/PERF_TREND.md" in finding
    assert "2026-12-04" in finding and "2026-12-03T03:37:06+0800" in finding


def test_the_rebuild_day_is_one_break(tmp_path):
    findings = ARM(_repo(tmp_path, created="2027-01-02T01:40:00+0800"))
    assert findings and "2026-12-03" in findings[0]


def test_another_years_day_is_one_break(tmp_path):
    assert len(ARM(_repo(tmp_path, day="2025-12-03"))) == 1


def test_a_round_with_no_ledger_row_is_one_break(tmp_path):
    findings = ARM(_repo(tmp_path, row=False))
    assert findings and "no ledger row" in findings[0]


def test_a_bullet_with_no_run_is_silent(tmp_path):
    page = "- 最新 B1：**15.94 tok/s**；B8：**78.76 tok/s**\n"
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "PERF_TREND.md").write_text(page, encoding="utf-8")
    assert ARM(repo) == []


def test_a_bullet_with_no_day_is_silent(tmp_path):
    page = "- 最新 B1：**15.94 tok/s**（最后一条 accepted：`033005`）\n"
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "PERF_TREND.md").write_text(page, encoding="utf-8")
    assert ARM(repo) == []


def test_a_row_without_a_timestamp_is_silent(tmp_path):
    repo = _repo(tmp_path, created=None)
    assert ARM(repo) == []


def test_a_row_with_a_short_timestamp_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, created="2026-12")) == []


def test_a_row_that_is_not_an_object_is_silent(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "ledger" / "033005.json").write_text("[1]", encoding="utf-8")
    assert ARM(repo) == []


def test_an_unreadable_ledger_row_is_silent(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "ledger" / "033005.json").write_text("{nope", encoding="utf-8")
    assert ARM(repo) == []


def test_an_unreadable_page_is_silent(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "PERF_TREND.md").write_text("", encoding="utf-8")
    assert ARM(repo) == []


def test_the_day_is_read_off_a_different_round(tmp_path):
    assert ARM(_repo(tmp_path, run="101010", day="2027-01-01",
                     created="2027-01-01T09:00:00+08:00")) == []


def test_a_day_one_month_off_is_one_break(tmp_path):
    assert len(ARM(_repo(tmp_path, day="2026-11-03"))) == 1


def test_a_day_one_character_off_is_one_break(tmp_path):
    assert len(ARM(_repo(tmp_path, day="2026-12-13"))) == 1


def test_the_arm_is_wired_into_the_reader(tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_the_trend_summary_s_date_is_the_day_its_round_ran_unbound(root)" in source
    assert "bad_the_trend_summary_s_date_is_the_day_its_round_ran" in source
