"""Seventeen cases for the protocol-versus-recorded-parameters arm.

The report defers its 口径 to BENCHMARK.md, so the repeat counts and the
cache-off requirement that document states have to be the parameters the run
wrote into env.json -- otherwise the page cites a protocol nobody ran.
"""

import importlib.util
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "check_release_state.py"

ARM = "protocol_is_the_parameters_the_run_recorded"

DOC = """# 压测方法

## 6. 测量协议

1. **预热**：每个场景先跑 1~2 个完整请求丢弃。
2. **重复**：每场景 `R` 次重复，报中位数。
   实测：`core` 档用 `R=2`，`full` 档用 `R=3`。
   相关场景（S5/S6/S7）用 `R=1`，因为它们比较的是比值。
   所以前缀缓存必须关，否则第 2 次重复只 prefill 缓存未命中的那部分。
"""

ENV = {
    "tier": "core",
    "extra": {
        "tier": "core",
        "reps": 2,
        "enable_prefix_caching": False,
        "scenarios": ["S0", "S1", "S2", "S3"],
    },
}


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _arm(root):
    return getattr(_module(), "_" + ARM + "_unbound")(root)


def _root(tmp_path, doc=DOC, env=ENV):
    root = tmp_path / "repo"
    (root / "benchmarks" / "results").mkdir(parents=True, exist_ok=True)
    if doc is not None:
        (root / "benchmarks" / "BENCHMARK.md").write_text(doc, encoding="utf-8")
    if env is not None:
        (root / "benchmarks" / "results" / "env.json").write_text(
            json.dumps(env), encoding="utf-8"
        )
    return root


def _swap(text, old, new):
    assert text.count(old) == 1, (old, text.count(old))
    return text.replace(old, new)


def _env(**keyword):
    env = json.loads(json.dumps(ENV))
    env["extra"].update(keyword)
    return env


def test_the_real_archive_still_passes():
    assert _arm(ROOT) == []


def test_the_arm_is_wired_into_the_problem_list():
    source = MODULE_PATH.read_text(encoding="utf-8")
    assert ("    bad_protocol_is_the_run_parameters = _" + ARM + "_unbound(root)\n") in source
    assert (
        '         "the measurement protocol is not the parameters the run recorded: "\n'
        "         + \"; \".join(bad_protocol_is_the_run_parameters)),\n"
    ) in source


def test_a_missing_document_is_left_alone(tmp_path):
    assert _arm(_root(tmp_path, doc=None)) == []


def test_a_missing_environment_is_left_alone(tmp_path):
    assert _arm(_root(tmp_path, env=None)) == []


def test_a_document_without_its_protocol_is_left_alone(tmp_path):
    doc = _swap(DOC, "1. **预热**", "1. 别的小节")
    assert _arm(_root(tmp_path, doc=doc)) == []


def test_a_document_without_the_core_count_is_named(tmp_path):
    doc = _swap(DOC, "`core` 档用 `R=2`，", "")
    assert _arm(_root(tmp_path, doc=doc)) == [
        "a protocol document no longer states its repeat count for the core tier",
        "a protocol document states repeat counts for full but the run recorded tier 'core'",
    ]


def test_a_document_without_the_full_count_is_named(tmp_path):
    doc = _swap(DOC, "`full` 档用 `R=3`", "`full` 档用 `R`")
    assert _arm(_root(tmp_path, doc=doc)) == [
        "a protocol document no longer states its repeat count for the full tier"
    ]


def test_a_repeat_count_the_run_did_not_use_is_named(tmp_path):
    assert _arm(_root(tmp_path, env=_env(reps=3))) == [
        "a protocol document promises R=2 for core but the run recorded reps=3"
    ]


def test_a_tier_the_document_never_names_is_named(tmp_path):
    assert _arm(_root(tmp_path, env=_env(tier="nightly"))) == [
        "a protocol document states repeat counts for core, full but the run recorded tier 'nightly'"
    ]


def test_a_run_with_the_cache_on_is_named(tmp_path):
    assert _arm(_root(tmp_path, env=_env(enable_prefix_caching=True))) == [
        "a protocol document requires the prefix cache off for repeated measurement, "
        "but the run that recorded reps=2 records enable_prefix_caching=true"
    ]


def test_a_run_that_never_records_the_cache_flag_is_named(tmp_path):
    env = _env()
    env["extra"].pop("enable_prefix_caching")
    assert _arm(_root(tmp_path, env=env)) == [
        "a protocol document requires the prefix cache off for repeated measurement, "
        "but the run records no enable_prefix_caching flag"
    ]


def test_a_single_repeat_run_may_record_any_cache_state(tmp_path):
    env = _env(reps=1, enable_prefix_caching=True)
    doc = _swap(DOC, "`core` 档用 `R=2`", "`core` 档用 `R=1`")
    assert _arm(_root(tmp_path, doc=doc, env=env)) == []


def test_a_document_that_drops_the_cache_requirement_is_left_alone(tmp_path):
    doc = _swap(DOC, "   所以前缀缓存必须关，否则第 2 次重复只 prefill 缓存未命中的那部分。\n", "")
    assert _arm(_root(tmp_path, doc=doc, env=_env(enable_prefix_caching=True))) == []


def test_another_tier_is_read_against_its_own_count(tmp_path):
    env = _env(tier="full", reps=3)
    assert _arm(_root(tmp_path, env=env)) == []


def test_another_tier_with_the_wrong_count_is_named(tmp_path):
    env = _env(tier="full", reps=2)
    assert _arm(_root(tmp_path, env=env)) == [
        "a protocol document promises R=3 for full but the run recorded reps=2"
    ]


def test_a_run_that_records_no_reps_is_left_alone(tmp_path):
    env = _env()
    env["extra"].pop("reps")
    assert _arm(_root(tmp_path, env=env)) == []


def test_a_document_that_keeps_its_core_count_is_read_even_when_the_full_one_moves(tmp_path):
    doc = _swap(DOC, "`full` 档用 `R=3`", "`full` 档用 `R=4`")
    assert _arm(_root(tmp_path, doc=doc)) == []
