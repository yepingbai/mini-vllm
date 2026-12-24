"""A row's recorded digests must be of files the row says it changed."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_digest_row_names_a_file_it_changed_unbound"
DIGEST = "a" * 64


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _row(root: Path, run: str, digests, changed) -> Path:
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run, "changed_file_sha256": digests, "changed_files": changed}
    (ledger / f"{run}.json").write_text(json.dumps(body), encoding="utf-8")
    return root


def test_a_digest_of_a_declared_file_is_green(checked, tmp_path):
    _row(tmp_path, "183620", {"mini_vllm/x.py": DIGEST}, ["mini_vllm/x.py"])
    assert checked._digest_row_names_a_file_it_changed_unbound(tmp_path) == []


def test_a_digest_of_an_undeclared_file_is_reported(checked, tmp_path):
    _row(tmp_path, "183620", {"docs/Y.md": DIGEST}, ["mini_vllm/x.py"])
    findings = checked._digest_row_names_a_file_it_changed_unbound(tmp_path)
    assert len(findings) == 1
    assert "183620" in findings[0] and "docs/Y.md" in findings[0]


def test_one_good_digest_does_not_excuse_a_bad_one(checked, tmp_path):
    _row(
        tmp_path,
        "183620",
        {"mini_vllm/x.py": DIGEST, "docs/Y.md": DIGEST},
        ["mini_vllm/x.py"],
    )
    findings = checked._digest_row_names_a_file_it_changed_unbound(tmp_path)
    assert len(findings) == 1 and "docs/Y.md" in findings[0]


def test_two_rows_are_judged_on_their_own(checked, tmp_path):
    _row(tmp_path, "183620", {"docs/Y.md": DIGEST}, ["mini_vllm/x.py"])
    _row(tmp_path, "184000", {"mini_vllm/x.py": DIGEST}, ["mini_vllm/x.py"])
    findings = checked._digest_row_names_a_file_it_changed_unbound(tmp_path)
    assert len(findings) == 1 and "183620" in findings[0]


def test_a_row_without_the_map_is_not_judged(checked, tmp_path):
    _row(tmp_path, "183620", None, ["mini_vllm/x.py"])
    assert checked._digest_row_names_a_file_it_changed_unbound(tmp_path) == []


def test_an_empty_map_is_not_judged(checked, tmp_path):
    _row(tmp_path, "183620", {}, ["mini_vllm/x.py"])
    assert checked._digest_row_names_a_file_it_changed_unbound(tmp_path) == []


def test_a_row_without_a_changed_list_is_not_judged(checked, tmp_path):
    _row(tmp_path, "183620", {"docs/Y.md": DIGEST}, None)
    assert checked._digest_row_names_a_file_it_changed_unbound(tmp_path) == []


def test_an_empty_changed_list_is_not_judged(checked, tmp_path):
    _row(tmp_path, "183620", {"docs/Y.md": DIGEST}, [])
    assert checked._digest_row_names_a_file_it_changed_unbound(tmp_path) == []


def test_a_shapeless_changed_field_is_not_judged(checked, tmp_path):
    _row(tmp_path, "183620", {"docs/Y.md": DIGEST}, 7)
    assert checked._digest_row_names_a_file_it_changed_unbound(tmp_path) == []


def test_a_changed_list_of_non_strings_is_not_judged(checked, tmp_path):
    _row(tmp_path, "183620", {"docs/Y.md": DIGEST}, [1, {"path": "docs/Y.md"}])
    assert checked._digest_row_names_a_file_it_changed_unbound(tmp_path) == []


def test_a_shapeless_map_is_not_judged(checked, tmp_path):
    _row(tmp_path, "183620", ["docs/Y.md"], ["docs/Y.md"])
    assert checked._digest_row_names_a_file_it_changed_unbound(tmp_path) == []


def test_a_row_that_will_not_parse_is_not_judged(checked, tmp_path):
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "183620.json").write_text("{not json", encoding="utf-8")
    assert checked._digest_row_names_a_file_it_changed_unbound(tmp_path) == []


def test_the_real_archive_still_passes(checked):
    assert checked._digest_row_names_a_file_it_changed_unbound(ROOT) == []
