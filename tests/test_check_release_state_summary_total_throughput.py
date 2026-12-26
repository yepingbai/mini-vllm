"""A summary row's total_tok_s must count the prompt tokens it served too."""

import csv
from pathlib import Path

from scripts import check_release_state as crs

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ["scenario", "batch", "n_requests", "wall_s", "prompt_len", "output_len",
          "out_tok_s", "total_tok_s"]


def write(tmp_path, rows):
    path = tmp_path / "benchmarks" / "results" / "summary.csv"
    path.parent.mkdir(parents=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return tmp_path


def row(n=10, wall="2", prompt=100, output=100, total="1000", scenario="S1"):
    return {"scenario": scenario, "batch": 1, "n_requests": n, "wall_s": wall,
            "prompt_len": prompt, "output_len": output,
            "out_tok_s": "500", "total_tok_s": total}


def arm(root):
    return crs._summary_total_throughput_counts_both_phases_unbound(root)


def test_a_total_that_counts_both_phases_agrees(tmp_path):
    assert arm(write(tmp_path, [row()])) == []


def test_a_total_that_dropped_the_prompts_is_a_break(tmp_path):
    bad = arm(write(tmp_path, [row(total="500")]))
    assert len(bad) == 1 and "total_tok_s" in bad[0]


def test_a_total_that_double_counts_the_outputs_is_a_break(tmp_path):
    bad = arm(write(tmp_path, [row(total="1500")]))
    assert len(bad) == 1


def test_the_message_names_the_row(tmp_path):
    bad = arm(write(tmp_path, [row(total="500"), row(total="500")]))
    assert len(bad) == 2 and "row 2" in bad[1]


def test_a_longer_prompt_raises_the_total(tmp_path):
    assert arm(write(tmp_path, [row(prompt=900, total="5000")])) == []


def test_a_slower_clock_lowers_the_total(tmp_path):
    assert arm(write(tmp_path, [row(wall="20", total="100")])) == []


def test_a_fractional_row_agrees(tmp_path):
    assert arm(write(tmp_path, [row(n="3", wall="1.5", prompt="17", output="33",
                                    total="100")])) == []


def test_a_rounding_difference_is_tolerated(tmp_path):
    assert arm(write(tmp_path, [row(total="1000.2")])) == []


def test_an_empty_total_states_no_reading(tmp_path):
    assert arm(write(tmp_path, [row(total="")])) == []


def test_a_missing_count_states_no_reading(tmp_path):
    assert arm(write(tmp_path, [row(n="")])) == []


def test_a_zero_clock_states_no_reading(tmp_path):
    assert arm(write(tmp_path, [row(wall="0", total="1")])) == []


def test_a_word_in_the_total_states_no_reading(tmp_path):
    assert arm(write(tmp_path, [row(total="n/a")])) == []


def test_a_tree_without_the_summary_agrees(tmp_path):
    assert arm(tmp_path) == []


def test_the_archive_agrees():
    assert arm(ROOT) == []
