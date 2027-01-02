"""A summary row's decode rate cannot be larger than the total it is part of."""

import csv
from pathlib import Path

from scripts import check_release_state as crs

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ["scenario", "batch", "out_tok_s", "total_tok_s"]


def write(tmp_path, rows):
    path = tmp_path / "benchmarks" / "results" / "summary.csv"
    path.parent.mkdir(parents=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return tmp_path


def row(decode="500", total="1000", scenario="S1"):
    return {"scenario": scenario, "batch": 1, "out_tok_s": decode, "total_tok_s": total}


def arm(root):
    return crs._summary_decode_rate_never_exceeds_its_total_unbound(root)


def test_a_decode_rate_below_its_total_agrees(tmp_path):
    assert arm(write(tmp_path, [row()])) == []


def test_a_decode_rate_above_its_total_is_a_break(tmp_path):
    bad = arm(write(tmp_path, [row(decode="1200")]))
    assert len(bad) == 1 and "decode rate" in bad[0]


def test_a_row_that_is_all_decode_agrees(tmp_path):
    assert arm(write(tmp_path, [row(decode="1000", total="1000")])) == []


def test_the_message_names_the_row(tmp_path):
    bad = arm(write(tmp_path, [row(decode="1", total="0"), row(decode="1", total="0")]))
    assert len(bad) == 2 and "row 2" in bad[1]


def test_two_rows_are_judged_separately(tmp_path):
    assert arm(write(tmp_path, [row(), row(decode="999", total="1000")])) == []


def test_a_float_pair_agrees(tmp_path):
    assert arm(write(tmp_path, [row(decode="0.25", total="0.5")])) == []


def test_a_rounding_tie_is_not_a_break(tmp_path):
    assert arm(write(tmp_path, [row(decode="1000.0000000001", total="1000")])) == []


def test_an_empty_decode_rate_states_no_reading(tmp_path):
    assert arm(write(tmp_path, [row(decode="")])) == []


def test_an_empty_total_states_no_reading(tmp_path):
    assert arm(write(tmp_path, [row(total="")])) == []


def test_a_word_states_no_reading(tmp_path):
    assert arm(write(tmp_path, [row(decode="n/a")])) == []


def test_a_negative_pair_states_no_reading(tmp_path):
    assert arm(write(tmp_path, [row(decode="-1", total="-2")])) == []


def test_zero_against_zero_agrees(tmp_path):
    assert arm(write(tmp_path, [row(decode="0", total="0")])) == []


def test_a_tree_without_the_summary_agrees(tmp_path):
    assert arm(tmp_path) == []


def test_the_archive_agrees():
    assert arm(ROOT) == []
