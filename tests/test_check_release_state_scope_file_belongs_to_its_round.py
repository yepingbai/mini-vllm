"""The scope list named in a pytest command has to be its own round's list."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._the_scope_file_a_command_reads_belongs_to_its_round_unbound


def _repo(tmp_path, receipts):
    """Lay out benchmarks/results/gates/<run>/pytest.json for each receipt."""
    gates = tmp_path / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True, exist_ok=True)
    for name, body in receipts.items():
        folder = gates / name
        folder.mkdir(parents=True, exist_ok=True)
        if isinstance(body, str):
            (folder / "pytest.json").write_text(body, encoding="utf-8")
        else:
            (folder / "pytest.json").write_text(json.dumps(body), encoding="utf-8")
    return tmp_path


def _receipt(run, stem, **extra):
    body = {
        "command": f"python -m pytest -q -p no:cacheprovider $(cat /tmp/scope{stem}.txt)",
        "run_id": run,
    }
    body.update(extra)
    return body


def test_a_tree_with_no_gates_directory_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_an_empty_gates_directory_is_silent(tmp_path):
    (tmp_path / "benchmarks" / "results" / "gates").mkdir(parents=True)
    assert ARM(tmp_path) == []


def test_a_receipt_reading_its_own_list_is_silent(tmp_path):
    root = _repo(tmp_path, {"101010": _receipt("101010", "101010")})
    assert ARM(root) == []


def test_a_rerun_reading_the_base_rounds_list_is_silent(tmp_path):
    root = _repo(tmp_path, {"101010-r2": _receipt("101010-r2", "101010")})
    assert ARM(root) == []


def test_a_rerun_reading_its_own_suffixed_list_is_silent(tmp_path):
    root = _repo(tmp_path, {"101010-r2": _receipt("101010-r2", "101010-r2")})
    assert ARM(root) == []


def test_a_receipt_reading_another_rounds_list_is_a_break(tmp_path):
    root = _repo(tmp_path, {"101010": _receipt("101010", "090909")})
    assert len(ARM(root)) == 1


def test_the_finding_names_the_receipt(tmp_path):
    root = _repo(tmp_path, {"101010": _receipt("101010", "090909")})
    assert "gates/101010/pytest.json" in ARM(root)[0]


def test_the_finding_names_the_list_the_command_reads(tmp_path):
    root = _repo(tmp_path, {"101010": _receipt("101010", "090909")})
    assert "/tmp/scope090909.txt" in ARM(root)[0]


def test_the_finding_names_the_run_the_receipt_files(tmp_path):
    root = _repo(tmp_path, {"101010": _receipt("101010", "090909")})
    assert "no run id 101010" in ARM(root)[0]


def test_the_finding_says_another_round_cut_the_slice(tmp_path):
    root = _repo(tmp_path, {"101010": _receipt("101010", "090909")})
    assert "another round cut" in ARM(root)[0]


def test_a_command_naming_no_scope_list_is_silent(tmp_path):
    body = {"command": "python -m pytest -q tests/test_thing.py", "run_id": "101010"}
    assert ARM(_repo(tmp_path, {"101010": body})) == []


def test_a_command_that_does_not_run_pytest_is_silent(tmp_path):
    body = {"command": "not run: the round carried no suite", "run_id": "101010"}
    assert ARM(_repo(tmp_path, {"101010": body})) == []


def test_a_receipt_with_no_command_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, {"101010": {"run_id": "101010"}})) == []


def test_a_receipt_whose_command_is_not_a_string_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, {"101010": {"command": 7, "run_id": "101010"}})) == []


def test_a_receipt_that_is_not_an_object_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, {"101010": "[1, 2, 3]"})) == []


def test_a_receipt_with_no_run_id_falls_back_to_its_directory_name(tmp_path):
    body = {"command": "python -m pytest -q -p no:cacheprovider $(cat /tmp/scope101010.txt)"}
    assert ARM(_repo(tmp_path, {"101010": body})) == []


def test_a_receipt_with_a_blank_run_id_falls_back_to_its_directory_name(tmp_path):
    body = {"command": "python -m pytest -q -p no:cacheprovider $(cat /tmp/scope101010.txt)", "run_id": "   "}
    assert ARM(_repo(tmp_path, {"101010": body})) == []


def test_a_base_round_reading_a_rerun_list_is_a_break(tmp_path):
    root = _repo(tmp_path, {"101010": _receipt("101010", "101010-r2")})
    assert len(ARM(root)) == 1


def test_only_the_bad_receipt_of_two_is_reported(tmp_path):
    root = _repo(
        tmp_path,
        {"101010": _receipt("101010", "101010"), "111111": _receipt("111111", "101010")},
    )
    findings = ARM(root)
    assert len(findings) == 1
    assert "gates/111111/pytest.json" in findings[0]
