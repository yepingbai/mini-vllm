"""A trend row's accuracy cell must be the pair its ledger row counted."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._the_trend_row_s_accuracy_cell_is_the_pair_its_row_counted_unbound

HEADER = (
    "| # | run_id | 时间 | 决策 | perf_index | B1 tok/s (base→cand) | B8 tok/s (base→cand) "
    "| prefill ms (base→cand) | 精度 | 原因 |\n"
    "| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |\n"
)


def _repo(tmp_path, printed="12/12", exact=12, total=12, raw_trend=None, raw_row=None, run="101010"):
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    row = f"| 1 | `{run}` | 2027-01-01T00:00:00 | accepted | 1.100 | 5.00 → 5.10 | 78.00 → 79.00 | — | {printed} | r |\n"
    (results / "PERF_TREND.md").write_text(
        raw_trend if raw_trend is not None else HEADER + row, encoding="utf-8")
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(
        raw_row if raw_row is not None
        else json.dumps({"accuracy": {"exact": exact, "total": total}, "run_id": run}),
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


def test_a_matching_row_is_silent(tmp_path):
    assert ARM(_repo(tmp_path)) == []


def test_a_missing_count_and_a_missing_cell_are_silent(tmp_path):
    assert ARM(_repo(tmp_path, printed="None/None", exact=None, total=None)) == []


def test_a_missing_exact_count_is_spelled_none(tmp_path):
    assert ARM(_repo(tmp_path, printed="None/12", exact=None, total=12)) == []


def test_an_unreadable_row_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_row="{nope")) == []


def test_a_row_that_is_not_an_object_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_row="[1]")) == []


def test_a_row_with_no_accuracy_block_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_row=json.dumps({"run_id": "101010"}))) == []


def test_an_accuracy_block_that_is_not_an_object_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_row=json.dumps({"accuracy": [1]}))) == []


def test_a_count_that_is_not_a_whole_number_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_row=json.dumps({"accuracy": {"exact": "12", "total": 12}}))) == []


def test_a_boolean_count_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_row=json.dumps({"accuracy": {"exact": True, "total": 12}}))) == []


def test_a_missing_ledger_row_is_silent(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "ledger" / "101010.json").unlink()
    assert ARM(repo) == []


def test_an_empty_cell_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, printed="")) == []


def test_a_row_with_too_few_cells_is_silent(tmp_path):
    page = HEADER + "| 1 | `101010` | 2027-01-01T00:00:00 |\n"
    assert ARM(_repo(tmp_path, raw_trend=page)) == []


def test_a_clean_cell_over_a_short_sweep_is_one_break(tmp_path):
    assert len(ARM(_repo(tmp_path, printed="12/12", exact=11, total=12))) == 1


def test_a_short_cell_over_a_clean_sweep_is_one_break(tmp_path):
    assert len(ARM(_repo(tmp_path, printed="11/12", exact=12, total=12))) == 1


def test_two_rounds_each_off_are_two_breaks(tmp_path):
    repo = _repo(tmp_path, printed="01/12")
    line = "| 2 | `111111` | 2027-01-01T00:00:00 | accepted | 1.1 | — | — | — | 12/12 | r |\n"
    with open(repo / "benchmarks" / "results" / "PERF_TREND.md", "a", encoding="utf-8") as handle:
        handle.write(line)
    (repo / "benchmarks" / "ledger" / "111111.json").write_text(
        json.dumps({"accuracy": {"exact": 0, "total": 12}}), encoding="utf-8")
    assert len(ARM(repo)) == 2


def test_the_finding_names_the_page_the_run_and_both_pairs(tmp_path):
    finding = ARM(_repo(tmp_path, printed="11/12", exact=12, total=12))[0]
    assert "benchmarks/results/PERF_TREND.md" in finding
    assert "101010" in finding and "11/12" in finding and "12/12" in finding


def test_a_row_whose_second_cell_is_not_a_run_id_is_silent(tmp_path):
    page = HEADER + "| 1 | 101010 | 2027-01-01T00:00:00 | accepted | 1.1 | — | — | — | 12/12 | r |\n"
    assert ARM(_repo(tmp_path, raw_trend=page)) == []
