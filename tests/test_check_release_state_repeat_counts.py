"""Seventeen cases for the repeat-count arm.

The number of runs the raw archive holds for a point has to be the number
of repeats the results page states for that point, and the page's core
number has to be the reps the environment probe declares.
"""

import importlib.util
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "check_release_state.py"

ARM = "repeat_counts_are_the_runs_the_archive_holds"

PAGE = """# mini-vllm CPU 压测结果

- 每点重复次数见 `env.json` 的 `extra.reps`（core 档 2 次，取中位数）；S6/S7 是 1 次。
"""

CORE_CONFIGS = ("S1_B1_L128_out32_T16", "S2_B4_L128_out32_T16", "S3_B1_L512_out32_T16")
S6_CONFIGS = ("S6on_B4_L512_out32_T16", "S6off_B4_L512_out32_T16")


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _arm(root):
    return getattr(_module(), "_" + ARM + "_unbound")(root)


def _root(tmp_path, page=PAGE, reps=2, runs=None):
    root = tmp_path / "repo"
    results = root / "benchmarks" / "results"
    results.mkdir(parents=True)
    if page is not None:
        (results / "RESULTS.md").write_text(page, encoding="utf-8")
    if reps is not None:
        (results / "env.json").write_text(
            json.dumps({"extra": {"reps": reps}}), encoding="utf-8"
        )
    if runs is None:
        runs = {name: [0, 1] for name in CORE_CONFIGS}
        runs.update({name: [0] for name in S6_CONFIGS})
    if runs is not False:
        raw = results / "raw"
        raw.mkdir()
        for stem, indices in runs.items():
            for index in indices:
                (raw / ("%s_r%d.jsonl" % (stem, index))).write_text("{}\n", encoding="utf-8")
    return root


def _fails(tmp_path, **kwargs):
    return _arm(_root(tmp_path, **kwargs))


def test_the_real_archive_still_passes():
    _arm(ROOT) == []


def test_the_arm_is_wired_into_the_problem_list():
    source = MODULE_PATH.read_text(encoding="utf-8")
    assert ("    bad_repeat_counts_are_the_runs_the_archive_holds = _" + ARM + "_unbound(root)\n") in source
    assert (
        '         "a repeat count is not the run of repeats the archive holds: "\n'
        "         + \"; \".join(bad_repeat_counts_are_the_runs_the_archive_holds)),\n"
    ) in source


def test_a_page_without_the_core_sentence_is_named(tmp_path):
    page = PAGE.replace("core 档 2 次，", "")
    assert _fails(tmp_path, page=page) == [
        "a results page no longer states how often a core point is repeated"
    ]


def test_a_page_without_the_exception_sentence_is_named(tmp_path):
    page = PAGE.replace("；S6/S7 是 1 次", "")
    assert _fails(tmp_path, page=page) == [
        "a results page no longer states how often the S6/S7 points are repeated"
    ]


def test_a_missing_page_is_left_alone(tmp_path):
    assert _fails(tmp_path, page=None) == []


def test_a_missing_probe_is_left_alone(tmp_path):
    assert _fails(tmp_path, reps=None) == []


def test_a_probe_without_reps_is_named(tmp_path):
    root = _root(tmp_path, reps=None)
    (root / "benchmarks" / "results" / "env.json").write_text(
        json.dumps({"extra": {}}), encoding="utf-8"
    )
    assert _arm(root) == [
        "the environment probe states no repeat count for the core tier"
    ]


def test_a_probe_with_a_boolean_rep_count_is_named(tmp_path):
    assert _fails(tmp_path, reps=True) == [
        "the environment probe states its repeat count as something other than a whole number"
    ]


def test_a_page_that_disagrees_with_the_probe_is_named(tmp_path):
    page = PAGE.replace("core 档 2 次", "core 档 3 次")
    problems = _fails(tmp_path, page=page)
    assert len(problems) == 1, problems
    assert problems[0].startswith("a results page says a core point is repeated 3 times")


def test_a_missing_archive_is_left_alone(tmp_path):
    assert _fails(tmp_path, runs=False) == []


def test_an_extra_run_is_named(tmp_path):
    runs = {name: [0, 1, 2] for name in CORE_CONFIGS}
    runs.update({name: [0] for name in S6_CONFIGS})
    problems = _fails(tmp_path, runs=runs)
    assert len(problems) == 3, problems
    assert problems[0] == (
        "the archive holds 3 runs of S1_B1_L128_out32_T16 but the report says that point is repeated 2 times"
    )


def test_a_missing_run_is_named(tmp_path):
    runs = {name: [0, 1] for name in CORE_CONFIGS}
    runs["S2_B4_L128_out32_T16"] = [0]
    runs.update({name: [0] for name in S6_CONFIGS})
    problems = _fails(tmp_path, runs=runs)
    assert problems == [
        "the archive holds 1 runs of S2_B4_L128_out32_T16 but the report says that point is repeated 2 times"
    ]


def test_a_repeated_s6_point_is_named(tmp_path):
    runs = {name: [0, 1] for name in CORE_CONFIGS}
    runs.update({name: [0] for name in S6_CONFIGS})
    runs["S6on_B4_L512_out32_T16"] = [0, 1]
    problems = _fails(tmp_path, runs=runs)
    assert problems == [
        "the archive holds 2 runs of S6on_B4_L512_out32_T16 but the report says that point is repeated 1 times"
    ]


def test_a_gap_in_the_run_numbering_is_named(tmp_path):
    runs = {name: [0, 1] for name in CORE_CONFIGS}
    runs["S3_B1_L512_out32_T16"] = [0, 2]
    runs.update({name: [0] for name in S6_CONFIGS})
    problems = _fails(tmp_path, runs=runs)
    assert problems == [
        "the runs of S3_B1_L512_out32_T16 are numbered r0, r2, which is not the run of repeats it claims"
    ]


def test_a_scenario_without_a_stated_count_is_left_alone(tmp_path):
    runs = {name: [0, 1] for name in CORE_CONFIGS}
    runs.update({name: [0] for name in S6_CONFIGS})
    runs["S8_B8_L512_out32_T16"] = [0]
    assert _fails(tmp_path, runs=runs) == []


def test_a_run_without_a_repeat_suffix_is_left_alone(tmp_path):
    runs = {name: [0, 1] for name in CORE_CONFIGS}
    runs.update({name: [0] for name in S6_CONFIGS})
    root = _root(tmp_path, runs=runs)
    (root / "benchmarks" / "results" / "raw" / "S9_C1.jsonl").write_text("{}\n", encoding="utf-8")
    assert _arm(root) == []


def test_an_archive_with_no_stated_point_is_named(tmp_path):
    root = _root(tmp_path, runs={"S8_B8_L512_out32_T16": [0], "S9_C1.jsonl": []})
    assert _arm(root) == [
        "the archive holds no run of a point whose repeat count the page states"
    ]
