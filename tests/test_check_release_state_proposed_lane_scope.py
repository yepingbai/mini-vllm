"""A lane that files a proposal must name the files it would touch."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_proposed_lane_names_the_files_it_would_touch_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _lane(root: Path, run: str, name: str, verdict, files) -> Path:
    lane_dir = root / "benchmarks" / "results" / "gates" / run
    lane_dir.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run, "verdict": verdict, "files": files}
    (lane_dir / name).write_text(json.dumps(body), encoding="utf-8")
    return root


def test_a_proposed_lane_that_names_a_file_is_green(checked, tmp_path):
    _lane(tmp_path, "185206", "lane_p1.json", "PROPOSED", ["mini_vllm/x.py"])
    assert checked._proposed_lane_names_the_files_it_would_touch_unbound(tmp_path) == []


def test_a_proposed_lane_with_no_file_is_reported(checked, tmp_path):
    _lane(tmp_path, "185206", "lane_p3.json", "PROPOSED", [])
    findings = checked._proposed_lane_names_the_files_it_would_touch_unbound(tmp_path)
    assert len(findings) == 1
    assert "185206" in findings[0] and "lane_p3.json" in findings[0]


def test_a_lane_that_files_nothing_is_not_judged(checked, tmp_path):
    _lane(tmp_path, "185206", "lane_p1.json", "NO-PROPOSAL", [])
    assert checked._proposed_lane_names_the_files_it_would_touch_unbound(tmp_path) == []


def test_a_deferred_lane_is_not_judged(checked, tmp_path):
    _lane(tmp_path, "185206", "lane_p2.json", "PROPOSABLE", [])
    assert checked._proposed_lane_names_the_files_it_would_touch_unbound(tmp_path) == []


def test_a_lower_case_verdict_is_not_judged(checked, tmp_path):
    _lane(tmp_path, "185206", "lane_p4.json", "proposed", [])
    assert checked._proposed_lane_names_the_files_it_would_touch_unbound(tmp_path) == []


def test_a_verdict_that_is_not_a_string_is_not_judged(checked, tmp_path):
    _lane(tmp_path, "185206", "lane_p5.json", True, [])
    assert checked._proposed_lane_names_the_files_it_would_touch_unbound(tmp_path) == []


def test_a_lane_without_a_verdict_is_not_judged(checked, tmp_path):
    _lane(tmp_path, "185206", "lane_p6.json", None, [])
    assert checked._proposed_lane_names_the_files_it_would_touch_unbound(tmp_path) == []


def test_a_lane_without_a_files_list_is_not_judged(checked, tmp_path):
    _lane(tmp_path, "185206", "lane_p7.json", "PROPOSED", None)
    assert checked._proposed_lane_names_the_files_it_would_touch_unbound(tmp_path) == []


def test_a_shapeless_files_field_is_not_judged(checked, tmp_path):
    _lane(tmp_path, "185206", "lane_p8.json", "PROPOSED", "mini_vllm/x.py")
    assert checked._proposed_lane_names_the_files_it_would_touch_unbound(tmp_path) == []


def test_two_lanes_are_judged_on_their_own(checked, tmp_path):
    _lane(tmp_path, "185206", "lane_p1.json", "PROPOSED", ["mini_vllm/x.py"])
    _lane(tmp_path, "185206", "lane_p2.json", "PROPOSED", [])
    findings = checked._proposed_lane_names_the_files_it_would_touch_unbound(tmp_path)
    assert len(findings) == 1 and "lane_p2.json" in findings[0]


def test_a_lane_file_that_will_not_parse_is_not_judged(checked, tmp_path):
    lane_dir = tmp_path / "benchmarks" / "results" / "gates" / "185206"
    lane_dir.mkdir(parents=True, exist_ok=True)
    (lane_dir / "lane_p1.json").write_text("{not json", encoding="utf-8")
    assert checked._proposed_lane_names_the_files_it_would_touch_unbound(tmp_path) == []


def test_a_root_without_gates_is_green(checked, tmp_path):
    assert checked._proposed_lane_names_the_files_it_would_touch_unbound(tmp_path) == []


def test_the_real_archive_still_passes(checked):
    assert checked._proposed_lane_names_the_files_it_would_touch_unbound(ROOT) == []
