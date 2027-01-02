"""A lane file's id names the lane its file is filed under."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_lane_file_id_names_the_lane_it_is_filed_under_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _root(tmp_path: Path) -> Path:
    (tmp_path / "benchmarks" / "results" / "gates").mkdir(parents=True)
    return tmp_path


def _lane(root: Path, run: str, name: str, payload) -> None:
    where = root / "benchmarks" / "results" / "gates" / run
    where.mkdir(parents=True, exist_ok=True)
    text = payload if isinstance(payload, str) else json.dumps(payload)
    (where / name).write_text(text, encoding="utf-8")


def test_a_lane_file_naming_its_own_lane_is_not_reported(checked, tmp_path):
    root = _root(tmp_path)
    _lane(root, "120000", "lane_p3.json", {"id": "120000-p3"})
    assert checked._lane_file_id_names_the_lane_it_is_filed_under_unbound(root) == []


def test_a_lane_file_naming_another_lane_is_reported(checked, tmp_path):
    root = _root(tmp_path)
    _lane(root, "120000", "lane_p3.json", {"id": "120000-p2"})
    findings = checked._lane_file_id_names_the_lane_it_is_filed_under_unbound(root)
    assert len(findings) == 1
    assert "120000-p2" in findings[0] and "lane_p3" in findings[0]


def test_any_marker_letter_before_the_lane_number_is_read(checked, tmp_path):
    root = _root(tmp_path)
    _lane(root, "120000", "lane_p3.json", {"id": "120000-y3"})
    assert checked._lane_file_id_names_the_lane_it_is_filed_under_unbound(root) == []


def test_a_tag_after_the_lane_number_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _lane(root, "120000", "lane_p3.json", {"id": "120000-l3stride"})
    assert checked._lane_file_id_names_the_lane_it_is_filed_under_unbound(root) == []


def test_a_revision_directory_reads_the_round_it_revises(checked, tmp_path):
    root = _root(tmp_path)
    _lane(root, "051002-r2", "lane_p1.json", {"id": "051002-p1"})
    assert checked._lane_file_id_names_the_lane_it_is_filed_under_unbound(root) == []


def test_a_revision_directory_can_name_itself(checked, tmp_path):
    root = _root(tmp_path)
    _lane(root, "051002-r2", "lane_p1.json", {"id": "051002-r2-p1"})
    assert checked._lane_file_id_names_the_lane_it_is_filed_under_unbound(root) == []


def test_an_id_under_another_rounds_name_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _lane(root, "120000", "lane_p3.json", {"id": "110000-p2"})
    assert checked._lane_file_id_names_the_lane_it_is_filed_under_unbound(root) == []


def test_a_file_without_an_id_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _lane(root, "120000", "lane_p3.json", {"lane": 3})
    assert checked._lane_file_id_names_the_lane_it_is_filed_under_unbound(root) == []


def test_a_blank_or_non_string_id_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _lane(root, "120000", "lane_p3.json", {"id": "  "})
    _lane(root, "120000", "lane_p4.json", {"id": 4})
    assert checked._lane_file_id_names_the_lane_it_is_filed_under_unbound(root) == []


def test_a_file_that_is_not_a_lane_file_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _lane(root, "120000", "lane_q3.json", {"id": "120000-p2"})
    _lane(root, "120000", "lane_px.json", {"id": "120000-p2"})
    assert checked._lane_file_id_names_the_lane_it_is_filed_under_unbound(root) == []


def test_an_unreadable_lane_file_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _lane(root, "120000", "lane_p3.json", "{not json")
    assert checked._lane_file_id_names_the_lane_it_is_filed_under_unbound(root) == []


def test_a_missing_gates_tree_is_not_judged(checked, tmp_path):
    assert checked._lane_file_id_names_the_lane_it_is_filed_under_unbound(tmp_path) == []


def test_the_archive_itself_reports_nothing(checked):
    assert checked._lane_file_id_names_the_lane_it_is_filed_under_unbound(ROOT) == []


def test_it_is_wired_into_the_run():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "= " + ARM + "(root)" in source
    assert "a lane file names a lane its file is not filed under: " in source


def test_the_docstring_states_what_it_measured():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    start = source.index(f"def {ARM}")
    body = source[start : start + 2200]
    assert "Read one relation per lane file" in body
    assert "Measured: 71 gate directories file 568 lane files" in body
    assert "Not judged" in body
