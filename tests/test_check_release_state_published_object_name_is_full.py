"""Tests for the published-object-name arm: names are full object names."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_published_suite_names_full_object_names_unbound

HEAD = "d4828e1450edb0b7e0858dee243900fc5d351e29"
TREE = "b1c0ffee" + "0" * 32


def write_record(root: Path, run_id: str, published: object) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    path = gates / "pytest.json"
    path.write_text(json.dumps({"passed": 1, "published": published}), encoding="utf-8")
    return path


def test_full_object_names_are_silent(tmp_path: Path) -> None:
    write_record(tmp_path, "041008", {"final_head": HEAD, "final_tree": TREE})
    assert arm(tmp_path) == []


def test_no_published_block_is_silent(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "041008"
    gates.mkdir(parents=True)
    (gates / "pytest.json").write_text(json.dumps({"passed": 1}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_empty_published_block_is_silent(tmp_path: Path) -> None:
    write_record(tmp_path, "041008", {})
    assert arm(tmp_path) == []


def test_an_abbreviated_head_is_reported(tmp_path: Path) -> None:
    write_record(tmp_path, "041008", {"final_head": HEAD[:10], "final_tree": TREE})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "final_head" in bad[0]
    assert "041008" in bad[0]


def test_an_abbreviated_tree_is_reported(tmp_path: Path) -> None:
    write_record(tmp_path, "041008", {"final_head": HEAD, "final_tree": TREE[:7]})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "final_tree" in bad[0]


def test_an_uppercase_name_is_reported(tmp_path: Path) -> None:
    write_record(tmp_path, "041008", {"final_head": HEAD.upper()})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "final_head" in bad[0]


def test_a_placeholder_is_reported(tmp_path: Path) -> None:
    write_record(tmp_path, "041008", {"final_head": "HEAD", "final_tree": "TREE"})
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert any("final_head" in b for b in bad)
    assert any("final_tree" in b for b in bad)


def test_a_non_text_name_is_reported(tmp_path: Path) -> None:
    write_record(tmp_path, "041008", {"final_head": 4828})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "final_head" in bad[0]


def test_a_null_name_is_not_judged(tmp_path: Path) -> None:
    write_record(tmp_path, "041008", {"final_head": None, "final_tree": TREE})
    assert arm(tmp_path) == []


def test_the_lone_head_is_read_on_its_own(tmp_path: Path) -> None:
    write_record(tmp_path, "041008", {"final_head": HEAD})
    assert arm(tmp_path) == []


def test_the_lone_tree_is_read_on_its_own(tmp_path: Path) -> None:
    write_record(tmp_path, "041008", {"final_tree": TREE})
    assert arm(tmp_path) == []


def test_a_bad_tree_is_reported_beside_a_good_head(tmp_path: Path) -> None:
    write_record(tmp_path, "041008", {"final_head": HEAD, "final_tree": TREE.upper()})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "final_tree" in bad[0]


def test_a_non_object_published_block_is_skipped(tmp_path: Path) -> None:
    write_record(tmp_path, "041008", ["final_head"])
    assert arm(tmp_path) == []


def test_a_non_object_record_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "041008"
    gates.mkdir(parents=True)
    (gates / "pytest.json").write_text("[1, 2]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_gates_tree_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_every_record_is_read(tmp_path: Path) -> None:
    write_record(tmp_path, "041008", {"final_head": HEAD, "final_tree": TREE})
    write_record(tmp_path, "044520", {"final_head": HEAD, "final_tree": TREE})
    assert arm(tmp_path) == []


def test_each_bad_record_is_reported_once(tmp_path: Path) -> None:
    write_record(tmp_path, "041008", {"final_head": HEAD[:8]})
    write_record(tmp_path, "044520", {"final_head": "unknown"})
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert any("041008" in b for b in bad)
    assert any("044520" in b for b in bad)


def test_the_arm_is_wired_into_the_report(tmp_path: Path) -> None:
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    wire = "    bad_a_published_suite_names_full_object_names = _a_published_suite_names_full_object_names_unbound(root)\n"
    assert source.count(wire) == 1
    assert (
        "not bad_a_published_suite_names_full_object_names, "
        '"a published suite names an object that is not a full git object name'
    ) in source
