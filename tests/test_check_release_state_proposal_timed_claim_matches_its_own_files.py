"""Tests for the proposal timed-path claim / own files arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _proposal_timed_claim_matches_its_own_files_unbound as arm  # noqa: E402


def _filed(root: Path, run: str, proposals) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "proposals.json").write_text(json.dumps(proposals), encoding="utf-8")


def _doc(*proposals):
    return {"run_id": "115627", "proposals": list(proposals)}


def _proposal(flag, files, ident="p1"):
    return {"id": f"115627-{ident}", "timed_path_touched": flag, "files": files}


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_proposal_without_the_flag_is_ignored(tmp_path: Path) -> None:
    _filed(tmp_path, "115627", _doc({"id": "115627-p1", "files": ["mini_vllm/model.py"]}))
    assert arm(tmp_path) == []


def test_a_proposal_without_files_is_ignored(tmp_path: Path) -> None:
    _filed(tmp_path, "115627", _doc({"id": "115627-p1", "timed_path_touched": False}))
    assert arm(tmp_path) == []


def test_a_flag_that_is_not_a_boolean_is_ignored(tmp_path: Path) -> None:
    _filed(tmp_path, "115627", _doc(_proposal("false", ["mini_vllm/model.py"])))
    assert arm(tmp_path) == []


def test_an_empty_file_list_is_ignored(tmp_path: Path) -> None:
    _filed(tmp_path, "115627", _doc(_proposal(True, [])))
    assert arm(tmp_path) == []


def test_a_true_claim_with_a_timed_file_is_silent(tmp_path: Path) -> None:
    _filed(tmp_path, "115627", _doc(_proposal(True, ["mini_vllm/model.py"])))
    assert arm(tmp_path) == []


def test_a_false_claim_with_only_untimed_files_is_silent(tmp_path: Path) -> None:
    _filed(tmp_path, "115627",
           _doc(_proposal(False, ["docs/CYCLE_RUNBOOK.md", "tests/test_thing.py"])))
    assert arm(tmp_path) == []


def test_a_true_claim_without_a_timed_file_is_one_finding(tmp_path: Path) -> None:
    _filed(tmp_path, "115627", _doc(_proposal(True, ["docs/CYCLE_RUNBOOK.md"])))
    assert len(arm(tmp_path)) == 1


def test_a_false_claim_with_a_timed_file_is_one_finding(tmp_path: Path) -> None:
    _filed(tmp_path, "115627",
           _doc(_proposal(False, ["docs/CYCLE_RUNBOOK.md", "mini_vllm/model.py"])))
    bad = arm(tmp_path)
    assert len(bad) == 1 and "mini_vllm/model.py" in bad[0]


def test_a_gate_script_counts_as_timed(tmp_path: Path) -> None:
    _filed(tmp_path, "115627", _doc(_proposal(False, ["scripts/run_gate.py"])))
    assert len(arm(tmp_path)) == 1


def test_a_bench_script_counts_as_timed(tmp_path: Path) -> None:
    _filed(tmp_path, "115627", _doc(_proposal(False, ["scripts/bench_serve.py"])))
    assert len(arm(tmp_path)) == 1


def test_a_bench_benchmark_counts_as_timed(tmp_path: Path) -> None:
    _filed(tmp_path, "115627", _doc(_proposal(True, ["benchmarks/bench_decode.py"])))
    assert arm(tmp_path) == []


def test_a_filed_map_of_proposals_is_read(tmp_path: Path) -> None:
    _filed(tmp_path, "115627", {"filed": {"115627-p1": _proposal(False, ["mini_vllm/model.py"])}})
    assert len(arm(tmp_path)) == 1


def test_a_list_shaped_document_is_refused_by_the_reader(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "115627"
    folder.mkdir(parents=True)
    payload = [_proposal(False, ["mini_vllm/model.py"])]
    (folder / "proposals.json").write_text(json.dumps(payload), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_proposal_timed_claim_matches_its_own_files_unbound(root)" in text
    assert "bad_proposal_timed_claim_matches_its_own_files" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a proposal's timed-path flag contradicts the files it lists" in text
