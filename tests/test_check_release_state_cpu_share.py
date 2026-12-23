"""Tests for the arm that a published processor share stays under its denominator.

``RESULTS.md`` §13 files ``cpu_util`` against the logical core count; the archive
publishes the figure in ``raw/*.jsonl`` and ``summary.csv``.  The arm under test
reads the published column back against that denominator.
"""

import importlib.util
import json
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py"
ARM = "_published_cpu_share_stays_under_its_denominator_unbound"


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state_cpu_share", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def arm(root) -> list[str]:
    return getattr(_module(), ARM)(Path(root))


def _hw(root, **overrides):
    entry = {"logical_cpus": 32, "torch_threads": 16}
    entry.update(overrides)
    probe = Path(root) / "benchmarks" / "results" / "hw.json"
    probe.parent.mkdir(parents=True, exist_ok=True)
    probe.write_text(json.dumps(entry), encoding="utf-8")
    return probe


def _record(**overrides):
    entry = {"type": "summary", "scenario": "S1", "cpu_util": 0.5}
    entry.update(overrides)
    return entry


def _raw(root, name="S1_B1_L128_out32_T16_r0.jsonl", *records):
    directory = Path(root) / "benchmarks" / "results" / "raw"
    directory.mkdir(parents=True, exist_ok=True)
    body = "".join(json.dumps(record) + "\n" for record in (records or (_record(),)))
    (directory / name).write_text(body, encoding="utf-8")
    return directory


def _page(root, rows):
    path = Path(root) / "benchmarks" / "results" / "summary.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    header = "scenario,tier,threads,batch,cpu_util\n"
    body = "".join("%s,core,16,1,%s\n" % (scenario, share) for scenario, share in rows)
    path.write_text(header + body, encoding="utf-8")
    return path


def test_an_archive_with_no_hw_is_left_alone(tmp_path):
    _raw(tmp_path)
    assert arm(tmp_path) == []


def test_an_hw_without_a_core_count_is_left_alone(tmp_path):
    _hw(tmp_path, logical_cpus=None)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _record(cpu_util=4.0))
    assert arm(tmp_path) == []


def test_a_fractional_core_count_is_not_a_denominator(tmp_path):
    _hw(tmp_path, logical_cpus=32.0)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _record(cpu_util=4.0))
    assert arm(tmp_path) == []


def test_a_boolean_core_count_is_not_a_denominator(tmp_path):
    _hw(tmp_path, logical_cpus=True)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _record(cpu_util=4.0))
    assert arm(tmp_path) == []


def test_a_share_inside_the_range_is_not_reported(tmp_path):
    _hw(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _record(cpu_util=0.995))
    assert arm(tmp_path) == []


def test_the_whole_machine_is_inside_the_range(tmp_path):
    _hw(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _record(cpu_util=1.0))
    assert arm(tmp_path) == []


def test_a_share_above_the_machine_is_reported(tmp_path):
    _hw(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _record(cpu_util=1.38))
    findings = arm(tmp_path)
    assert len(findings) == 1
    assert "S1_B1_L128_out32_T16_r0.jsonl[0] reports cpu_util=1.38" in findings[0]
    assert "32 logical cores" in findings[0]


def test_a_zero_share_is_reported(tmp_path):
    _hw(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _record(cpu_util=0.0))
    assert len(arm(tmp_path)) == 1


def test_a_negative_share_is_reported(tmp_path):
    _hw(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _record(cpu_util=-0.25))
    assert len(arm(tmp_path)) == 1


def test_a_missing_share_is_not_a_reading(tmp_path):
    _hw(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _record(cpu_util=None))
    assert arm(tmp_path) == []


def test_a_string_share_is_not_a_reading(tmp_path):
    _hw(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _record(cpu_util="0.5"))
    assert arm(tmp_path) == []


def test_a_boolean_share_is_not_a_reading(tmp_path):
    _hw(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _record(cpu_util=True))
    assert arm(tmp_path) == []


def test_each_record_in_a_file_is_read(tmp_path):
    _hw(tmp_path)
    _raw(
        tmp_path,
        "S1_B8_L128_out32_T16_r0.jsonl",
        _record(cpu_util=0.5),
        _record(cpu_util=1.02),
        _record(cpu_util=0.25),
    )
    findings = arm(tmp_path)
    assert len(findings) == 1
    assert "[1] reports cpu_util=1.02" in findings[0]


def test_every_file_in_the_archive_is_read(tmp_path):
    _hw(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _record(cpu_util=1.05))
    _raw(tmp_path, "S2_B8_L128_out32_T16_r0.jsonl", _record(cpu_util=1.07))
    assert len(arm(tmp_path)) == 2


def test_an_unparsable_line_is_skipped(tmp_path):
    _hw(tmp_path)
    directory = _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _record(cpu_util=0.5))
    (directory / "S1_B1_L128_out32_T16_r0.jsonl").write_text(
        "{not json\n" + json.dumps(_record(cpu_util=1.5)) + "\n", encoding="utf-8"
    )
    findings = arm(tmp_path)
    assert len(findings) == 1
    assert "cpu_util=1.5" in findings[0]


def test_a_summary_row_above_the_machine_is_reported(tmp_path):
    _hw(tmp_path)
    _page(tmp_path, [("S1", "1.21")])
    findings = arm(tmp_path)
    assert len(findings) == 1
    assert "summary.csv row 2 (S1) reports cpu_util=1.21" in findings[0]


def test_a_summary_row_inside_the_range_is_not_reported(tmp_path):
    _hw(tmp_path)
    _page(tmp_path, [("S1", "0.995"), ("S2", "0.471")])
    assert arm(tmp_path) == []


def test_a_blank_or_unparsable_cell_is_not_a_reading(tmp_path):
    _hw(tmp_path)
    _page(tmp_path, [("S1", ""), ("S2", "n/a")])
    assert arm(tmp_path) == []


def test_the_real_archive_publishes_no_share_outside_the_range():
    root = Path(__file__).resolve().parents[1]
    assert arm(root) == []


def test_the_arm_is_wired_into_the_problem_list():
    module = _module()
    source = (Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py").read_text(
        encoding="utf-8"
    )
    assert "bad_published_cpu_share = _published_cpu_share_stays_under_its_denominator_unbound(root)" in source
    assert module is not None
    assert (
        "a published processor share leaves the range its denominator allows: " in source
    )
