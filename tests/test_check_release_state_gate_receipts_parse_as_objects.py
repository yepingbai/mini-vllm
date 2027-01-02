"""Tests for the arm that makes every gate receipt parse as one object."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_gate_receipts_parse_as_objects_unbound"


def _module():
    spec = importlib.util.spec_from_file_location(
        "release_state_under_test", ROOT / "scripts" / "check_release_state.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _dir(tmp_path: Path, run: str = "111111") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_an_object_receipt_is_silent(arm, tmp_path):
    (_dir(tmp_path) / "no_gate.json").write_text('{"run_id": "111111"}', encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_truncated_receipt_is_named(arm, tmp_path):
    (_dir(tmp_path) / "no_gate.json").write_text('{"run_id": "11', encoding="utf-8")
    found = arm(tmp_path)
    assert len(found) == 1
    assert "benchmarks/results/gates/111111/no_gate.json" in found[0]
    assert "does not parse as JSON" in found[0]


def test_an_empty_file_is_named(arm, tmp_path):
    (_dir(tmp_path) / "pytest.json").write_text("", encoding="utf-8")
    assert "does not parse as JSON" in arm(tmp_path)[0]


def test_a_list_receipt_is_named(arm, tmp_path):
    (_dir(tmp_path) / "accuracy.json").write_text("[]", encoding="utf-8")
    found = arm(tmp_path)
    assert len(found) == 1
    assert "parses as a list, not a receipt object" in found[0]


def test_a_scalar_receipt_is_named(arm, tmp_path):
    (_dir(tmp_path) / "summary.json").write_text("42", encoding="utf-8")
    assert "parses as a int" in arm(tmp_path)[0]


def test_the_legacy_filing_shape_is_not_judged(arm, tmp_path):
    (_dir(tmp_path) / "proposals.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_probe_shape_is_not_judged(arm, tmp_path):
    (_dir(tmp_path) / "b1_smallop_probe.json").write_text("[1, 2]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_json_file_is_not_a_receipt(arm, tmp_path):
    (_dir(tmp_path) / "notes.txt").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_directory_named_like_json_is_not_a_receipt(arm, tmp_path):
    (_dir(tmp_path) / "nested.json").mkdir()
    assert arm(tmp_path) == []


def test_a_calibration_directory_is_not_a_run(arm, tmp_path):
    (_dir(tmp_path, "aa_calibration") / "broken.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_retry_directory_is_judged(arm, tmp_path):
    (_dir(tmp_path, "111111-r2") / "no_gate.json").write_text("{", encoding="utf-8")
    assert len(arm(tmp_path)) == 1


def test_no_gate_directory_is_silent(arm, tmp_path):
    assert arm(tmp_path) == []


def test_every_broken_receipt_is_reported(arm, tmp_path):
    gate = _dir(tmp_path)
    (gate / "a.json").write_text("{", encoding="utf-8")
    (gate / "b.json").write_text("[]", encoding="utf-8")
    assert len(arm(tmp_path)) == 2


def test_receipts_are_reported_in_name_order(arm, tmp_path):
    gate = _dir(tmp_path)
    (gate / "b.json").write_text("{", encoding="utf-8")
    (gate / "a.json").write_text("{", encoding="utf-8")
    found = arm(tmp_path)
    assert found[0].endswith("/a.json does not parse as JSON (JSONDecodeError)")


def test_the_arm_is_wired_into_the_gate_list(arm):
    text = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    name = "bad_gate_receipts_parse_as_objects"
    assert text.count(f"{name} = {ARM}(root)") == 1
    assert text.count(f'"; ".join({name})') == 1


def test_the_archive_is_green_under_this_arm(arm):
    assert arm(ROOT) == []


def test_the_exemption_list_holds_only_the_two_documented_shapes(arm):
    mod = _module()
    assert mod.RECEIPTS_FILED_AS_LISTS == frozenset({"proposals.json", "b1_smallop_probe.json"})
