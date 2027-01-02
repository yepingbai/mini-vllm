"""A trend row's prefill cell must be the ttft its comparison recorded."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._the_trend_row_s_prefill_cell_is_the_ttft_it_names_unbound

HEADER = (
    "| # | run_id | t | d | perf_index | B1 tok/s (base→cand) | B8 tok/s (base→cand) "
    "| prefill ms (base→cand) | acc | why |\n"
    "| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |\n"
)


def _repo(tmp_path, prefill="1409 → 1388", baseline=1409.4, candidate=1388.2,
          raw_trend=None, raw_comparison=None, run="101010"):
    results = tmp_path / "benchmarks" / "results"
    gates = results / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    if raw_comparison is not None:
        (gates / "comparison.json").write_text(raw_comparison, encoding="utf-8")
    else:
        (gates / "comparison.json").write_text(json.dumps({
            "metrics": {"prefill_512": {
                "baseline": {"ttft_p50_ms": baseline},
                "candidate": {"ttft_p50_ms": candidate},
            }},
        }), encoding="utf-8")
    row = f"| 1 | `{run}` | 2027-01-01T00:00:00 | accepted | 1.100 | 5.00 → 5.10 | 78.00 → 79.00 | {prefill} | 12/12 | r |\n"
    (results / "PERF_TREND.md").write_text(
        raw_trend if raw_trend is not None else HEADER + row,
        encoding="utf-8",
    )
    return tmp_path


def test_a_tree_with_no_results_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_tree_with_no_trend_page_is_silent(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "101010"
    gates.mkdir(parents=True)
    assert ARM(tmp_path) == []


def test_a_tree_with_no_gate_directory_is_silent(tmp_path):
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True)
    (results / "PERF_TREND.md").write_text(HEADER, encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_matching_row_is_silent(tmp_path):
    assert ARM(_repo(tmp_path)) == []


def test_a_page_with_no_rows_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_trend=HEADER)) == []


def test_an_unreadable_comparison_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_comparison="{nope")) == []


def test_a_comparison_that_is_not_an_object_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_comparison="[1]")) == []


def test_a_comparison_without_metrics_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_comparison=json.dumps({"run_id": "101010"}))) == []


def test_a_comparison_without_the_prefill_case_is_silent(tmp_path):
    raw = json.dumps({"metrics": {"decode_b8": {}}})
    assert ARM(_repo(tmp_path, raw_comparison=raw)) == []


def test_a_case_that_is_not_an_object_is_silent(tmp_path):
    raw = json.dumps({"metrics": {"prefill_512": [1, 2]}})
    assert ARM(_repo(tmp_path, raw_comparison=raw)) == []


def test_a_missing_baseline_reading_is_silent(tmp_path):
    raw = json.dumps({"metrics": {"prefill_512": {"candidate": {"ttft_p50_ms": 1388.2}}}})
    assert ARM(_repo(tmp_path, raw_comparison=raw)) == []


def test_a_missing_candidate_reading_is_silent(tmp_path):
    raw = json.dumps({"metrics": {"prefill_512": {"baseline": {"ttft_p50_ms": 1409.4}}}})
    assert ARM(_repo(tmp_path, raw_comparison=raw)) == []


def test_a_reading_that_is_not_a_number_is_silent(tmp_path):
    raw = json.dumps({"metrics": {"prefill_512": {
        "baseline": {"ttft_p50_ms": "1409.4"},
        "candidate": {"ttft_p50_ms": 1388.2},
    }}})
    assert ARM(_repo(tmp_path, raw_comparison=raw)) == []


def test_a_cell_with_no_arrow_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, prefill="—")) == []


def test_a_row_for_a_round_with_no_comparison_is_silent(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "101010" / "comparison.json").unlink()
    assert ARM(repo) == []


def test_a_baseline_off_by_a_millisecond_is_one_break(tmp_path):
    assert len(ARM(_repo(tmp_path, prefill="1410 → 1388"))) == 1


def test_a_candidate_off_by_a_millisecond_is_one_break(tmp_path):
    assert len(ARM(_repo(tmp_path, prefill="1409 → 1389"))) == 1


def test_a_last_digit_that_rounds_away_is_not_a_break(tmp_path):
    assert ARM(_repo(tmp_path, prefill="1409 → 1388", baseline=1409.4, candidate=1388.4)) == []


def test_the_finding_names_the_page_the_run_and_the_reading(tmp_path):
    finding = ARM(_repo(tmp_path, prefill="1200 → 1388"))[0]
    assert "benchmarks/results/PERF_TREND.md" in finding
    assert "1200" in finding and "101010" in finding and "comparison.json" in finding
