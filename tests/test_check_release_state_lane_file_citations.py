"""A lane file is one the aggregate beside it cites."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_aggregate_cites_the_lane_files_filed_beside_it_unbound"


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


def _file(root: Path, run: str, name: str, payload) -> None:
    where = root / "benchmarks" / "results" / "gates" / run
    where.mkdir(parents=True, exist_ok=True)
    text = payload if isinstance(payload, str) else json.dumps(payload)
    (where / name).write_text(text, encoding="utf-8")


def _aggregate(root: Path, run: str, payload) -> None:
    _file(root, run, "proposals.json", payload)


def _no_gates(tmp_path: Path):
    root = _root(tmp_path)
    (root / "benchmarks" / "results").mkdir(parents=True, exist_ok=True)
    return root


def test_a_lane_file_the_aggregate_cites_is_not_reported(checked, tmp_path):
    root = _root(tmp_path)
    _file(root, "120000", "lane_p1.json", {"id": "120000-p1"})
    _aggregate(root, "120000", {"lanes": [{"id": "120000-p1"}]})
    assert checked._aggregate_cites_the_lane_files_filed_beside_it_unbound(root) == []


def test_a_lane_file_the_aggregate_never_cites_is_reported(checked, tmp_path):
    root = _root(tmp_path)
    _file(root, "120000", "lane_p2.json", {"id": "120000-p2"})
    _aggregate(root, "120000", {"lanes": [{"id": "120000-p1"}]})
    findings = checked._aggregate_cites_the_lane_files_filed_beside_it_unbound(root)
    assert len(findings) == 1
    assert "120000-p2" in findings[0] and "lane_p2" in findings[0]


def test_an_aggregate_that_cites_the_file_by_name_is_enough(checked, tmp_path):
    root = _root(tmp_path)
    _file(root, "050019", "lane_p1.json", {"id": "050019-l1p16"})
    _aggregate(root, "050019", {"lanes": [{"id": "050019-l1", "evidence": "lane_p1.json"}]})
    assert checked._aggregate_cites_the_lane_files_filed_beside_it_unbound(root) == []


def test_a_name_citation_may_carry_a_directory(checked, tmp_path):
    root = _root(tmp_path)
    _file(root, "120000", "lane_p3.json", {"id": "120000-p3"})
    _aggregate(root, "120000", {"record": "gates/120000/lane_p3.json"})
    assert checked._aggregate_cites_the_lane_files_filed_beside_it_unbound(root) == []


def test_a_top_level_list_counts_as_the_filed_set(checked, tmp_path):
    root = _root(tmp_path)
    _file(root, "120000", "lane_p4.json", {"id": "120000-p4"})
    _aggregate(root, "120000", [{"id": "120000-p4"}])
    assert checked._aggregate_cites_the_lane_files_filed_beside_it_unbound(root) == []


def test_a_filed_id_list_is_read(checked, tmp_path):
    root = _root(tmp_path)
    _file(root, "120000", "lane_p4.json", {"id": "120000-p4"})
    _aggregate(root, "120000", {"cycle": "120000", "filed": ["120000-p4"]})
    assert checked._aggregate_cites_the_lane_files_filed_beside_it_unbound(root) == []


def test_an_aggregate_naming_nothing_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _file(root, "120000", "lane_p1.json", {"id": "120000-p1"})
    _aggregate(root, "120000", {"cycle": "120000", "note": "no lanes recorded"})
    assert checked._aggregate_cites_the_lane_files_filed_beside_it_unbound(root) == []


def test_a_lane_file_without_an_id_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _file(root, "120000", "lane_p1.json", {"lane": "p1"})
    _aggregate(root, "120000", {"lanes": [{"id": "120000-p1"}]})
    assert checked._aggregate_cites_the_lane_files_filed_beside_it_unbound(root) == []


def test_a_blank_id_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _file(root, "120000", "lane_p1.json", {"id": "  "})
    _aggregate(root, "120000", {"lanes": [{"id": "120000-p1"}]})
    assert checked._aggregate_cites_the_lane_files_filed_beside_it_unbound(root) == []


def test_an_unreadable_aggregate_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _file(root, "120000", "lane_p1.json", {"id": "120000-p1"})
    _aggregate(root, "120000", "{not json")
    assert checked._aggregate_cites_the_lane_files_filed_beside_it_unbound(root) == []


def test_an_unreadable_lane_file_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _file(root, "120000", "lane_p1.json", "{not json")
    _aggregate(root, "120000", {"lanes": [{"id": "120000-p1"}]})
    assert checked._aggregate_cites_the_lane_files_filed_beside_it_unbound(root) == []


def test_a_directory_without_an_aggregate_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _file(root, "120000", "lane_p1.json", {"id": "120000-p1"})
    assert checked._aggregate_cites_the_lane_files_filed_beside_it_unbound(root) == []


def test_a_directory_without_lane_files_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _aggregate(root, "120000", {"lanes": [{"id": "120000-p1"}]})
    assert checked._aggregate_cites_the_lane_files_filed_beside_it_unbound(root) == []


def test_a_missing_gates_directory_is_not_reported(checked, tmp_path):
    assert checked._aggregate_cites_the_lane_files_filed_beside_it_unbound(tmp_path) == []


def test_every_uncited_lane_file_of_a_round_is_reported(checked, tmp_path):
    root = _root(tmp_path)
    _file(root, "120000", "lane_p1.json", {"id": "120000-p1"})
    _file(root, "120000", "lane_p2.json", {"id": "120000-p2"})
    _aggregate(root, "120000", {"lanes": [{"id": "120000-p9"}]})
    findings = checked._aggregate_cites_the_lane_files_filed_beside_it_unbound(root)
    assert len(findings) == 2
