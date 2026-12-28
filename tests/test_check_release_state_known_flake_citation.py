"""A suite that calls a red a known flake names the test it was seen in."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _a_known_flake_names_the_test_it_was_seen_in_unbound as arm

RUN = "151127"

GOOD = "`tests/test_engine_e2e.py::test_batched_requests_match_individual_runs` 是仓库里的已知偶发项。"


def build(tmp_path: Path, known: object = None, flake: object = None, run_id: str = RUN) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if flake is None:
        flake = {"known_flake": GOOD, "runs_this_cycle": 1, "result": "green"}
    (base / "pytest.json").write_text(json.dumps({"flake": flake}), encoding="utf-8")
    return tmp_path


def test_a_flake_that_names_its_node_id_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_record_with_no_flake_block_is_clean(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / RUN
    base.mkdir(parents=True, exist_ok=True)
    (base / "pytest.json").write_text(json.dumps({"passed": 1}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_flake_block_with_a_null_known_flake_is_clean(tmp_path: Path) -> None:
    build(tmp_path, flake={"known_flake": None, "runs_this_cycle": 2})
    assert arm(tmp_path) == []


def test_a_prose_note_naming_no_test_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, flake={"known_flake": "这一项历史上偶发，本轮没碰到。"})
    report = arm(tmp_path)
    assert len(report) == 1
    assert RUN in report[0]


def test_a_module_name_without_a_case_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, flake={"known_flake": "tests/test_engine_e2e.py 里有一项偶发"})
    assert len(arm(tmp_path)) == 1


def test_a_case_name_without_a_module_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, flake={"known_flake": "test_batched_requests_match_individual_runs 偶发"})
    assert len(arm(tmp_path)) == 1


def test_a_blank_known_flake_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, flake={"known_flake": "   "})
    assert len(arm(tmp_path)) == 1


def test_an_empty_known_flake_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, flake={"known_flake": ""})
    assert len(arm(tmp_path)) == 1


def test_a_non_string_known_flake_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, flake={"known_flake": 17})
    assert len(arm(tmp_path)) == 1


def test_a_listed_known_flake_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, flake={"known_flake": ["tests/test_engine_e2e.py::test_x"]})
    assert len(arm(tmp_path)) == 1


def test_a_parameterised_case_is_clean(tmp_path: Path) -> None:
    build(tmp_path, flake={"known_flake": "tests/test_gate_registry.py::test_entry[7]"})
    assert arm(tmp_path) == []


def test_a_run_whose_record_is_not_an_object_is_clean(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / RUN
    base.mkdir(parents=True, exist_ok=True)
    (base / "pytest.json").write_text(json.dumps([1, 2, 3]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_a_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_report_names_the_round_and_the_note(tmp_path: Path) -> None:
    build(tmp_path, flake={"known_flake": "已知偶发"})
    report = arm(tmp_path)
    assert RUN in report[0]
    assert "已知偶发" in report[0]


def test_an_unreadable_record_is_clean(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / RUN
    base.mkdir(parents=True, exist_ok=True)
    (base / "pytest.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []
