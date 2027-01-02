"""A gate's load average is the reading its provenance closed with."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_gate_s_load_average_is_the_reading_its_provenance_closed_with_unbound as arm,
)

CLOSED = [11.5, 5.25, 3.5]


def build(
    tmp_path: Path,
    doc: dict[str, object] | None = None,
    run_id: str = "110002",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "comparison.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if doc is None:
        doc = {"loadavg": CLOSED, "provenance": {"env_end": CLOSED}}
    (base / "comparison.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_row_that_files_the_reading_it_closed_with_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_row_that_files_the_reading_it_opened_at_is_flagged(tmp_path: Path) -> None:
    build(
        tmp_path,
        doc={"loadavg": [0.18, 0.51, 1.95], "provenance": {"env_end": CLOSED}},
    )
    report = arm(tmp_path)
    assert len(report) == 1
    assert "gates/110002/" in report[0]


def test_the_message_carries_both_triples(tmp_path: Path) -> None:
    build(tmp_path, doc={"loadavg": [0.5, 0.5, 0.5], "provenance": {"env_end": CLOSED}})
    message = arm(tmp_path)[0]
    assert "[0.5, 0.5, 0.5]" in message
    assert "5.25" in message


def test_a_comparison_with_no_provenance_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"loadavg": [0.5, 0.5, 0.5]})
    assert arm(tmp_path) == []


def test_a_provenance_that_is_not_a_mapping_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"loadavg": [0.5, 0.5, 0.5], "provenance": "epyc"})
    assert arm(tmp_path) == []


def test_a_provenance_with_no_closing_reading_is_not_judged(tmp_path: Path) -> None:
    build(
        tmp_path,
        doc={"loadavg": [0.5, 0.5, 0.5], "provenance": {"env_start": [1.0, 1.0, 1.0]}},
    )
    assert arm(tmp_path) == []


def test_a_closing_reading_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"loadavg": [0.5, 0.5, 0.5], "provenance": {"env_end": "1 5 15"}})
    assert arm(tmp_path) == []


def test_a_closing_reading_of_two_figures_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"loadavg": [0.5, 0.5], "provenance": {"env_end": [0.5, 0.5]}})
    assert arm(tmp_path) == []


def test_a_closing_reading_of_four_figures_is_not_judged(tmp_path: Path) -> None:
    build(
        tmp_path,
        doc={"loadavg": [0.5, 0.5, 0.5, 0.5], "provenance": {"env_end": [1, 2, 3, 4]}},
    )
    assert arm(tmp_path) == []


def test_a_closing_reading_with_text_in_it_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"loadavg": [0.5, 0.5, 0.5], "provenance": {"env_end": [1, 2, "3"]}})
    assert arm(tmp_path) == []


def test_a_closing_reading_with_a_boolean_in_it_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"loadavg": [1, 1, 1], "provenance": {"env_end": [1, True, 1]}})
    assert arm(tmp_path) == []


def test_a_row_that_files_no_reading_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"provenance": {"env_end": CLOSED}})
    assert arm(tmp_path) == []


def test_a_row_that_files_a_triple_as_text_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"loadavg": "11.5 5.25 3.5", "provenance": {"env_end": CLOSED}})
    assert len(arm(tmp_path)) == 1


def test_a_missing_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_corrupt_comparison_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    build(
        tmp_path,
        doc={"loadavg": [1.0, 1.0, 1.0], "provenance": {"env_end": CLOSED}},
        run_id="110002-r2",
    )
    report = arm(tmp_path)
    assert len(report) == 1
    assert "gates/110002-r2/" in report[0]
