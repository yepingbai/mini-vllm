"""A166: the thresholds a comparison was judged by are the ones its row files."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CONFIG = {
    "threads": 8,
    "reps": 1,
    "rounds": 4,
    "cases": ["decode_b8", "decode_b1", "prefill_512"],
    "min_perf_index": 1.03,
    "max_cv": 0.08,
    "floors": {"decode_b1": 0.98, "decode_b8": 0.98, "prefill_512": 0.95},
    "consistency": {"enforced": True, "rule": "median"},
    "golden": "benchmarks/golden/golden.json",
    "accuracy": True,
}


class _Drop(object):
    pass


_DROP = _Drop()


def _config(changes=None):
    config = json.loads(json.dumps(CONFIG))
    for path, value in (changes or {}).items():
        keys = path.split(".")
        node = config
        for key in keys[:-1]:
            node = node[key]
        node[keys[-1]] = value
    return config


def _repo(tmp_path, seen=None, named=None, row=True):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    data = {"kind": "gate_comparison", "run_id": "001001", "passed": False}
    if seen is not _DROP:
        data["config"] = _config() if seen is None else seen
    record = {"kind": "gate", "run_id": "001001", "decision": "rejected"}
    if named is not _DROP:
        record["config"] = _config() if named is None else named
    (g / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    if row:
        (ledger / "001001.json").write_text(json.dumps(record), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_config_identity(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_identical_configs_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 11, 0]


def test_a_looser_row_floor_is_reported(tmp_path):
    named = _config({"floors.decode_b8": 0.95})
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 1
    assert "A166-config-identity" in rep[0]["check"]
    assert "floors.decode_b8" in rep[0]["msg"]
    assert counts == [1, 11, 1]


def test_a_lower_row_perf_index_is_reported(tmp_path):
    named = _config({"min_perf_index": 1.0})
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 1
    assert counts == [1, 11, 1]


def test_a_wider_row_cv_ceiling_is_reported(tmp_path):
    seen = _config({"max_cv": 0.2})
    rep, counts = _scan(_repo(tmp_path, seen=seen))
    assert len(rep) == 1
    assert "max_cv" in rep[0]["msg"]
    assert counts == [1, 11, 1]


def test_a_different_case_list_is_one_claim(tmp_path):
    named = _config({"cases": ["decode_b8", "decode_b1"]})
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 1
    assert "cases" in rep[0]["msg"]
    assert counts == [1, 11, 1]


def test_floating_point_noise_is_not_drift(tmp_path):
    named = _config({"min_perf_index": 1.03 + 1e-12})
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert rep == []
    assert counts == [1, 11, 0]


def test_a_missing_row_leaf_is_not_a_claim(tmp_path):
    named = _config()
    named.pop("reps", None)
    rep, counts = _scan(_repo(tmp_path, seen=_config({"reps": 2}), named=named))
    assert rep == []
    assert counts == [1, 10, 0]


def test_a_comparison_without_a_config_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, seen=_DROP))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_row_without_a_config_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, named=_DROP))
    assert rep == []
    assert counts == [1, 0, 0]


def test_the_finding_cites_the_config_block(tmp_path):
    rep, _ = _scan(_repo(tmp_path, named=_config({"max_cv": 0.2})))
    assert rep[0]["path"].endswith("comparison.json")
    assert rep[0]["line"]
