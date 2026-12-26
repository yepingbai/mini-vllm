"""A summary row's p99 latency can never sit below its own p50."""

import csv
from pathlib import Path

from scripts import check_release_state as crs

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ["scenario", "batch", "ttft_p50_ms", "ttft_p99_ms", "itl_p50_ms", "itl_p99_ms",
          "e2e_p50_ms", "e2e_p99_ms"]


def write(tmp_path, rows):
    path = tmp_path / "benchmarks" / "results" / "summary.csv"
    path.parent.mkdir(parents=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return tmp_path


def row(ttft=("100", "200"), itl=("10", "20"), e2e=("300", "400"), scenario="S1"):
    return {"scenario": scenario, "batch": 1,
            "ttft_p50_ms": ttft[0], "ttft_p99_ms": ttft[1],
            "itl_p50_ms": itl[0], "itl_p99_ms": itl[1],
            "e2e_p50_ms": e2e[0], "e2e_p99_ms": e2e[1]}


def arm(root):
    return crs._summary_percentiles_never_cross_unbound(root)


def test_a_tail_above_the_median_agrees(tmp_path):
    assert arm(write(tmp_path, [row()])) == []


def test_a_tail_below_the_median_of_the_first_token_is_a_break(tmp_path):
    bad = arm(write(tmp_path, [row(ttft=("200", "100"))]))
    assert len(bad) == 1 and "ttft" in bad[0]


def test_a_tail_below_the_median_of_the_inter_token_latency_is_a_break(tmp_path):
    bad = arm(write(tmp_path, [row(itl=("20", "19"))]))
    assert len(bad) == 1 and "itl" in bad[0]


def test_a_tail_below_the_median_of_the_end_to_end_time_is_a_break(tmp_path):
    bad = arm(write(tmp_path, [row(e2e=("400", "399"))]))
    assert len(bad) == 1 and "e2e" in bad[0]


def test_all_three_columns_equal_agree(tmp_path):
    assert arm(write(tmp_path, [row(("5", "5"), ("5", "5"), ("5", "5"))])) == []


def test_a_float_tie_is_not_a_crossing(tmp_path):
    assert arm(write(tmp_path, [row(ttft=("100.0", "99.9999999995"))])) == []


def test_one_row_can_break_one_column_and_one_break(tmp_path):
    bad = arm(write(tmp_path, [row(ttft=("200", "100"))]))
    assert len(bad) == 1


def test_each_row_is_judged_against_itself(tmp_path):
    rows = [row(ttft=("100", "200"), scenario="S1"), row(ttft=("300", "350"), scenario="S2")]
    assert arm(write(tmp_path, rows)) == []


def test_a_missing_tail_leaves_the_pair_unjudged(tmp_path):
    assert arm(write(tmp_path, [row(ttft=("100", ""))])) == []


def test_a_missing_median_leaves_the_pair_unjudged(tmp_path):
    assert arm(write(tmp_path, [row(itl=("", "20"))])) == []


def test_a_non_numeric_reading_leaves_the_pair_unjudged(tmp_path):
    assert arm(write(tmp_path, [row(e2e=("300", "slow"))])) == []


def test_a_non_finite_reading_leaves_the_pair_unjudged(tmp_path):
    assert arm(write(tmp_path, [row(e2e=("nan", "400"))])) == []


def test_a_missing_table_is_not_a_claim(tmp_path):
    assert arm(tmp_path) == []


def test_the_committed_table_keeps_its_tails_above_its_medians():
    path = ROOT / "benchmarks" / "results" / "summary.csv"
    rows = list(csv.DictReader(path.open(newline="", encoding="utf-8")))
    assert len(rows) >= 3
    assert arm(ROOT) == []
