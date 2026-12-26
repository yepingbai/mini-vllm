"""Tests for the version-label arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _version_index_label_is_its_rank_unbound as arm  # noqa: E402


def _write(root: Path, entries) -> None:
    v = root / "benchmarks" / "results" / "versions"
    v.mkdir(parents=True, exist_ok=True)
    (v / "index.json").write_text(json.dumps({"versions": entries}), encoding="utf-8")


def test_no_index_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_one_entry_labelled_v001_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [{"version": "v001"}])
    assert arm(tmp_path) == []


def test_a_chain_labelled_in_order_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [{"version": "v001"}, {"version": "v002"}, {"version": "v003"}])
    assert arm(tmp_path) == []


def test_an_empty_chain_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [])
    assert arm(tmp_path) == []


def test_the_first_entry_labelled_v002_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [{"version": "v002"}])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "entry 1" in rows[0]
    assert "v001" in rows[0] and "v002" in rows[0]


def test_a_shifted_chain_names_the_shifted_entry(tmp_path: Path) -> None:
    _write(tmp_path, [{"version": "v001"}, {"version": "v003"}, {"version": "v003"}])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "entry 2" in rows[0]
    assert "v002" in rows[0]


def test_a_label_that_lost_its_padding_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [{"version": "v1"}])
    assert len(arm(tmp_path)) == 1


def test_a_label_without_the_prefix_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [{"version": "001"}])
    assert len(arm(tmp_path)) == 1


def test_a_repeated_label_is_reported_at_the_second_slot(tmp_path: Path) -> None:
    _write(tmp_path, [{"version": "v001"}, {"version": "v001"}])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "entry 2" in rows[0]


def test_a_chain_past_v009_keeps_three_digits(tmp_path: Path) -> None:
    entries = [{"version": f"v{n:03d}"} for n in range(1, 12)]
    _write(tmp_path, entries)
    assert arm(tmp_path) == []


def test_a_four_digit_label_is_reported(tmp_path: Path) -> None:
    entries = [{"version": f"v{n:03d}"} for n in range(1, 10)] + [{"version": "v0010"}]
    _write(tmp_path, entries)
    assert len(arm(tmp_path)) == 1


def test_an_entry_without_a_label_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [{"run_id": "a"}, {"version": "v002"}])
    assert arm(tmp_path) == []


def test_a_non_string_label_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [{"version": 1}])
    assert arm(tmp_path) == []


def test_a_non_dict_entry_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, ["junk"])
    assert arm(tmp_path) == []


def test_an_unreadable_index_is_out_of_scope(tmp_path: Path) -> None:
    v = tmp_path / "benchmarks" / "results" / "versions"
    v.mkdir(parents=True)
    (v / "index.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_index_without_a_version_list_is_out_of_scope(tmp_path: Path) -> None:
    v = tmp_path / "benchmarks" / "results" / "versions"
    v.mkdir(parents=True)
    (v / "index.json").write_text(json.dumps({"latest": "v011"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_index_label_is_its_rank_unbound(root)" in text
    assert "bad_version_index_label_is_its_rank" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a version index entry is not labelled with its rank in the chain" in text
