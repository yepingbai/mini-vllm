"""Tests for the arm that holds RESULTS.md's stage breakdown to the step records."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_results_page_stage_breakdown_is_the_steps_it_summed_unbound"

TABLE = [
    "| 阶段 | prefill 占比 | decode 占比 | prefill 耗时 | decode 耗时 |",
    "| --- | --- | --- | --- | --- |",
    "| 调度 schedule | 1.0% | 3.1% | 1 ms | 3 ms |",
    "| 前向 forward | 98.0% | 95.8% | 98 ms | 92 ms |",
    "| 后处理 postprocess | 1.0% | 1.0% | 1 ms | 1 ms |",
    "| **合计（1 / 2 步）** | 100.0% | 100.0% | 100 ms | 96 ms |",
]

STEPS = [
    {"type": "steps", "steps": [
        {"schedule_ms": 1.0, "forward_ms": 98.0, "postprocess_ms": 1.0, "is_prefill": True},
        {"schedule_ms": 1.5, "forward_ms": 46.0, "postprocess_ms": 0.5, "is_prefill": False},
        {"schedule_ms": 1.5, "forward_ms": 46.0, "postprocess_ms": 0.5, "is_prefill": False},
    ]},
]


def _module():
    spec = importlib.util.spec_from_file_location(
        "release_state_under_test", ROOT / "scripts" / "check_release_state.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _page(table: list[str] | None = None, heading: str = "## 10. 分层耗时（S10）") -> str:
    body = TABLE if table is None else table
    return "\n".join([
        "# 结果", "", "## 9. 别的东西", "", "prose", "",
        heading, "", "数据来自 raw/ 全部 run 的 steps", "", *body, "",
        "## 11. SLO 视角", "", "prose", "",
    ])


def _root(tmp_path: Path, page: str | None = None,
          raw: dict | None = None, drop_raw: bool = False) -> Path:
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    (results / "RESULTS.md").write_text(page if page is not None else _page(), encoding="utf-8")
    if not drop_raw:
        raw_dir = results / "raw"
        raw_dir.mkdir(exist_ok=True)
        files = {"S2_B1_r0.jsonl": STEPS} if raw is None else raw
        for name, records in files.items():
            (raw_dir / name).write_text(
                "".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
    return tmp_path


def _swap(table: list[str], old: str, new: str) -> list[str]:
    return [line.replace(old, new) for line in table]


def test_consistent_breakdown_passes(arm, tmp_path):
    assert arm(_root(tmp_path)) == []


def test_prefill_stage_milliseconds_are_the_steps(arm, tmp_path):
    bad = arm(_root(tmp_path, page=_page(_swap(TABLE, "| 1 ms | 3 ms |", "| 9 ms | 3 ms |"))))
    assert len(bad) == 1 and "prefill 调度" in bad[0] and "ms" in bad[0]


def test_stage_share_is_the_share_of_its_column(arm, tmp_path):
    bad = arm(_root(tmp_path, page=_page(_swap(TABLE, "| 98.0% | 95.8% |", "| 90.0% | 95.8% |"))))
    assert len(bad) == 1 and "prefill 前向" in bad[0] and "%" in bad[0]


def test_footer_prefill_total_is_the_sum_of_the_stages(arm, tmp_path):
    bad = arm(_root(tmp_path, page=_page(_swap(TABLE, "| 100 ms | 96 ms |", "| 101 ms | 96 ms |"))))
    assert len(bad) == 1 and "合计" in bad[0] and "prefill" in bad[0]


def test_footer_decode_total_is_the_sum_of_the_stages(arm, tmp_path):
    bad = arm(_root(tmp_path, page=_page(_swap(TABLE, "| 100 ms | 96 ms |", "| 100 ms | 99 ms |"))))
    assert len(bad) == 1 and "合计" in bad[0] and "decode" in bad[0]


def test_footer_prefill_step_count_is_the_prefill_steps(arm, tmp_path):
    bad = arm(_root(tmp_path, page=_page(_swap(TABLE, "（1 / 2 步）", "（2 / 2 步）"))))
    assert len(bad) == 1 and "prefill" in bad[0] and "步数" in bad[0]


def test_footer_decode_step_count_is_the_decode_steps(arm, tmp_path):
    bad = arm(_root(tmp_path, page=_page(_swap(TABLE, "（1 / 2 步）", "（1 / 3 步）"))))
    assert len(bad) == 1 and "decode" in bad[0] and "步数" in bad[0]


def test_every_raw_trace_is_summed(arm, tmp_path):
    second = [{"type": "steps", "steps": [
        {"schedule_ms": 1.0, "forward_ms": 46.0, "postprocess_ms": 0.5, "is_prefill": False},
    ]}]
    raw = {"S2_B1_r0.jsonl": STEPS, "S2_B1_r1.jsonl": second}
    bad = arm(_root(tmp_path, raw=raw))
    assert bad and any("decode 前向" in message for message in bad)


def test_summary_lines_are_not_steps(arm, tmp_path):
    records = [{"type": "summary", "wall_s": 4.8, "out_tok_s": 52.81}, *STEPS]
    assert arm(_root(tmp_path, raw={"S2_B1_r0.jsonl": records})) == []


def test_page_without_the_section_is_not_judged(arm, tmp_path):
    page = _page().split("## 10.", 1)[0] + "## 11. SLO 视角\n\nprose\n"
    assert arm(_root(tmp_path, page=page)) == []


def test_page_without_the_breakdown_word_is_not_judged(arm, tmp_path):
    assert arm(_root(tmp_path, page=_page(heading="## 10. 别的一张表"))) == []


def test_archive_without_raw_directory_is_not_judged(arm, tmp_path):
    assert arm(_root(tmp_path, drop_raw=True)) == []


def test_archive_without_steps_is_not_judged(arm, tmp_path):
    raw = {"S2_B1_r0.jsonl": [{"type": "summary", "wall_s": 4.8}]}
    assert arm(_root(tmp_path, raw=raw)) == []


def test_cell_without_a_number_is_a_break(arm, tmp_path):
    bad = arm(_root(tmp_path, page=_page(_swap(TABLE, "| 1 ms | 3 ms |", "| — | 3 ms |"))))
    assert len(bad) == 1 and "states no number" in bad[0]


def test_stage_row_the_page_omits_is_not_judged(arm, tmp_path):
    table = [line for line in TABLE if "后处理" not in line]
    assert arm(_root(tmp_path, page=_page(table))) == []


def test_the_real_archive_still_passes(arm):
    assert arm(ROOT) == []


def test_the_arm_is_wired_into_the_checker():
    text = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    call = ("    bad_results_page_stage_breakdown = "
            "_results_page_stage_breakdown_is_the_steps_it_summed_unbound(root)\n")
    assert call in text
    assert "a results page decomposes a run into stages its own steps do not: " in text
