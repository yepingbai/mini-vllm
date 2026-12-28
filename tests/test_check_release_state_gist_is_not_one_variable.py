"""A receipt's gist cannot double as the sentence naming its one variable."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from check_release_state import (  # noqa: E402
    _a_receipt_does_not_put_its_gist_in_its_one_variable_unbound as arm,
)


def _receipt(root: Path, run: str, lever=None, gist=None, name="no_gate.json"):
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    body = {}
    if lever is not None:
        body["one_variable"] = lever
    if gist is not None:
        body["gist"] = gist
    gate.joinpath(name).write_text(json.dumps(body), encoding="utf-8")
    return gate


def test_distinct_slots_report_nothing(tmp_path):
    _receipt(tmp_path, "120000", "the sampler's top-k scan", "a sampled token is chosen from the same set")
    assert arm(tmp_path) == []


def test_repeated_sentence_is_reported(tmp_path):
    _receipt(tmp_path, "120000", "the sampler's top-k scan", "the sampler's top-k scan")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "120000" in bad[0]


def test_message_names_the_repeated_sentence(tmp_path):
    _receipt(tmp_path, "120000", "the sampler's top-k scan", "the sampler's top-k scan")
    bad = arm(tmp_path)
    assert "the sampler's top-k scan" in bad[0]
    assert "one_variable" in bad[0]


def test_surrounding_whitespace_does_not_hide_a_repeat(tmp_path):
    _receipt(tmp_path, "120000", "  the sampler's top-k scan  ", "the sampler's top-k scan")
    assert len(arm(tmp_path)) == 1


def test_case_difference_is_a_different_sentence(tmp_path):
    _receipt(tmp_path, "120000", "The sampler's top-k scan", "the sampler's top-k scan")
    assert arm(tmp_path) == []


def test_missing_gist_is_skipped(tmp_path):
    _receipt(tmp_path, "120000", "the sampler's top-k scan", None)
    assert arm(tmp_path) == []


def test_missing_one_variable_is_skipped(tmp_path):
    _receipt(tmp_path, "120000", None, "a sampled token is chosen from the same set")
    assert arm(tmp_path) == []


def test_empty_gist_is_skipped(tmp_path):
    _receipt(tmp_path, "120000", "the sampler's top-k scan", "   ")
    assert arm(tmp_path) == []


def test_empty_one_variable_is_skipped(tmp_path):
    _receipt(tmp_path, "120000", "", "a sampled token is chosen from the same set")
    assert arm(tmp_path) == []


def test_non_text_gist_is_skipped(tmp_path):
    _receipt(tmp_path, "120000", "the sampler's top-k scan", ["a", "list"])
    assert arm(tmp_path) == []


def test_non_text_one_variable_is_skipped(tmp_path):
    _receipt(tmp_path, "120000", {"a": "map"}, "a sampled token is chosen from the same set")
    assert arm(tmp_path) == []


def test_gate_receipt_is_read_too(tmp_path):
    _receipt(tmp_path, "120000", "the sampler's top-k scan", "the sampler's top-k scan", name="gate.json")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "gate.json" in bad[0]


def test_two_receipts_only_the_repeating_one_is_reported(tmp_path):
    _receipt(tmp_path, "120000", "the sampler's top-k scan", "the sampler's top-k scan")
    _receipt(tmp_path, "130000", "the paged slab's stride", "the paged slab walks one page further")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "120000" in bad[0]
    assert "130000" not in bad[0]


def test_receipt_without_either_slot_is_skipped(tmp_path):
    _receipt(tmp_path, "120000")
    assert arm(tmp_path) == []


def test_gates_directory_absent_reports_nothing(tmp_path):
    assert arm(tmp_path) == []
