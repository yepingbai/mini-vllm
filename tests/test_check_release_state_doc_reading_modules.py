"""A doc-reader record names the test modules that read the docs, and what they printed."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_doc_reading_record_names_the_test_modules_that_read_the_docs_unbound as arm,
)

RUN = "131253"

GOOD = {
    "files": ["tests/test_check_evidence_docs_commands.py", "test_check_evidence_document_references"],
    "result": "51 passed in 0.51s（DOC_EXIT=0）",
}


def build(tmp_path: Path, doc: object = None, run_id: str = RUN, raw: str | None = None) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "pytest.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if doc is None:
        doc = {"doc_reading_tests": dict(GOOD), "passed": 8669}
    (base / "pytest.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_record_naming_real_modules_and_its_result_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_run_with_no_doc_reading_record_is_clean(tmp_path: Path) -> None:
    build(tmp_path, doc={"passed": 8669})
    assert arm(tmp_path) == []


def test_a_record_that_is_not_a_mapping_is_clean(tmp_path: Path) -> None:
    build(tmp_path, doc={"doc_reading_tests": ["tests/test_x.py"]})
    assert arm(tmp_path) == []


def test_a_file_list_that_is_not_a_list_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"doc_reading_tests": {"files": "tests/test_x.py", "result": "1 passed"}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert RUN in report[0]


def test_a_bare_stem_names_a_test_module(tmp_path: Path) -> None:
    build(tmp_path, doc={"doc_reading_tests": {"files": ["test_check_evidence_docs"], "result": "1 passed"}})
    assert arm(tmp_path) == []


def test_a_path_under_tests_names_a_test_module(tmp_path: Path) -> None:
    build(tmp_path, doc={"doc_reading_tests": {"files": ["tests/test_check_evidence_docs.py"], "result": "1 passed"}})
    assert arm(tmp_path) == []


def test_a_doc_path_is_not_a_test_module(tmp_path: Path) -> None:
    build(tmp_path, doc={"doc_reading_tests": {"files": ["docs/SCHEDULED_CYCLE_PROMPT.md"], "result": "1 passed"}})
    assert len(arm(tmp_path)) == 1


def test_a_command_is_not_a_test_module(tmp_path: Path) -> None:
    build(tmp_path, doc={"doc_reading_tests": {"files": ["python3 -m pytest tests/"], "result": "1 passed"}})
    assert len(arm(tmp_path)) == 1


def test_a_module_outside_tests_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"doc_reading_tests": {"files": ["scripts/test_docs.py"], "result": "1 passed"}})
    assert len(arm(tmp_path)) == 1


def test_a_blank_entry_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"doc_reading_tests": {"files": ["   "], "result": "1 passed"}})
    assert len(arm(tmp_path)) == 1


def test_a_non_string_entry_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"doc_reading_tests": {"files": [17], "result": "1 passed"}})
    assert len(arm(tmp_path)) == 1


def test_a_record_that_states_no_result_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"doc_reading_tests": {"files": ["tests/test_x.py"]}})
    assert len(arm(tmp_path)) == 1


def test_a_blank_result_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"doc_reading_tests": {"files": ["tests/test_x.py"], "result": "  "}})
    assert len(arm(tmp_path)) == 1


def test_the_report_names_the_offending_entry_and_the_run(tmp_path: Path) -> None:
    build(tmp_path, doc={"doc_reading_tests": {"files": ["docs/RUNBOOK.md"], "result": "1 passed"}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert RUN in report[0]
    assert "docs/RUNBOOK.md" in report[0]


def test_a_run_whose_pytest_record_is_unreadable_is_clean(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []
