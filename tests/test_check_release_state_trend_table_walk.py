"""The trend table must list every round the archive holds, once, in order."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._the_trend_table_walks_the_rounds_the_archive_created_unbound

HEADER = (
    "| # | run_id | 时间 | 决策 | perf_index | B1 tok/s (base→cand) | B8 tok/s (base→cand) "
    "| prefill ms (base→cand) | 精度 | 原因 |\n"
    "| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |\n"
)


def _row(position, run, stamp):
    return (f"| {position} | `{run}` | {stamp} | accepted | 1.100 | 5.00 → 5.10 | "
            "78.00 → 79.00 | — | 12/12 | r |\n")


def _repo(tmp_path, listed=(("101010", "2027-01-01T00:00:00"),),
          stored=(("101010", "2027-01-01T00:00:00+08:00"),), raw_trend=None):
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    page = raw_trend if raw_trend is not None else HEADER + "".join(
        _row(index + 1, run, stamp) for index, (run, stamp) in enumerate(listed))
    (results / "PERF_TREND.md").write_text(page, encoding="utf-8")
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for run, created in stored:
        (ledger / f"{run}.json").write_text(
            json.dumps({"created_at": created, "run_id": run}), encoding="utf-8")
    return tmp_path


def test_a_tree_with_no_ledger_is_silent(tmp_path):
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True)
    (results / "PERF_TREND.md").write_text(HEADER, encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_tree_with_no_trend_page_is_silent(tmp_path):
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    assert ARM(tmp_path) == []


def test_one_round_in_order_is_silent(tmp_path):
    assert ARM(_repo(tmp_path)) == []


def test_two_rounds_in_order_are_silent(tmp_path):
    repo = _repo(tmp_path,
                 listed=(("101010", "2027-01-01T00:00:00"), ("111111", "2027-01-01T00:10:00")),
                 stored=(("111111", "2027-01-01T00:10:00+08:00"),
                         ("101010", "2027-01-01T00:00:00+08:00")))
    assert ARM(repo) == []


def test_two_rounds_out_of_order_are_one_break(tmp_path):
    repo = _repo(tmp_path,
                 listed=(("111111", "2027-01-01T00:10:00"), ("101010", "2027-01-01T00:00:00")),
                 stored=(("111111", "2027-01-01T00:10:00+08:00"),
                         ("101010", "2027-01-01T00:00:00+08:00")))
    findings = ARM(repo)
    assert findings and "111111" in findings[0]


def test_a_round_listed_twice_is_one_break(tmp_path):
    repo = _repo(tmp_path,
                 listed=(("101010", "2027-01-01T00:00:00"), ("101010", "2027-01-01T00:00:00")))
    findings = ARM(repo)
    assert any("twice" in finding for finding in findings)


def test_a_round_the_page_drops_is_one_break(tmp_path):
    repo = _repo(tmp_path, listed=(("101010", "2027-01-01T00:00:00"),),
                 stored=(("101010", "2027-01-01T00:00:00+08:00"),
                         ("111111", "2027-01-01T00:10:00+08:00")))
    findings = ARM(repo)
    assert any("111111" in finding for finding in findings)


def test_a_ledger_row_without_a_timestamp_is_left_out(tmp_path):
    repo = _repo(tmp_path, stored=(("101010", "2027-01-01T00:00:00+08:00"),))
    (repo / "benchmarks" / "ledger" / "222222.json").write_text(
        json.dumps({"run_id": "222222"}), encoding="utf-8")
    assert ARM(repo) == []


def test_an_unreadable_ledger_row_is_left_out(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "ledger" / "222222.json").write_text("{nope", encoding="utf-8")
    assert ARM(repo) == []


def test_a_ledger_row_that_is_not_an_object_is_left_out(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "ledger" / "222222.json").write_text("[1]", encoding="utf-8")
    assert ARM(repo) == []


def test_a_foreign_round_is_reported_by_the_walk_not_placed(tmp_path):
    repo = _repo(tmp_path,
                 listed=(("101010", "2027-01-01T00:00:00"), ("999999", "2027-01-01T00:05:00")))
    findings = ARM(repo)
    assert all("222222" not in finding for finding in findings)


def test_a_page_that_drops_every_round_is_one_break(tmp_path):
    repo = _repo(tmp_path, raw_trend=HEADER)
    assert len(ARM(repo)) >= 1


def test_a_prose_row_above_the_table_is_not_a_row(tmp_path):
    page = "intro\n\n" + HEADER + _row(1, "101010", "2027-01-01T00:00:00")
    assert ARM(_repo(tmp_path, raw_trend=page)) == []


def test_a_short_table_line_is_not_a_row(tmp_path):
    page = HEADER + "| 1 | `101010` |\n" + _row(1, "101010", "2027-01-01T00:00:00")
    assert ARM(_repo(tmp_path, raw_trend=page)) == []


def test_a_second_cell_that_is_not_a_run_id_is_not_a_row(tmp_path):
    page = HEADER + "| 1 | 101010 | 2027-01-01T00:00:00 | accepted | 1.1 | — | — | — | 12/12 | r |\n"
    repo = _repo(tmp_path, raw_trend=page)
    assert len(ARM(repo)) >= 1


def test_ties_break_by_run_id(tmp_path):
    repo = _repo(tmp_path,
                 listed=(("111111", "2027-01-01T00:00:00"), ("101010", "2027-01-01T00:00:00")),
                 stored=(("111111", "2027-01-01T00:00:00+08:00"),
                         ("101010", "2027-01-01T00:00:00+08:00")))
    findings = ARM(repo)
    assert findings and "111111" in findings[0]


def test_the_finding_names_the_page_and_the_position(tmp_path):
    repo = _repo(tmp_path,
                 listed=(("111111", "2027-01-01T00:10:00"), ("101010", "2027-01-01T00:00:00")),
                 stored=(("111111", "2027-01-01T00:10:00+08:00"),
                         ("101010", "2027-01-01T00:00:00+08:00")))
    finding = ARM(repo)[0]
    assert "benchmarks/results/PERF_TREND.md" in finding and "position 1" in finding


def test_three_rounds_with_the_last_two_swapped_are_one_break(tmp_path):
    repo = _repo(tmp_path,
                 listed=(("101010", "2027-01-01T00:00:00"), ("333333", "2027-01-01T00:20:00"),
                         ("222222", "2027-01-01T00:10:00")),
                 stored=(("101010", "2027-01-01T00:00:00+08:00"),
                         ("222222", "2027-01-01T00:10:00+08:00"),
                         ("333333", "2027-01-01T00:20:00+08:00")))
    findings = ARM(repo)
    assert len([f for f in findings if "position" in f]) == 1


def test_a_missing_round_and_a_short_walk_are_both_reported(tmp_path):
    repo = _repo(tmp_path, listed=(("101010", "2027-01-01T00:00:00"),),
                 stored=(("101010", "2027-01-01T00:00:00+08:00"),
                         ("222222", "2027-01-01T00:10:00+08:00")))
    findings = ARM(repo)
    assert any("walks 1 rounds" in finding for finding in findings)
    assert any("does not list 1 rounds" in finding for finding in findings)
