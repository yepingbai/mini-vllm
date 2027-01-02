"""A summary row's req_s must be its own request count over its own wall clock."""

import csv
from pathlib import Path

from scripts import check_release_state as crs

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ["scenario", "batch", "n_requests", "wall_s", "req_s"]


def write(tmp_path, rows):
    path = tmp_path / "benchmarks" / "results" / "summary.csv"
    path.parent.mkdir(parents=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return tmp_path


def row(n=8, wall="4.0", req="2.0", scenario="S1"):
    return {"scenario": scenario, "batch": n, "n_requests": n, "wall_s": wall, "req_s": req}


def arm(root):
    return crs._summary_request_rate_is_its_own_count_over_its_clock_unbound(root)


def test_a_rate_its_own_pair_makes_agrees(tmp_path):
    assert arm(write(tmp_path, [row()])) == []


def test_a_rate_that_is_not_its_own_pair_is_a_break(tmp_path):
    bad = arm(write(tmp_path, [row(8, "4.0", "3.5")]))
    assert len(bad) == 1 and "3.5" in bad[0] and "2.000" in bad[0]


def test_the_rounding_of_the_table_is_tolerated(tmp_path):
    assert arm(write(tmp_path, [row(8, "5.162", "1.55")])) == []


def test_a_wrong_count_moves_the_rate(tmp_path):
    bad = arm(write(tmp_path, [row(16, "4.0", "2.0")]))
    assert len(bad) == 1


def test_each_row_is_judged_against_itself(tmp_path):
    rows = [row(8, "4.0", "2.0", "S1"), row(8, "8.0", "1.0", "S2")]
    assert arm(write(tmp_path, rows)) == []


def test_one_bad_row_among_good_ones_is_reported_once(tmp_path):
    rows = [row(8, "4.0", "2.0", "S1"), row(8, "8.0", "1.0", "S2"), row(4, "2.0", "9.0", "S3")]
    bad = arm(write(tmp_path, rows))
    assert len(bad) == 1 and "row 3" in bad[0]


def test_a_missing_count_is_not_a_reading(tmp_path):
    assert arm(write(tmp_path, [row(8, "4.0", "")])) == []


def test_a_missing_clock_is_not_a_reading(tmp_path):
    assert arm(write(tmp_path, [row(8, "", "2.0")])) == []


def test_a_non_numeric_rate_is_not_a_reading(tmp_path):
    assert arm(write(tmp_path, [row(8, "4.0", "fast")])) == []


def test_a_zero_clock_is_not_judged(tmp_path):
    assert arm(write(tmp_path, [row(8, "0", "2.0")])) == []


def test_a_non_finite_reading_is_not_judged(tmp_path):
    assert arm(write(tmp_path, [row(8, "nan", "2.0")])) == []


def test_a_table_of_headers_only_is_not_a_claim(tmp_path):
    assert arm(write(tmp_path, [])) == []


def test_a_missing_table_is_not_a_claim(tmp_path):
    assert arm(tmp_path) == []


def test_the_committed_table_agrees_with_itself():
    path = ROOT / "benchmarks" / "results" / "summary.csv"
    rows = list(csv.DictReader(path.open(newline="", encoding="utf-8")))
    assert len(rows) >= 3
    assert arm(ROOT) == []
