"""The hardware sheet and the environment sheet must name one box."""

import json

from pathlib import Path

from scripts import check_release_state as crs

ROOT = Path(__file__).resolve().parents[1]


def build(tmp_path, hw=None, env=None, hw_ok=True, env_ok=True):
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True)
    hw = {"logical_cpus": 32, "torch_threads": 16} if hw is None else hw
    env = env or {"cpus": {"logical": 32}, "threads": {"torch": 16}}
    if hw_ok:
        (results / "hw.json").write_text(json.dumps(hw), encoding="utf-8")
    if env_ok:
        (results / "env.json").write_text(json.dumps(env), encoding="utf-8")
    return tmp_path


def arm(root):
    return crs._the_two_probe_sheets_describe_the_same_machine_unbound(root)


def test_two_sheets_that_agree_pass(tmp_path):
    assert arm(build(tmp_path)) == []


def test_a_different_core_count_breaks(tmp_path):
    root = build(tmp_path, env={"cpus": {"logical": 16}, "threads": {"torch": 16}})
    assert "different boxes" in " ".join(arm(root))


def test_a_different_thread_count_breaks(tmp_path):
    root = build(tmp_path, env={"cpus": {"logical": 32}, "threads": {"torch": 8}})
    assert "different boxes" in " ".join(arm(root))


def test_threads_over_the_recorded_cores_break(tmp_path):
    root = build(tmp_path, hw={"logical_cpus": 8, "torch_threads": 16},
                 env={"cpus": {"logical": 8}, "threads": {"torch": 16}})
    assert "over the" in " ".join(arm(root))


def test_a_missing_hw_sheet_is_not_judged(tmp_path):
    assert arm(build(tmp_path, hw_ok=False)) == []


def test_a_missing_env_sheet_is_not_judged(tmp_path):
    assert arm(build(tmp_path, env_ok=False)) == []


def test_a_count_one_sheet_does_not_state_is_not_judged(tmp_path):
    root = build(tmp_path, hw={"logical_cpus": 32},
                 env={"cpus": {"logical": 32}, "threads": {}})
    assert arm(root) == []


def test_an_absent_cpus_block_is_not_judged(tmp_path):
    root = build(tmp_path, env={"threads": {"torch": 16}})
    assert arm(root) == []


def test_a_sheet_that_is_not_an_object_is_not_judged(tmp_path):
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True)
    (results / "hw.json").write_text("[]", encoding="utf-8")
    (results / "env.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_sheet_breaks(tmp_path):
    root = build(tmp_path)
    (root / "benchmarks" / "results" / "hw.json").write_text("{not json", encoding="utf-8")
    assert "unreadable" in " ".join(arm(root))


def test_the_arm_is_wired_and_reported():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert ("bad_probe_sheets_agree = "
            "_the_two_probe_sheets_describe_the_same_machine_unbound(root)") in source
    assert "(not bad_probe_sheets_agree," in source


def test_the_published_sheets_describe_one_box():
    assert arm(ROOT) == []
