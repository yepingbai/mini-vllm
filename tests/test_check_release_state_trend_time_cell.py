"""A trend row's time cell must be the created_at its ledger row states."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._the_trend_row_s_time_cell_is_when_the_row_was_created_unbound

HEADER = (
    "| # | run_id | 时间 | 决策 | perf_index | B1 tok/s (base→cand) | B8 tok/s (base→cand) "
    "| prefill ms (base→cand) | 精度 | 原因 |\n"
    "| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |\n"
)


def _repo(tmp_path, printed="2027-01-01T00:00:00",
          created="2027-01-01T00:00:00+08:00", raw_trend=None, raw_row=None, run="101010"):
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    row = f"| 1 | `{run}` | {printed} | accepted | 1.100 | 5.00 → 5.10 | 78.00 → 79.00 | — | 12/12 | r |\n"
    (results / "PERF_TREND.md").write_text(
        raw_trend if raw_trend is not None else HEADER + row, encoding="utf-8")
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(
        raw_row if raw_row is not None else json.dumps({"created_at": created, "run_id": run}),
        encoding="utf-8")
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


def test_a_tree_with_no_rows_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_trend=HEADER)) == []


def test_a_matching_row_is_silent(tmp_path):
    assert ARM(_repo(tmp_path)) == []


def test_the_offset_the_ledger_carries_is_not_a_break(tmp_path):
    assert ARM(_repo(tmp_path, printed="2027-01-01T08:30:00",
                    created="2027-01-01T08:30:00+08:00")) == []


def test_an_unreadable_row_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_row="{nope")) == []


def test_a_row_that_is_not_an_object_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_row="[1]")) == []


def test_a_row_with_no_created_at_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_row=json.dumps({"run_id": "101010"}))) == []


def test_a_blank_created_at_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, created="  ")) == []


def test_a_missing_ledger_row_is_silent(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "ledger" / "101010.json").unlink()
    assert ARM(repo) == []


def test_a_cell_with_no_time_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, printed="—")) == []


def test_a_dashed_cell_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, printed="-")) == []


def test_another_day_is_one_break(tmp_path):
    assert len(ARM(_repo(tmp_path, printed="2026-12-31T00:00:00"))) == 1


def test_another_minute_is_one_break(tmp_path):
    assert len(ARM(_repo(tmp_path, printed="2027-01-01T00:00:01"))) == 1


def test_two_rounds_each_off_are_two_breaks(tmp_path):
    repo = _repo(tmp_path, printed="2026-01-01T00:00:00")
    line = "| 2 | `111111` | 2026-01-02T00:00:00 | accepted | 1.1 | — | — | — | 12/12 | r |\n"
    with open(repo / "benchmarks" / "results" / "PERF_TREND.md", "a", encoding="utf-8") as handle:
        handle.write(line)
    (repo / "benchmarks" / "ledger" / "111111.json").write_text(
        json.dumps({"created_at": "2027-01-01T00:00:00+08:00"}), encoding="utf-8")
    assert len(ARM(repo)) == 2


def test_the_finding_names_the_page_and_the_run(tmp_path):
    finding = ARM(_repo(tmp_path, printed="2026-12-31T00:00:00"))[0]
    assert "benchmarks/results/PERF_TREND.md" in finding and "101010" in finding


def test_the_finding_names_both_times(tmp_path):
    finding = ARM(_repo(tmp_path, printed="2026-12-31T00:00:00"))[0]
    assert "2026-12-31T00:00:00" in finding and "2027-01-01T00:00:00+08:00" in finding


def test_the_finding_names_the_ledger_row(tmp_path):
    finding = ARM(_repo(tmp_path, printed="2026-12-31T00:00:00"))[0]
    assert "benchmarks/ledger/101010.json" in finding


def test_a_row_with_too_few_cells_is_silent(tmp_path):
    page = HEADER + "| 1 | `101010` | 2026-12-31T00:00:00 | accepted |\n"
    assert ARM(_repo(tmp_path, raw_trend=page)) == []
