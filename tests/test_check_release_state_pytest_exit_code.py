"""Tests for the pytest exit-code reader in ``check_release_state``.

The arm judged here is
``_pytest_exit_code_is_the_verdict_its_counts_state_unbound``: a record's
``exit_code`` must agree with the failures and errors it reports.
"""

import json
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_checker():
    spec = spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()


def _record(root, name="123456", payload=None, text=None):
    directory = Path(root) / "benchmarks" / "results" / "gates" / name
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "pytest.json"
    if text is not None:
        target.write_text(text, encoding="utf-8")
    else:
        target.write_text(json.dumps(payload if payload is not None else {}), encoding="utf-8")
    return directory


def test_clean_exit_passes(tmp_path):
    _record(tmp_path, payload={"exit_code": 0, "failed": 0, "errors": 0})
    assert checker._pytest_exit_code_is_the_verdict_its_counts_state_unbound(tmp_path) == []


def test_red_suite_with_clean_exit_is_reported(tmp_path):
    _record(tmp_path, name="140000", payload={"exit_code": 0, "failed": 2, "errors": 0})
    assert checker._pytest_exit_code_is_the_verdict_its_counts_state_unbound(tmp_path) == [
        "gates/140000/pytest.json states exit_code 0 beside failed=2 and "
        "errors=0: the exit status and the counts describe different runs"
    ]


def test_collection_error_with_clean_exit_is_reported(tmp_path):
    _record(tmp_path, name="141500", payload={"exit_code": 0, "failed": 0, "errors": 3})
    bad = checker._pytest_exit_code_is_the_verdict_its_counts_state_unbound(tmp_path)
    assert len(bad) == 1 and "gates/141500/pytest.json" in bad[0]


def test_dirty_exit_over_clean_counts_is_reported(tmp_path):
    _record(tmp_path, name="142500", payload={"exit_code": 1, "failed": 0, "errors": 0})
    bad = checker._pytest_exit_code_is_the_verdict_its_counts_state_unbound(tmp_path)
    assert len(bad) == 1 and "exit_code 1" in bad[0]


def test_dirty_exit_over_red_counts_passes(tmp_path):
    _record(tmp_path, payload={"exit_code": 1, "failed": 1, "errors": 0})
    assert checker._pytest_exit_code_is_the_verdict_its_counts_state_unbound(tmp_path) == []


def test_missing_exit_code_is_not_judged(tmp_path):
    _record(tmp_path, payload={"failed": 4, "errors": 0})
    assert checker._pytest_exit_code_is_the_verdict_its_counts_state_unbound(tmp_path) == []


def test_boolean_exit_code_is_not_judged(tmp_path):
    _record(tmp_path, payload={"exit_code": False, "failed": 4, "errors": 0})
    assert checker._pytest_exit_code_is_the_verdict_its_counts_state_unbound(tmp_path) == []


def test_missing_failed_is_not_judged(tmp_path):
    _record(tmp_path, payload={"exit_code": 0, "errors": 0})
    assert checker._pytest_exit_code_is_the_verdict_its_counts_state_unbound(tmp_path) == []


def test_missing_errors_is_not_judged(tmp_path):
    _record(tmp_path, payload={"exit_code": 0, "failed": 0})
    assert checker._pytest_exit_code_is_the_verdict_its_counts_state_unbound(tmp_path) == []


def test_string_counts_are_not_judged(tmp_path):
    _record(tmp_path, payload={"exit_code": 0, "failed": "0", "errors": "0"})
    assert checker._pytest_exit_code_is_the_verdict_its_counts_state_unbound(tmp_path) == []


def test_non_mapping_record_is_not_judged(tmp_path):
    _record(tmp_path, text="[0]")
    assert checker._pytest_exit_code_is_the_verdict_its_counts_state_unbound(tmp_path) == []


def test_absent_gates_directory_returns_empty(tmp_path):
    assert checker._pytest_exit_code_is_the_verdict_its_counts_state_unbound(tmp_path) == []


def test_the_real_archive_still_passes():
    assert checker._pytest_exit_code_is_the_verdict_its_counts_state_unbound(ROOT) == []
