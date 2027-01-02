"""The trend table's first cell must number its rows from one, without gaps."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._the_trend_table_numbers_its_rows_from_one_without_gaps_unbound

HEADER = (
    "| # | run_id | 时间 | 决策 | perf_index | B1 tok/s (base→cand) | B8 tok/s (base→cand) "
    "| prefill ms (base→cand) | 精度 | 原因 |\n"
    "| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |\n"
)


def _row(stated, run):
    return (f"| {stated} | `{run}` | 2027-01-01T00:00:00 | accepted | 1.100 | "
            "5.00 → 5.10 | 78.00 → 79.00 | — | 12/12 | r |\n")


def _repo(tmp_path, numbers=(1,), raw_trend=None):
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    if raw_trend is None:
        rows = "".join(_row(number, f"10{index:04d}") for index, number in enumerate(numbers))
        page = HEADER + rows
    else:
        page = raw_trend
    (results / "PERF_TREND.md").write_text(page, encoding="utf-8")
    return tmp_path


def test_a_tree_without_the_page_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_page_with_only_a_header_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_trend=HEADER)) == []


def test_one_row_numbered_one_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, numbers=(1,))) == []


def test_three_rows_numbered_in_order_are_silent(tmp_path):
    assert ARM(_repo(tmp_path, numbers=(1, 2, 3))) == []


def test_twenty_rows_numbered_in_order_are_silent(tmp_path):
    assert ARM(_repo(tmp_path, numbers=tuple(range(1, 21)))) == []


def test_a_first_row_numbered_two_is_one_break(tmp_path):
    findings = ARM(_repo(tmp_path, numbers=(2,)))
    assert len(findings) == 1 and "position" not in findings[0]


def test_a_first_row_numbered_zero_is_one_break(tmp_path):
    findings = ARM(_repo(tmp_path, numbers=(0,)))
    assert len(findings) == 1


def test_a_skipped_number_is_one_break(tmp_path):
    findings = ARM(_repo(tmp_path, numbers=(1, 3)))
    assert len(findings) == 1


def test_a_repeated_number_is_one_break(tmp_path):
    findings = ARM(_repo(tmp_path, numbers=(1, 1)))
    assert len(findings) == 1


def test_the_finding_names_the_page_and_the_position(tmp_path):
    finding = ARM(_repo(tmp_path, numbers=(1, 3)))[0]
    assert "benchmarks/results/PERF_TREND.md" in finding and "2-th row 3" in finding


def test_a_row_that_prints_no_number_is_one_break(tmp_path):
    page = HEADER + _row("—", "101010")
    findings = ARM(_repo(tmp_path, raw_trend=page))
    assert findings and "row 1" in findings[0]


def test_a_bold_number_is_read_as_the_number(tmp_path):
    page = HEADER + _row("**7**", "101010")
    findings = ARM(_repo(tmp_path, raw_trend=page))
    assert findings and "7" in findings[0]


def test_a_prose_line_above_the_table_is_not_a_row(tmp_path):
    page = "intro\n\n" + HEADER + _row(1, "101010")
    assert ARM(_repo(tmp_path, raw_trend=page)) == []


def test_a_short_table_line_is_not_a_row(tmp_path):
    page = HEADER + "| 1 | `101010` |\n" + _row(1, "101010")
    assert ARM(_repo(tmp_path, raw_trend=page)) == []


def test_a_second_cell_that_is_not_a_run_id_is_not_a_row(tmp_path):
    page = HEADER + "| 9 | 101010 | x | accepted | 1.1 | — | — | — | 12/12 | r |\n"
    assert ARM(_repo(tmp_path, raw_trend=page)) == []


def test_the_separator_row_is_not_a_row(tmp_path):
    assert ARM(_repo(tmp_path, numbers=(1, 2))) == []


def test_every_break_names_the_page(tmp_path):
    findings = ARM(_repo(tmp_path, numbers=(1, 1, 2, 5)))
    assert len(findings) >= 2
    assert all("benchmarks/results/PERF_TREND.md" in finding for finding in findings)


def test_a_restart_halfway_down_is_two_breaks(tmp_path):
    findings = ARM(_repo(tmp_path, numbers=(1, 2, 3, 1, 2)))
    assert len(findings) == 2


def test_the_arm_is_wired_into_the_reader(tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_the_trend_table_numbers_its_rows_from_one_without_gaps_unbound(root)" in source
    assert "bad_the_trend_table_numbers_its_rows_from_one_without_gaps" in source
