"""Tests for the arm that holds the results page's headline to the archive."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_results_page_headline_is_the_row_it_names_unbound"

COLUMNS = ["scenario", "threads", "batch", "prompt_len", "output_len",
           "ttft_p50_ms", "itl_p50_ms", "out_tok_s", "total_tok_s"]

DECODE = {"scenario": "S2", "threads": 16, "batch": 8, "prompt_len": 128,
          "output_len": 32, "ttft_p50_ms": 2133.365, "itl_p50_ms": 89.57,
          "out_tok_s": 52.033, "total_tok_s": 260.163}
SHORT = {"scenario": "S3", "threads": 16, "batch": 1, "prompt_len": 128,
         "output_len": 32, "ttft_p50_ms": 362.12, "itl_p50_ms": 56.365,
         "out_tok_s": 15.116, "total_tok_s": 75.579}
LONG = dict(SHORT, prompt_len=2048, ttft_p50_ms=4462.74, itl_p50_ms=107.125,
            out_tok_s=4.073, total_tok_s=264.766)

BULLETS = [
    "- **decode 吞吐上限（实测）**：`52.0 tok/s`（S2 / B=8 / L_in=128 / T=16）",
    "- **单流实测 vs roofline**：`15.1` / `28.1 tok/s`，达到 **54%**",
    "- **单流 ITL p50**：`56.37 ms`（S3 / L=128 / 16 线程，每 token 最快）",
    "- **前缀缓存收益**：共享前缀的 TTFT `4,241` → `490 ms`（8.7×），KV 峰值 0.53 → 0.18",
    "- **最长 prompt 的 TTFT**：L_in=2048 → `4,462.7 ms`",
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


def _root(tmp_path: Path, bullets: list[str] | None = None,
          rows: list[dict] | None = None) -> Path:
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    table = rows if rows is not None else [dict(DECODE), dict(SHORT), dict(LONG)]
    with (results / "summary.csv").open("w", encoding="utf-8", newline="") as handle:
        handle.write(",".join(COLUMNS) + "\n")
        for row in table:
            handle.write(",".join(str(row.get(name, "")) for name in COLUMNS) + "\n")
    body = bullets if bullets is not None else list(BULLETS)
    page = ["# 结果", "", "## 1. 结论摘要", "", *body, "", "## 2. 环境与复现", ""]
    (results / "RESULTS.md").write_text("\n".join(page) + "\n", encoding="utf-8")
    return tmp_path


def test_consistent_headline_passes(arm, tmp_path):
    assert arm(_root(tmp_path)) == []


def test_decode_ceiling_is_the_batch_row(arm, tmp_path):
    bullets = ["- **decode 吞吐上限（实测）**：`55.0 tok/s`（S2 / B=8 / L_in=128 / T=16）"]
    bad = arm(_root(tmp_path, bullets))
    assert len(bad) == 1 and "decode 吞吐上限" in bad[0] and "out_tok_s" in bad[0]


def test_single_stream_latency_is_the_short_prompt_row(arm, tmp_path):
    bullets = ["- **单流 ITL p50**：`57.37 ms`（S3 / L=128 / 16 线程）"]
    bad = arm(_root(tmp_path, bullets))
    assert len(bad) == 1 and "itl_p50_ms" in bad[0]


def test_longest_prompt_ttft_is_the_long_row(arm, tmp_path):
    bullets = ["- **最长 prompt 的 TTFT**：L_in=2048 → `4,662.7 ms`"]
    bad = arm(_root(tmp_path, bullets))
    assert len(bad) == 1 and "ttft_p50_ms" in bad[0]


def test_half_ulp_difference_is_not_drift(arm, tmp_path):
    bullets = ["- **decode 吞吐上限（实测）**：`52.03 tok/s`（S2 / B=8）"]
    assert arm(_root(tmp_path, bullets)) == []


def test_thousands_separator_round_trips(arm, tmp_path):
    bullets = ["- **最长 prompt 的 TTFT**：L_in=2048 → `4,462.74 ms`"]
    assert arm(_root(tmp_path, bullets)) == []


def test_beyond_the_printed_precision_is_drift(arm, tmp_path):
    bullets = ["- **最长 prompt 的 TTFT**：L_in=2048 → `4,462.8 ms`"]
    bad = arm(_root(tmp_path, bullets))
    assert len(bad) == 1 and "4,462.8" in bad[0]


def test_percentage_is_the_ratio_of_its_operands(arm, tmp_path):
    assert arm(_root(tmp_path, ["- **单流实测 vs roofline**：`15.1` / `28.1 tok/s`，达到 **54%**"])) == []


def test_percentage_that_its_operands_do_not_give_is_drift(arm, tmp_path):
    bullets = ["- **单流实测 vs roofline**：`15.1` / `28.1 tok/s`，达到 **72%**"]
    bad = arm(_root(tmp_path, bullets))
    assert len(bad) == 1 and "72%" in bad[0]


def test_multiple_is_the_ratio_of_its_operands(arm, tmp_path):
    bullets = ["- **前缀缓存收益**：TTFT `4,241` → `490 ms`（8.7×）"]
    assert arm(_root(tmp_path, bullets)) == []


def test_multiple_that_its_operands_do_not_give_is_drift(arm, tmp_path):
    bullets = ["- **前缀缓存收益**：TTFT `4,241` → `490 ms`（3.1×）"]
    bad = arm(_root(tmp_path, bullets))
    assert len(bad) == 1 and "3.1x" in bad[0]


def test_missing_page_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "results" / "RESULTS.md").unlink()
    assert arm(root) == []


def test_missing_archive_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "results" / "summary.csv").unlink()
    assert arm(root) == []


def test_configuration_the_archive_does_not_hold_is_skipped(arm, tmp_path):
    bad = arm(_root(tmp_path, ["- **decode 吞吐上限（实测）**：`99.9 tok/s`"], rows=[dict(SHORT)]))
    assert bad == []


def test_zero_denominator_is_skipped(arm, tmp_path):
    bullets = ["- **decode 吞吐上限（实测）**：`52.0` / `0.0 tok/s`，达到 **80%**"]
    assert arm(_root(tmp_path, bullets)) == []


def test_wiring_names_the_arm_and_its_message():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert ("    bad_results_page_headline_is_the_row_it_names = "
            "_results_page_headline_is_the_row_it_names_unbound(root)\n") in source
    assert ("        (not bad_results_page_headline_is_the_row_it_names,\n"
            "         \"a results page's headline quotes a number its own archive does not hold: \"\n"
            "         + \"; \".join(bad_results_page_headline_is_the_row_it_names)),\n") in source


def test_archive_itself_passes(arm):
    assert arm(ROOT) == []
