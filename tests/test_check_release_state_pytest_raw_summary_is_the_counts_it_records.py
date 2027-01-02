"""Tests for the quoted-pytest-summary arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _pytest_raw_summary_is_the_counts_it_records_unbound as arm,
)

_GREEN = {
    "passed": 3148,
    "failed": 0,
    "errors": 0,
    "skipped": 0,
    "raw": "3148 passed, 2 warnings in 380.69s",
}


def _with(**changes: object) -> dict:
    record = dict(_GREEN)
    record.update(changes)
    return record


def _write(root: Path, record: object = None, name: str = "010101") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pytest.json").write_text(
        json.dumps(_GREEN if record is None else record), encoding="utf-8"
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_agreeing_summary_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_record_without_a_quote_is_silent(tmp_path: Path) -> None:
    record = _with()
    del record["raw"]
    _write(tmp_path, record)
    assert arm(tmp_path) == []


def test_a_quote_that_is_not_a_string_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _with(raw=["3148 passed"]))
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [1, 2, 3])
    assert arm(tmp_path) == []


def test_a_collection_line_is_not_a_run(tmp_path: Path) -> None:
    _write(tmp_path, _with(raw="3148 tests collected"))
    assert arm(tmp_path) == []


def test_a_quote_that_names_more_passes_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _with(raw="3149 passed, 2 warnings in 380.69s"))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010101" in rows[0]
    assert "3149" in rows[0]


def test_a_record_that_claims_more_passes_than_it_quotes_is_reported(
    tmp_path: Path,
) -> None:
    _write(tmp_path, _with(passed=3200))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "passed=3200" in rows[0]


def test_a_quote_of_only_warnings_is_not_a_run(tmp_path: Path) -> None:
    _write(tmp_path, _with(raw="2 warnings in 380.69s"))
    assert arm(tmp_path) == []


def test_a_quote_reporting_failures_the_record_hides_is_reported(
    tmp_path: Path,
) -> None:
    record = _with(raw="3148 passed, 2 failed in 380.69s")
    del record["failed"]
    _write(tmp_path, record)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "reports 2 failed" in rows[0]


def test_a_quote_reporting_errors_the_record_hides_is_reported(
    tmp_path: Path,
) -> None:
    record = _with(raw="3148 passed, 1 error in 380.69s")
    del record["errors"]
    _write(tmp_path, record)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "reports 1 errors" in rows[0]


def test_failures_the_record_states_must_match_the_quote(tmp_path: Path) -> None:
    _write(tmp_path, _with(passed=3146, failed=0,
                           raw="3146 passed, 2 failed in 380.69s"))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "failed=0" in rows[0]
    assert "says 2" in rows[0]


def test_failures_the_record_and_quote_agree_on_are_silent(tmp_path: Path) -> None:
    _write(tmp_path, _with(passed=3146, failed=2,
                           raw="3146 passed, 2 failed in 380.69s"))
    assert arm(tmp_path) == []


def test_skipped_and_xfailed_are_judged_when_stated(tmp_path: Path) -> None:
    _write(tmp_path, _with(skipped=4, xfailed=1,
                           raw="3148 passed, 3 skipped, 1 xfailed in 380s"))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "skipped=4" in rows[0]


def test_an_outcome_the_record_leaves_silent_is_not_hidden_unless_it_failed(
    tmp_path: Path,
) -> None:
    _write(tmp_path, _with(raw="3148 passed, 1 xfailed, 3 warnings in 380s"))
    assert arm(tmp_path) == []


def test_a_count_that_is_not_a_number_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _with(passed="3148", raw="999 passed in 380s"))
    assert arm(tmp_path) == []


def test_each_record_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path)
    _write(tmp_path, _with(raw="1 failed, 3148 passed in 380s"), name="010102")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010102" in rows[0]


def test_a_zero_count_missing_from_the_quote_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _with(skipped=0, raw="3148 passed in 380s"))
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_pytest_raw_summary_is_the_counts_it_records_unbound(root)" in text
    assert "bad_pytest_raw_summary_is_the_counts_it_records" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "quotes a summary its own counts do not produce" in text
