"""A comparison case states its decode rate the way its siblings do."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_case_states_its_decode_rate_the_way_its_siblings_do_unbound as arm,
)


def metrics() -> dict[str, object]:
    return {
        "decode_b1": {
            "baseline": {"decode_tok_s": 120.0},
            "candidate": {"decode_tok_s": 121.0},
        },
        "decode_b8": {
            "baseline": {"decode_tok_s": 90.0},
            "candidate": {"decode_tok_s": 91.0},
        },
        "prefill_512": {
            "baseline": {"decode_tok_s": None},
            "candidate": {"decode_tok_s": None},
        },
    }


def build(tmp_path: Path, cells: dict[str, object], name: str = "000258") -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "comparison.json").write_text(
        json.dumps({"metrics": cells}), encoding="utf-8"
    )
    return tmp_path


def test_the_same_statements_everywhere_are_clean(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    build(tmp_path, metrics(), name="100001")
    assert arm(tmp_path) == []


def test_a_prefill_case_that_files_a_rate_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    cells = metrics()
    cells["prefill_512"]["candidate"]["decode_tok_s"] = 42.0
    build(tmp_path, cells, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "1 cell(s)" in report[0]
    assert "as a rate" in report[0]
    assert "state it as nothing" in report[0]


def test_a_decode_case_that_files_no_rate_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    cells = metrics()
    cells["decode_b8"]["baseline"]["decode_tok_s"] = None
    build(tmp_path, cells, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "as nothing" in report[0]
    assert "state it as a rate" in report[0]


def test_the_run_that_states_it_differently_is_named(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    cells = metrics()
    cells["prefill_512"]["baseline"]["decode_tok_s"] = 42.0
    build(tmp_path, cells, name="100001")
    assert "100001" in arm(tmp_path)[0]


def test_the_case_that_disagrees_is_named(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    cells = metrics()
    cells["prefill_512"]["baseline"]["decode_tok_s"] = 42.0
    build(tmp_path, cells, name="100001")
    assert "prefill_512" in arm(tmp_path)[0]


def test_the_cells_that_agree_are_counted(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    build(tmp_path, metrics(), name="100002")
    cells = metrics()
    cells["prefill_512"]["candidate"]["decode_tok_s"] = 42.0
    build(tmp_path, cells, name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "5 cells of prefill_512" in report[0]


def test_a_zero_rate_is_a_rate(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    cells = metrics()
    cells["prefill_512"]["candidate"]["decode_tok_s"] = 0.0
    build(tmp_path, cells, name="100001")
    assert len(arm(tmp_path)) == 1


def test_a_cell_without_the_key_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    cells = metrics()
    del cells["prefill_512"]["baseline"]["decode_tok_s"]
    del cells["prefill_512"]["candidate"]["decode_tok_s"]
    build(tmp_path, cells, name="100001")
    assert arm(tmp_path) == []


def test_one_case_disagreeing_with_itself_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    cells = metrics()
    cells["decode_b1"]["candidate"]["decode_tok_s"] = None
    build(tmp_path, cells, name="100001")
    assert len(arm(tmp_path)) == 1


def test_a_metrics_block_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, [], name="100000")
    build(tmp_path, metrics(), name="100001")
    assert arm(tmp_path) == []


def test_a_case_block_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    cells = metrics()
    cells["prefill_512"] = [1, 2]
    build(tmp_path, cells, name="100001")
    assert arm(tmp_path) == []


def test_a_side_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, metrics(), name="100000")
    cells = metrics()
    cells["prefill_512"]["baseline"] = 42.0
    build(tmp_path, cells, name="100001")
    assert arm(tmp_path) == []


def test_a_file_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "100001"
    base.mkdir(parents=True, exist_ok=True)
    (base / "comparison.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    build(tmp_path, metrics(), name="100000")
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "100002"
    base.mkdir(parents=True, exist_ok=True)
    (base / "comparison.json").write_text("{not json", encoding="utf-8")
    build(tmp_path, metrics(), name="100000")
    build(tmp_path, metrics(), name="100001")
    assert arm(tmp_path) == []


def test_a_tree_without_a_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []
