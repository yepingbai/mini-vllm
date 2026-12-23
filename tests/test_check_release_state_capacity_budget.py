"""Tests for the arm that a page's pool size is the config it multiplies.

``RESULTS.md`` §7 argues its capacity curve by multiplying the key-value pool out
of ``num_kvcache_blocks`` and ``block_size``, then compares that product to a
batch times a prompt length.  The arm under test reads those numbers back against
the run's own ``env.json`` and against each other.
"""

import importlib.util
import json
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py"
ARM = "_capacity_budget_is_the_config_it_multiplies_unbound"

SECTION = """# 结果

## 7. S8 容量上限

| 并发 | TTFT p50 (ms) |
| --- | --- |
| 8 | 9,689.61 |

- KV 池在**并发 8** 就被打满（`kv_usage_peak` = 1.0）。
- 本次固定 `num_kvcache_blocks=128` × `block_size=32` = **4096 token** 的池子，而 B=8 × L_in=512 就要 4096 token。
"""


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state_capacity_budget", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def arm(root) -> list[str]:
    return getattr(_module(), ARM)(Path(root))


def _page(root, text=SECTION):
    page = Path(root) / "benchmarks" / "results" / "RESULTS.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(text, encoding="utf-8")
    return page


def _env(root, **kvcache):
    entry = {"kvcache": {"block_size": 32, "num_blocks": 128, "tokens_capacity": 4096}}
    entry["kvcache"].update(kvcache)
    if not kvcache:
        entry["kvcache"] = {"block_size": 32, "num_blocks": 128, "tokens_capacity": 4096}
    probe = Path(root) / "benchmarks" / "results" / "env.json"
    probe.parent.mkdir(parents=True, exist_ok=True)
    probe.write_text(json.dumps({"extra": entry}), encoding="utf-8")
    return probe


def test_an_archive_with_no_page_is_left_alone(tmp_path):
    assert arm(tmp_path) == []


def test_a_page_with_no_env_is_left_alone(tmp_path):
    _page(tmp_path)
    assert arm(tmp_path) == []


def test_a_page_with_no_capacity_section_is_left_alone(tmp_path):
    _page(tmp_path, "# 结果\n\n## 4. S1 线程数扫描\n\n| 线程 |\n|---|\n")
    _env(tmp_path)
    assert arm(tmp_path) == []


def test_a_section_without_the_arithmetic_is_left_alone(tmp_path):
    _page(tmp_path, "# 结果\n\n## 7. S8 容量上限\n\n| 并发 |\n|---|\n| 8 |\n")
    _env(tmp_path)
    assert arm(tmp_path) == []


def test_a_pool_the_config_supports_is_left_alone(tmp_path):
    _page(tmp_path)
    _env(tmp_path)
    assert arm(tmp_path) == []


def test_a_pool_of_another_block_count_is_named(tmp_path):
    _page(tmp_path, SECTION.replace("num_kvcache_blocks=128", "num_kvcache_blocks=256"))
    _env(tmp_path)
    messages = arm(tmp_path)
    assert len(messages) == 2
    assert "num_kvcache_blocks=256" in messages[0]
    assert "num_blocks=128" in messages[0]


def test_a_pool_of_another_block_size_is_named(tmp_path):
    _page(tmp_path, SECTION.replace("block_size=32", "block_size=16"))
    _env(tmp_path)
    messages = arm(tmp_path)
    assert sum("block_size=16" in message for message in messages) == 1


def test_a_product_that_is_not_the_product_is_named(tmp_path):
    _page(tmp_path)
    _env(tmp_path, tokens_capacity=8192)
    messages = arm(tmp_path)
    assert len(messages) == 1
    assert "256-token" not in messages[0]


def test_a_stated_pool_the_product_contradicts_is_named(tmp_path):
    _page(tmp_path, SECTION.replace("**4096 token**", "**8192 token**"))
    _env(tmp_path)
    messages = arm(tmp_path)
    assert len(messages) == 3
    assert "into 8192 tokens" in messages[0]
    assert "4096-token capacity" in messages[1]


def test_a_capacity_the_run_did_not_file_is_named(tmp_path):
    _page(tmp_path)
    _env(tmp_path, tokens_capacity=2048)
    messages = arm(tmp_path)
    assert len(messages) == 1
    assert "2048-token capacity" in messages[0]


def test_a_batch_times_prompt_that_is_not_the_product_is_named(tmp_path):
    _page(tmp_path, SECTION.replace("B=8 × L_in=512", "B=8 × L_in=256"))
    _env(tmp_path)
    messages = arm(tmp_path)
    assert len(messages) == 1
    assert "B=8 x L_in=256 needs 4096 tokens" in messages[0]
    assert "that product is 2048" in messages[0]


def test_a_fill_that_does_not_fill_the_pool_is_named(tmp_path):
    _page(tmp_path, SECTION.replace("= **4096 token**", "= **8192 token**").replace(
        "B=8 × L_in=512 就要 4096 token", "B=8 × L_in=512 就要 4096 token"
    ))
    _env(tmp_path, tokens_capacity=8192)
    messages = arm(tmp_path)
    assert len(messages) == 2
    assert "does not fill the pool" in messages[1]


def test_a_section_with_only_the_fixed_pool_is_checked(tmp_path):
    page = SECTION.split("- KV 池在")[0] + "- 本次固定 `num_kvcache_blocks=128` × `block_size=32` = **4096 token** 的池子。\n"
    _page(tmp_path, page)
    _env(tmp_path)
    assert arm(tmp_path) == []


def test_a_section_with_only_the_fill_is_checked(tmp_path):
    _page(tmp_path, "# 结果\n\n## 7. S8 容量上限\n\n- 而 B=8 × L_in=512 就要 4096 token。\n")
    _env(tmp_path)
    assert arm(tmp_path) == []


def test_commas_in_the_stated_counts_are_read(tmp_path):
    _page(tmp_path, SECTION.replace("= **4096 token**", "= **4,096 token**").replace(
        "就要 4096 token", "就要 4,096 token"
    ))
    _env(tmp_path)
    assert arm(tmp_path) == []


def test_an_env_without_a_kvcache_record_skips_the_config_checks(tmp_path):
    _page(
        tmp_path,
        "# 结果\n\n## 7. S8 容量上限\n\n"
        "- 本次固定 `num_kvcache_blocks=128` × `block_size=32` = **8192 token** 的池子。\n",
    )
    probe = Path(tmp_path) / "benchmarks" / "results" / "env.json"
    probe.parent.mkdir(parents=True, exist_ok=True)
    probe.write_text(json.dumps({"extra": {}}), encoding="utf-8")
    messages = arm(tmp_path)
    assert len(messages) == 1
    assert "into 8192 tokens" in messages[0]


def test_an_unparsable_env_does_not_raise(tmp_path):
    _page(tmp_path)
    probe = Path(tmp_path) / "benchmarks" / "results" / "env.json"
    probe.parent.mkdir(parents=True, exist_ok=True)
    probe.write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_checked_in_page_keeps_its_budget(tmp_path):
    assert arm(MODULE_PATH.parents[1]) == []


def test_the_check_is_wired_into_the_problem_list(tmp_path):
    text = MODULE_PATH.read_text(encoding="utf-8")
    wiring = (
        "    bad_capacity_budget_is_its_config = "
        "_capacity_budget_is_the_config_it_multiplies_unbound(root)"
    )
    assert text.count(wiring) == 1
    message = (
        "        (not bad_capacity_budget_is_its_config,\n"
        '         "a published capacity budget is not the config it multiplies: "\n'
        "         + \"; \".join(bad_capacity_budget_is_its_config)),"
    )
    assert text.count(message) == 1
