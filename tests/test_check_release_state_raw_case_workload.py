"""A case name means the same workload in every raw record."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_raw_case_name_carries_one_workload_in_every_record_unbound as arm,
)


def sample(tokens: object = 128) -> dict[str, object]:
    return {"out_tokens": tokens, "wall_s": 4.0, "out_tok_s": 32.0}


def build(tmp_path: Path, sides: dict[str, object], name: str = "203850") -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "raw.json").write_text(json.dumps(sides), encoding="utf-8")
    return tmp_path


def cells(tokens: int = 128) -> dict[str, object]:
    return {
        "baseline": {"decode_b8": [sample(tokens), sample(tokens)]},
        "candidate": {"decode_b8": [sample(tokens), sample(tokens)]},
    }


def test_one_workload_everywhere_is_clean(tmp_path: Path) -> None:
    build(tmp_path, cells(128), name="100000")
    build(tmp_path, cells(128), name="100001")
    assert arm(tmp_path) == []


def test_a_longer_generation_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, cells(128), name="100000")
    build(tmp_path, cells(129), name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "decode_b8" in report[0]
    assert "128 tokens" in report[0] and "129 tokens" in report[0]


def test_the_first_run_is_named_for_its_reading(tmp_path: Path) -> None:
    build(tmp_path, cells(128), name="100000")
    build(tmp_path, cells(129), name="100001")
    assert "100000/baseline" in arm(tmp_path)[0]


def test_a_name_carried_by_one_record_is_not_judged(tmp_path: Path) -> None:
    sides = cells(128)
    sides["baseline"]["prefill_512"] = [sample(1)]
    build(tmp_path, sides, name="100000")
    build(tmp_path, cells(128), name="100001")
    assert arm(tmp_path) == []


def test_two_disagreeing_names_are_two_findings(tmp_path: Path) -> None:
    build(tmp_path, cells(128), name="100000")
    sides = cells(129)
    sides["baseline"]["prefill_512"] = [sample(1)]
    build(tmp_path, sides, name="100001")
    other = cells(128)
    other["baseline"]["prefill_512"] = [sample(16)]
    build(tmp_path, other, name="100002")
    report = arm(tmp_path)
    assert len(report) == 2


def test_a_cell_that_mixes_itself_is_left_to_its_own_arm(tmp_path: Path) -> None:
    sides = cells(128)
    sides["baseline"]["decode_b8"] = [sample(128), sample(64)]
    build(tmp_path, sides, name="100000")
    build(tmp_path, cells(128), name="100001")
    assert arm(tmp_path) == []


def test_a_missing_token_count_is_not_judged(tmp_path: Path) -> None:
    sides = cells(128)
    sides["baseline"]["decode_b8"] = [sample(None), sample(None)]
    build(tmp_path, sides, name="100000")
    build(tmp_path, cells(128), name="100001")
    assert arm(tmp_path) == []


def test_a_boolean_token_count_is_not_a_count(tmp_path: Path) -> None:
    sides = cells(128)
    sides["baseline"]["decode_b8"] = [sample(True), sample(True)]
    build(tmp_path, sides, name="100000")
    build(tmp_path, cells(128), name="100001")
    assert arm(tmp_path) == []


def test_an_empty_cell_is_not_judged(tmp_path: Path) -> None:
    sides = cells(128)
    sides["baseline"]["decode_b8"] = []
    sides["candidate"]["decode_b8"] = []
    build(tmp_path, sides, name="100000")
    build(tmp_path, cells(129), name="100001")
    assert arm(tmp_path) == []


def test_a_case_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    sides = cells(128)
    sides["baseline"]["decode_b8"] = {"out_tokens": 128}
    sides["candidate"]["decode_b8"] = {"out_tokens": 128}
    build(tmp_path, sides, name="100000")
    build(tmp_path, cells(129), name="100001")
    assert arm(tmp_path) == []


def test_a_side_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"baseline": [1, 2]}, name="100000")
    build(tmp_path, cells(129), name="100001")
    assert arm(tmp_path) == []


def test_a_file_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, [], name="100000")
    build(tmp_path, cells(129), name="100001")
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "100000"
    base.mkdir(parents=True)
    (base / "raw.json").write_text("{not json", encoding="utf-8")
    build(tmp_path, cells(129), name="100001")
    assert arm(tmp_path) == []


def test_a_tree_without_a_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_flag_names_the_reading_not_the_run(tmp_path: Path) -> None:
    build(tmp_path, cells(128), name="100000")
    build(tmp_path, cells(130), name="100001")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "2 cells" in report[0] and "decode_b8" in report[0]
