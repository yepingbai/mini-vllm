"""Seventeen cases for the published-standard-versus-gate arm.

Every number the release standard publishes for a gate has to be the number
the gate code reads, because a reader who trusts the page and a run that
trips the gate must be talking about the same threshold.
"""

import importlib.util
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "check_release_state.py"

ARM = "published_standard_is_the_gate_it_enforces"

PAGE = """# 发布标准

| 门 | 名称 | 判据 | 证据 |
| --- | --- | --- | --- |
| G2 | Accuracy | golden 12/12 exact；无 NaN | `accuracy.json` |
| G3 | Performance | 同轮成对 `perf_index ≥ 1.03`；B1/B8 ≥0.98×；prefill ≤1.0526×（`1/0.95`） | `comparison.json` |
"""

CODE = '''CASES = ("decode_b8", "decode_b1", "prefill_512")
CASE_FLOORS = {"decode_b1": 0.98, "decode_b8": 0.98, "prefill_512": 0.95}


def main():
    parser.add_argument("--min-perf-index", type=float, default=1.03)
'''

GOLDEN = {
    "accuracy_cases": [{"id": "acc-%02d" % index} for index in range(1, 13)],
    "perf_cases": {"decode_b8": {}, "decode_b1": {}, "prefill_512": {}},
}


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _arm(root):
    return getattr(_module(), "_" + ARM + "_unbound")(root)


def _root(tmp_path, page=PAGE, code=CODE, golden=GOLDEN):
    root = tmp_path / "repo"
    for part in ("docs", "scripts", "benchmarks/golden"):
        (root / part).mkdir(parents=True, exist_ok=True)
    if page is not None:
        (root / "docs" / "RELEASE_STANDARD.md").write_text(page, encoding="utf-8")
    if code is not None:
        (root / "scripts" / "run_gate.py").write_text(code, encoding="utf-8")
    if golden is not None:
        (root / "benchmarks" / "golden" / "golden.json").write_text(
            json.dumps(golden), encoding="utf-8"
        )
    return root


def _fails(tmp_path, **kwargs):
    return _arm(_root(tmp_path, **kwargs))


def test_the_real_archive_still_passes():
    _arm(ROOT) == []


def test_the_arm_is_wired_into_the_problem_list():
    source = MODULE_PATH.read_text(encoding="utf-8")
    assert ("    bad_published_standard_is_the_gate = _" + ARM + "_unbound(root)\n") in source
    assert (
        '         "a published standard is not the gate it enforces: "\n'
        "         + \"; \".join(bad_published_standard_is_the_gate)),\n"
    ) in source


def test_a_missing_page_is_left_alone(tmp_path):
    assert _fails(tmp_path, page=None) == []


def test_a_missing_gate_is_left_alone(tmp_path):
    assert _fails(tmp_path, code=None) == []


def test_a_standard_without_a_performance_row_is_named(tmp_path):
    page = "\n".join(line for line in PAGE.splitlines() if not line.startswith("| G3 |"))
    assert _fails(tmp_path, page=page) == [
        "a published standard no longer states its performance gate"
    ]


def test_a_standard_without_an_accuracy_row_is_named(tmp_path):
    page = "\n".join(line for line in PAGE.splitlines() if not line.startswith("| G2 |"))
    assert _fails(tmp_path, page=page) == [
        "a published standard no longer states its accuracy gate"
    ]


def test_a_gate_without_a_default_floor_is_named(tmp_path):
    code = CODE.replace(', type=float, default=1.03', ', type=float')
    assert _fails(tmp_path, code=code) == [
        "the gate no longer declares the performance index it enforces by default"
    ]


def test_a_gate_without_the_case_floors_is_named(tmp_path):
    page = PAGE.replace("B1/B8 ≥0.98×；", "").replace("prefill ≤1.0526×（`1/0.95`）", "")
    code = CODE.replace('CASE_FLOORS = {"decode_b1": 0.98, "decode_b8": 0.98, "prefill_512": 0.95}', "")
    problems = _fails(tmp_path, page=page, code=code)
    assert "the gate no longer declares the per-case floors it enforces" in problems


def test_an_inflated_performance_floor_is_named(tmp_path):
    page = PAGE.replace("perf_index ≥ 1.03", "perf_index ≥ 1.04")
    assert _fails(tmp_path, page=page) == [
        "a published standard promises perf_index >= 1.04 but the gate enforces 1.03"
    ]


def test_a_relaxed_case_floor_is_named(tmp_path):
    page = PAGE.replace("B1/B8 ≥0.98×", "B1/B8 ≥0.97×")
    problems = _fails(tmp_path, page=page)
    assert len(problems) == 2, problems
    assert problems[0] == (
        "a published standard promises B1/B8 >= 0.97x but the gate enforces 0.98 for decode_b1"
    )
    assert problems[1].startswith("a published standard promises B1/B8 >= 0.97x")


def test_a_loosened_prefill_multiple_is_named(tmp_path):
    page = PAGE.replace("prefill ≤1.0526×", "prefill ≤1.05×")
    assert _fails(tmp_path, page=page) == [
        "a published standard promises prefill <= 1.05x but the gate's floor of 0.95 allows 1.0526"
    ]


def test_a_different_prefill_floor_is_named(tmp_path):
    page = PAGE.replace("`1/0.95`", "`1/0.96`")
    assert _fails(tmp_path, page=page) == [
        "a published standard states a prefill floor of 1/0.96 but the gate enforces 0.95"
    ]


def test_a_golden_count_the_archive_does_not_hold_is_named(tmp_path):
    page = PAGE.replace("golden 12/12", "golden 11/11")
    assert _fails(tmp_path, page=page) == [
        "a published standard promises golden 11/11 but the archive holds 12 accuracy cases"
    ]


def test_a_golden_count_stated_as_something_else_is_named(tmp_path):
    golden = dict(GOLDEN)
    golden["accuracy_cases"] = True
    problems = _fails(tmp_path, golden=golden)
    assert problems == [
        "the golden archive states its accuracy case count as something other than a count"
    ]


def test_a_performance_case_the_archive_does_not_record_is_named(tmp_path):
    golden = dict(GOLDEN)
    golden["perf_cases"] = {"decode_b8": {}, "decode_b1": {}, "prefill_2048": {}}
    problems = _fails(tmp_path, golden=golden)
    assert problems == [
        "the gate measures decode_b1, decode_b8, prefill_512 but the golden archive records decode_b1, decode_b8, prefill_2048"
    ]


def test_a_performance_case_the_standard_does_not_floor_is_named(tmp_path):
    code = CODE.replace('"prefill_512": 0.95', '"prefill_1024": 0.95')
    golden = dict(GOLDEN)
    golden["perf_cases"] = {"decode_b8": {}, "decode_b1": {}, "prefill_1024": {}}
    problems = _fails(tmp_path, code=code, golden=golden)
    assert "the gate measures decode_b1, decode_b8, prefill_512 but only decode_b1, decode_b8, prefill_1024 have a published floor" in problems


def test_a_missing_golden_archive_is_left_alone(tmp_path):
    assert _fails(tmp_path, golden=None) == []
