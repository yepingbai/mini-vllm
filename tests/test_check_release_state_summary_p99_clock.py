"""A summary row's p99 end-to-end latency cannot outlast the clock it ran in."""

import csv
from pathlib import Path

from scripts import check_release_state as crs

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ["scenario", "batch", "wall_s", "e2e_p50_ms", "e2e_p99_ms"]


def write(tmp_path, rows):
    path = tmp_path / "benchmarks" / "results" / "summary.csv"
    path.parent.mkdir(parents=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return tmp_path


def row(wall="10", p50="1000", p99="9000", scenario="S1"):
    return {"scenario": scenario, "batch": 1, "wall_s": wall,
            "e2e_p50_ms": p50, "e2e_p99_ms": p99}


def arm(root):
    return crs._summary_p99_fits_inside_the_clock_it_ran_in_unbound(root)


def test_a_tail_inside_the_clock_agrees(tmp_path):
    assert arm(write(tmp_path, [row()])) == []


def test_a_tail_beyond_the_clock_is_a_break(tmp_path):
    bad = arm(write(tmp_path, [row(p99="10002")]))
    assert len(bad) == 1 and "p99" in bad[0]


def test_a_tail_equal_to_the_clock_agrees(tmp_path):
    assert arm(write(tmp_path, [row(p99="10000")])) == []


def test_the_millisecond_rounding_is_tolerated(tmp_path):
    assert arm(write(tmp_path, [row(p99="10000.5")])) == []


def test_a_millisecond_and_a_half_beyond_is_a_break(tmp_path):
    bad = arm(write(tmp_path, [row(p99="10001.5")]))
    assert len(bad) == 1


def test_the_message_names_the_row(tmp_path):
    bad = arm(write(tmp_path, [row(p99="20000"), row(p99="20000")]))
    assert len(bad) == 2 and "row 2" in bad[1]


def test_two_rows_are_judged_separately(tmp_path):
    assert arm(write(tmp_path, [row(), row(wall="5", p99="4900")])) == []


def test_a_fractional_clock_agrees(tmp_path):
    assert arm(write(tmp_path, [row(wall="0.5", p99="400")])) == []


def test_an_empty_tail_states_no_reading(tmp_path):
    assert arm(write(tmp_path, [row(p99="")])) == []


def test_an_empty_clock_states_no_reading(tmp_path):
    assert arm(write(tmp_path, [row(wall="")])) == []


def test_a_word_in_the_tail_states_no_reading(tmp_path):
    assert arm(write(tmp_path, [row(p99="n/a")])) == []


def test_a_zero_clock_states_no_reading(tmp_path):
    assert arm(write(tmp_path, [row(wall="0", p99="5")])) == []


def test_a_tree_without_the_summary_agrees(tmp_path):
    assert arm(tmp_path) == []


def test_the_archive_agrees():
    assert arm(ROOT) == []
