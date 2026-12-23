"""Seventeen cases for the superlative-versus-column arm.

A page that tells a reader "use 16 threads, it is the fastest" is making a
selection over the table above it; the arm reads that pick back against the
column, so the count and the number must both still be that column's extremum.
"""

import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "check_release_state.py"

ARM = "superlatives_are_the_extremum_they_name"

PAGE = """# 结果

## 4. S1 线程数扫描

| 线程 | 批 | TTFT p50 (ms) | ITL p50 (ms) | 输出 tok/s | CPU 利用率 |
| --- | --- | --- | --- | --- | --- |
| 8 | 1 | 376.19 | 62.37 | 13.77 | 0.29 |
| 8 | 8 | 1,934.88 | 104.09 | 49.59 | 0.34 |
| 16 | 1 | 331.07 | 59.38 | 14.68 | 0.5 |
| 16 | 8 | 2,302.27 | 83.98 | 51.84 | 0.5 |
| 32 | 1 | 3,443.48 | 450.63 | 2.15 | 0.97 |
| 32 | 8 | 2,387.28 | 114.74 | 34.34 | 0.98 |

- B=1：最优线程数 **16**（14.7 tok/s）
- B=8：最优线程数 **16**（51.8 tok/s）

## 5. 其它表

| 线程 | 批 | TTFT | ITL | 输出 tok/s | CPU |
| --- | --- | --- | --- | --- | --- |
| 4 | 1 | 1.0 | 2.0 | 99.9 | 0.1 |
"""


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _arm(root):
    return getattr(_module(), "_" + ARM + "_unbound")(root)


def _root(tmp_path, page=PAGE):
    root = tmp_path / "repo"
    (root / "benchmarks" / "results").mkdir(parents=True, exist_ok=True)
    if page is not None:
        (root / "benchmarks" / "results" / "RESULTS.md").write_text(page, encoding="utf-8")
    return root


def _swap(text, old, new):
    assert text.count(old) == 1, (old, text.count(old))
    return text.replace(old, new)


def test_the_real_archive_still_passes():
    assert _arm(ROOT) == []


def test_the_arm_is_wired_into_the_problem_list():
    source = MODULE_PATH.read_text(encoding="utf-8")
    assert ("    bad_superlatives_are_the_extremum = _" + ARM + "_unbound(root)\n") in source
    assert (
        '         "a superlative is not the extremum it names: "\n'
        "         + \"; \".join(bad_superlatives_are_the_extremum)),\n"
    ) in source


def test_a_missing_page_is_left_alone(tmp_path):
    assert _arm(_root(tmp_path, page=None)) == []


def test_a_page_without_the_thread_scan_is_left_alone(tmp_path):
    page = "\n".join(
        line for line in PAGE.splitlines() if "线程数扫描" not in line
    ).replace("## 4. S1", "## 4. 别的")
    assert _arm(_root(tmp_path, page=page)) == []


def test_a_scan_without_a_table_is_left_alone(tmp_path):
    page = PAGE.replace("| 8 | 1 | 376.19 | 62.37 | 13.77 | 0.29 |\n", "")
    for row in (
        "| 8 | 8 | 1,934.88 | 104.09 | 49.59 | 0.34 |\n",
        "| 16 | 1 | 331.07 | 59.38 | 14.68 | 0.5 |\n",
        "| 16 | 8 | 2,302.27 | 83.98 | 51.84 | 0.5 |\n",
        "| 32 | 1 | 3,443.48 | 450.63 | 2.15 | 0.97 |\n",
        "| 32 | 8 | 2,387.28 | 114.74 | 34.34 | 0.98 |\n",
    ):
        page = page.replace(row, "")
    assert _arm(_root(tmp_path, page=page)) == []


def test_a_scan_without_a_pick_is_left_alone(tmp_path):
    page = PAGE.replace("- B=1：最优线程数 **16**（14.7 tok/s）\n", "").replace(
        "- B=8：最优线程数 **16**（51.8 tok/s）\n", ""
    )
    assert _arm(_root(tmp_path, page=page)) == []


def test_a_wrong_thread_pick_is_named(tmp_path):
    page = _swap(PAGE, "B=1：最优线程数 **16**（14.7 tok/s）", "B=1：最优线程数 **8**（14.7 tok/s）")
    assert _arm(_root(tmp_path, page=page)) == [
        "a results page names thread count 8 as the best for B=1, but the scan puts its best at 14.68 tok/s on 16",
        "a results page states 14.7 tok/s at the best thread count for B=1, but that row reads 13.77",
    ]


def test_a_thread_count_the_scan_never_measures_is_named(tmp_path):
    page = _swap(PAGE, "B=1：最优线程数 **16**（14.7 tok/s）", "B=1：最优线程数 **64**（14.7 tok/s）")
    assert _arm(_root(tmp_path, page=page)) == [
        "a results page names thread count 64 as the best for B=1, but its scan never measures 64 threads"
    ]


def test_a_batch_the_scan_has_no_row_for_is_named(tmp_path):
    page = _swap(PAGE, "\n## 5. 其它表", "- B=16：最优线程数 **16**（99.9 tok/s）\n\n## 5. 其它表")
    assert _arm(_root(tmp_path, page=page)) == [
        "a results page names a best thread count for B=16 but its thread scan holds no row for that batch"
    ]


def test_a_stated_throughput_that_is_not_that_row_is_named(tmp_path):
    page = _swap(PAGE, "（14.7 tok/s）", "（14.6 tok/s）")
    assert _arm(_root(tmp_path, page=page)) == [
        "a results page states 14.6 tok/s at the best thread count for B=1, but that row reads 14.68"
    ]


def test_a_stated_throughput_within_the_printed_precision_is_left_alone(tmp_path):
    page = _swap(PAGE, "（14.7 tok/s）", "（14.65 tok/s）")
    assert _arm(_root(tmp_path, page=page)) == []


def test_a_second_pick_is_read_as_its_own_statement(tmp_path):
    page = _swap(PAGE, "（51.8 tok/s）", "（51.9 tok/s）")
    assert _arm(_root(tmp_path, page=page)) == [
        "a results page states 51.9 tok/s at the best thread count for B=8, but that row reads 51.84"
    ]


def test_only_the_wrong_pick_is_reported(tmp_path):
    page = _swap(PAGE, "B=1：最优线程数 **16**（14.7 tok/s）", "B=1：最优线程数 **8**（13.8 tok/s）")
    problems = _arm(_root(tmp_path, page=page))
    assert problems == [
        "a results page names thread count 8 as the best for B=1, but the scan puts its best at 14.68 tok/s on 16"
    ]


def test_a_tie_at_the_top_accepts_either_winner(tmp_path):
    page = _swap(PAGE, "| 32 | 1 | 3,443.48 | 450.63 | 2.15 | 0.97 |", "| 32 | 1 | 3,443.48 | 450.63 | 14.68 | 0.97 |")
    assert _arm(_root(tmp_path, page=page)) == []


def test_a_table_that_moves_the_best_elsewhere_is_named(tmp_path):
    page = _swap(PAGE, "| 16 | 1 | 331.07 | 59.38 | 14.68 | 0.5 |", "| 16 | 1 | 331.07 | 59.38 | 10.00 | 0.5 |")
    problems = _arm(_root(tmp_path, page=page))
    assert problems == [
        "a results page names thread count 16 as the best for B=1, but the scan puts its best at 13.77 tok/s on 8",
        "a results page states 14.7 tok/s at the best thread count for B=1, but that row reads 10.00",
    ]


def test_a_table_outside_the_scan_is_not_read_as_the_scan(tmp_path):
    page = _swap(PAGE, "| 4 | 1 | 1.0 | 2.0 | 99.9 | 0.1 |", "| 4 | 1 | 1.0 | 2.0 | 999.9 | 0.1 |")
    assert _arm(_root(tmp_path, page=page)) == []


def test_a_pick_outside_the_scan_is_left_alone(tmp_path):
    page = PAGE.replace(
        "- B=8：最优线程数 **16**（51.8 tok/s）\n",
        "- B=8：最优线程数 **16**（51.8 tok/s）\n\n## 6. 附录\n\n- B=1：最优线程数 **8**（1.0 tok/s）\n",
    )
    assert _arm(_root(tmp_path, page=page)) == []
