"""A168: the machine and command a gate ran under are recorded twice."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

PROV = {
    "argv": ["python", "scripts/run_gate.py", "--rounds", "4"],
    "cpu_count": 8,
    "env_start": {"loadavg": [0.4, 0.5, 0.6], "python": "3.11.6"},
    "env_end": {"loadavg": [0.5, 0.5, 0.6]},
    "torch": "2.15.0+cpu",
}


class _Drop(object):
    pass


_DROP = _Drop()


def _prov(changes=None):
    prov = json.loads(json.dumps(PROV))
    for path, value in (changes or {}).items():
        keys = path.split(".")
        node = prov
        for key in keys[:-1]:
            node = node[key]
        node[keys[-1]] = value
    return prov


def _repo(tmp_path, seen=None, named=None, row=True):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    data = {"kind": "gate_comparison", "run_id": "001001", "passed": False}
    if seen is not _DROP:
        data["provenance"] = _prov() if seen is None else seen
    record = {"kind": "gate", "run_id": "001001", "decision": "rejected"}
    if named is not _DROP:
        record["provenance"] = _prov() if named is None else named
    (g / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    if row:
        (ledger / "001001.json").write_text(json.dumps(record), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_provenance_identity(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_identical_provenance_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    # argv, torch, cpu_count, env_start.loadavg, env_start.python, env_end.loadavg
    assert counts == [1, 6, 0]


def test_a_drifted_cpu_count_is_reported(tmp_path):
    named = _prov({"cpu_count": 16})
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 1
    assert "A168-provenance-identity" in rep[0]["check"]
    assert "cpu_count" in rep[0]["msg"]
    assert counts == [1, 6, 1]


def test_a_drifted_argv_is_reported(tmp_path):
    named = _prov({"argv": ["python", "scripts/run_gate.py", "--rounds", "2"]})
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 1
    assert "argv" in rep[0]["msg"]
    assert counts == [1, 6, 1]


def test_a_drifted_nested_witness_is_reported(tmp_path):
    seen = _prov({"env_start.loadavg": [3.0, 0.5, 0.6]})
    rep, counts = _scan(_repo(tmp_path, seen=seen))
    assert len(rep) == 1
    assert "env_start.loadavg" in rep[0]["msg"]
    assert counts == [1, 6, 1]


def test_a_list_leaf_is_compared_whole(tmp_path):
    # ``loadavg`` is a list and therefore one claim, not three toleranced numbers
    named = _prov({"env_end.loadavg": [0.5 + 1e-12, 0.5, 0.6]})
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 1
    assert "env_end.loadavg" in rep[0]["msg"]
    assert counts == [1, 6, 1]


def test_several_drifted_leaves_are_one_finding(tmp_path):
    named = _prov({"cpu_count": 16, "torch": "2.16.0+cpu"})
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 1
    assert counts == [1, 6, 2]


def test_a_missing_row_leaf_is_not_a_claim(tmp_path):
    named = _prov()
    named.pop("torch", None)
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert rep == []
    assert counts == [1, 5, 0]


def test_a_comparison_without_provenance_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, seen=_DROP))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_row_without_provenance_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, named=_DROP))
    assert rep == []
    assert counts == [1, 0, 0]


def test_the_finding_cites_the_provenance_block(tmp_path):
    rep, _ = _scan(_repo(tmp_path, named=_prov({"cpu_count": 16})))
    assert rep[0]["path"].endswith("comparison.json")
    assert rep[0]["line"]
