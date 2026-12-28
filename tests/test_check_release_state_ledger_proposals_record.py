"""A ledger row's proposals_record is its own round's filing."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_ledger_row_s_proposals_record_is_its_own_round_s_filing_unbound as arm,
)

RUN = "110006"
OTHER = "110007"


def filing_path(tmp_path: Path, run_id: str = RUN) -> Path:
    return tmp_path / "benchmarks" / "results" / "gates" / run_id / "proposals.json"


def build(
    tmp_path: Path,
    row: dict[str, object] | None = None,
    run_id: str = RUN,
    filing: object | None = None,
    raw_row: str | None = None,
    extra_dir: str | None = None,
) -> Path:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    if raw_row is None:
        if row is None:
            row = {
                "run_id": run_id,
                "proposals_record": f"benchmarks/results/gates/{run_id}/proposals.json",
            }
        raw_row = json.dumps(row)
    (ledger / f"{run_id}.json").write_text(raw_row, encoding="utf-8")
    if filing is not None:
        if extra_dir is None:
            target = filing_path(tmp_path, run_id)
        else:
            target = tmp_path / "benchmarks" / "results" / "gates" / extra_dir / "proposals.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            filing if isinstance(filing, str) else json.dumps(filing), encoding="utf-8"
        )
    return tmp_path


def test_a_row_that_cites_its_own_filing_is_clean(tmp_path: Path) -> None:
    build(tmp_path, filing={"run_id": RUN, "proposals": []})
    assert arm(tmp_path) == []


def test_a_row_with_no_record_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, row={"run_id": RUN})
    assert arm(tmp_path) == []


def test_a_blank_record_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, row={"run_id": RUN, "proposals_record": "   "})
    assert arm(tmp_path) == []


def test_a_record_the_tree_does_not_hold_is_flagged(tmp_path: Path) -> None:
    build(tmp_path)
    report = arm(tmp_path)
    assert len(report) == 1
    assert RUN in report[0]


def test_a_record_in_another_round_s_directory_is_flagged(tmp_path: Path) -> None:
    build(
        tmp_path,
        row={
            "run_id": RUN,
            "proposals_record": f"benchmarks/results/gates/{OTHER}/proposals.json",
        },
        filing={"run_id": OTHER},
        extra_dir=OTHER,
    )
    report = arm(tmp_path)
    assert len(report) == 1
    assert OTHER in report[0]


def test_a_record_naming_another_file_is_flagged(tmp_path: Path) -> None:
    target = filing_path(tmp_path, RUN).parent / "proposals_decision.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"run_id": RUN}), encoding="utf-8")
    build(
        tmp_path,
        row={
            "run_id": RUN,
            "proposals_record": f"benchmarks/results/gates/{RUN}/proposals_decision.json",
        },
    )
    assert len(arm(tmp_path)) == 1


def test_a_filing_that_names_another_round_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, filing={"run_id": OTHER})
    report = arm(tmp_path)
    assert len(report) == 1
    assert OTHER in report[0]


def test_a_filing_that_names_no_round_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, filing={"proposals": []})
    assert len(arm(tmp_path)) == 1


def test_a_filing_that_is_not_json_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, filing="{not json")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "json" in report[0]


def test_a_filing_that_is_not_a_mapping_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, filing="[]")
    assert len(arm(tmp_path)) == 1


def test_a_ledger_file_that_is_not_a_mapping_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, raw_row="[]")
    assert arm(tmp_path) == []


def test_a_ledger_file_that_is_not_json_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, raw_row="{oops")
    assert arm(tmp_path) == []


def test_only_the_row_that_breaks_is_named(tmp_path: Path) -> None:
    build(tmp_path, filing={"run_id": RUN})
    build(
        tmp_path,
        run_id=OTHER,
        row={"run_id": OTHER, "proposals_record": f"benchmarks/results/gates/{RUN}/proposals.json"},
    )
    report = arm(tmp_path)
    assert len(report) == 1
    assert report[0].startswith(OTHER)


def test_a_tree_with_no_ledger_is_clean(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True, exist_ok=True)
    assert arm(tmp_path) == []


def test_a_record_written_with_separators_is_clean(tmp_path: Path) -> None:
    build(
        tmp_path,
        row={
            "run_id": RUN,
            "proposals_record": f"benchmarks\\results\\gates\\{RUN}\\proposals.json",
        },
        filing={"run_id": RUN},
    )
    assert arm(tmp_path) == []
