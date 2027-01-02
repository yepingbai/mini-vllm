"""A141: the golden a gate says it read must be the frozen one."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, golden="benchmarks/golden/golden.json", write_golden=True,
          sub="repo"):
    repo = tmp_path / sub
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "benchmarks" / "golden").mkdir(parents=True)
    if write_golden:
        (repo / "benchmarks" / "golden" / "golden.json").write_text(
            json.dumps({"schema_version": 1}), encoding="utf-8")
    d = repo / "benchmarks" / "results" / "gates" / "001000"
    d.mkdir(parents=True)
    config = {} if golden is None else {"golden": golden}
    (d / "comparison.json").write_text(json.dumps({"config": config}), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_gate_golden_pointer(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_relative_pointer_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_an_absolute_pointer_to_the_frozen_file_is_clean(tmp_path):
    repo = _repo(tmp_path)
    absolute = str(repo / "benchmarks" / "golden" / "golden.json")
    (repo / "benchmarks" / "results" / "gates" / "001000" / "comparison.json").write_text(
        json.dumps({"config": {"golden": absolute}}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_pointer_at_another_file_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, golden="benchmarks/golden/dev-golden.json"))
    assert len(rep) == 1
    assert "A141-gate-golden-pointer" in rep[0]["check"]
    assert "dev-golden.json" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_pointer_that_escapes_the_tree_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, golden="../../elsewhere/golden.json"))
    assert len(rep) == 1
    assert "elsewhere" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_comparison_without_a_pointer_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, golden=None))
    assert rep == []
    assert counts == [1, 0, 0]


def test_an_empty_pointer_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, golden="   "))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_missing_frozen_golden_makes_the_arm_silent(tmp_path):
    rep, counts = _scan(_repo(tmp_path, golden="benchmarks/golden/dev-golden.json",
                              write_golden=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_relative_pointer_with_a_dot_prefix_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, golden="./benchmarks/golden/golden.json"))
    assert rep == []
    assert counts == [1, 1, 0]
