"""Tests for the arm that a page's SLO verdict is its own p99 column.

``RESULTS.md`` §11 states an interactive budget in its heading and closes with a
universal negative: no configuration reaches it.  The arm under test reads that
sentence back against the ``itl_p99_ms`` column of every archived trace.
"""

import importlib.util
import json
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py"
ARM = "_slo_verdict_is_the_p99_column_unbound"

PAGE = """# 结果

## 11. SLO 视角（ITL p99 ≤ 50 ms）

- **没有任何配置**达到 ITL p99 ≤ 50 ms——纯 CPU 下的交互体验上限就到这里。

## 12. 瓶颈定位
"""


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state_slo_verdict", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def arm(root) -> list[str]:
    return getattr(_module(), ARM)(Path(root))


def _page(root, text=PAGE):
    page = Path(root) / "benchmarks" / "results" / "RESULTS.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(text, encoding="utf-8")
    return page


def _summary(**overrides):
    entry = {"type": "summary", "scenario": "S1", "itl_p99_ms": 60.0}
    entry.update(overrides)
    return entry


def _raw(root, name, summary):
    directory = Path(root) / "benchmarks" / "results" / "raw"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(json.dumps(summary) + "\n", encoding="utf-8")
    return directory


def test_an_archive_with_no_page_is_left_alone(tmp_path):
    assert arm(tmp_path) == []


def test_a_page_with_no_slo_section_is_left_alone(tmp_path):
    _page(tmp_path, "# 结果\n\n## 5. 批大小扫描\n\n| 批 |\n|---|\n")
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(itl_p99_ms=10.0))
    assert arm(tmp_path) == []


def test_a_heading_without_a_budget_is_left_alone(tmp_path):
    _page(tmp_path, "# 结果\n\n## 11. SLO 视角\n\n- 没有任何配置**达到 ITL p99 ≤ 50 ms。\n")
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(itl_p99_ms=10.0))
    assert arm(tmp_path) == []


def test_a_section_without_a_verdict_is_left_alone(tmp_path):
    _page(tmp_path, "# 结果\n\n## 11. SLO 视角（ITL p99 ≤ 50 ms）\n\n见上表。\n")
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(itl_p99_ms=10.0))
    assert arm(tmp_path) == []


def test_a_verdict_the_column_supports_is_left_alone(tmp_path):
    _page(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(itl_p99_ms=58.79))
    assert arm(tmp_path) == []


def test_a_configuration_that_meets_the_budget_is_named(tmp_path):
    _page(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(itl_p99_ms=49.5))
    messages = arm(tmp_path)
    assert len(messages) == 1
    assert "S1_B1_L128_out32_T16_r0.jsonl" in messages[0]
    assert "49.5 ms" in messages[0]
    assert "no configuration meets ITL p99 <= 50 ms" in messages[0]


def test_a_configuration_exactly_on_the_budget_is_named(tmp_path):
    _page(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(itl_p99_ms=50.0))
    assert len(arm(tmp_path)) == 1


def test_every_configuration_under_the_budget_is_named(tmp_path):
    _page(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(itl_p99_ms=40.0))
    _raw(tmp_path, "S1_B1_L128_out32_T16_r1.jsonl", _summary(itl_p99_ms=45.0))
    _raw(tmp_path, "S3_B1_L512_out32_T16_r0.jsonl", _summary(itl_p99_ms=70.0))
    assert len(arm(tmp_path)) == 2


def test_the_budget_must_be_the_one_the_heading_states(tmp_path):
    _page(
        tmp_path,
        "# 结果\n\n## 11. SLO 视角（ITL p99 ≤ 50 ms）\n\n"
        "- **没有任何配置**达到 ITL p99 ≤ 30 ms。\n",
    )
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(itl_p99_ms=60.0))
    messages = arm(tmp_path)
    assert len(messages) == 1
    assert "50 ms in its heading" in messages[0]
    assert "30 ms" in messages[0]


def test_a_restated_budget_still_scans_against_the_heading(tmp_path):
    _page(
        tmp_path,
        "# 结果\n\n## 11. SLO 视角（ITL p99 ≤ 50 ms）\n\n"
        "- **没有任何配置**达到 ITL p99 ≤ 30 ms。\n",
    )
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(itl_p99_ms=40.0))
    messages = arm(tmp_path)
    assert len(messages) == 2
    assert "no configuration meets ITL p99 <= 50 ms" in messages[1]
    assert "40.0 ms" in messages[1]


def test_a_trace_with_no_p99_is_skipped(tmp_path):
    _page(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(itl_p99_ms=None))
    assert arm(tmp_path) == []


def test_a_boolean_p99_is_skipped(tmp_path):
    _page(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(itl_p99_ms=True))
    assert arm(tmp_path) == []


def test_a_trace_without_a_summary_record_is_skipped(tmp_path):
    _page(tmp_path)
    directory = _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(itl_p99_ms=70.0))
    (directory / "S1_B1_L128_out32_T16_r1.jsonl").write_text('{"type": "request"}\n', encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unparsable_line_does_not_stop_the_file(tmp_path):
    _page(tmp_path)
    directory = _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(itl_p99_ms=70.0))
    (directory / "S1_B1_L128_out32_T16_r1.jsonl").write_text(
        "{not json\n" + json.dumps(_summary(itl_p99_ms=30.0)) + "\n", encoding="utf-8"
    )
    assert len(arm(tmp_path)) == 1


def test_a_verdict_after_the_next_section_is_not_read(tmp_path):
    _page(
        tmp_path,
        "# 结果\n\n## 11. SLO 视角（ITL p99 ≤ 50 ms）\n\n见上表。\n\n"
        "## 12. 瓶颈定位\n\n- 没有任何配置**达到 ITL p99 ≤ 50 ms。\n",
    )
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(itl_p99_ms=10.0))
    assert arm(tmp_path) == []


def test_an_archive_with_no_raw_directory_is_left_alone(tmp_path):
    _page(tmp_path)
    assert arm(tmp_path) == []


def test_a_verdict_that_meets_its_column_is_left_alone_among_many(tmp_path):
    _page(tmp_path)
    for index in range(6):
        _raw(tmp_path, "S1_B%d_L128_out32_T16_r0.jsonl" % (index + 1), _summary(itl_p99_ms=60.0 + index))
    assert arm(tmp_path) == []


def test_the_checked_in_page_keeps_its_verdict(tmp_path):
    assert arm(MODULE_PATH.parents[1]) == []


def test_the_check_is_wired_into_the_problem_list(tmp_path):
    text = MODULE_PATH.read_text(encoding="utf-8")
    wiring = (
        "    bad_slo_verdict_is_the_p99_column = "
        "_slo_verdict_is_the_p99_column_unbound(root)"
    )
    assert text.count(wiring) == 1
    message = (
        "        (not bad_slo_verdict_is_the_p99_column,\n"
        "         \"a published SLO verdict is not the archive's own p99 column: \"\n"
        "         + \"; \".join(bad_slo_verdict_is_the_p99_column)),"
    )
    assert text.count(message) == 1
