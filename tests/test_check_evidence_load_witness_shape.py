"""A153: the machine-load witnesses a comparison records must be triples."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

TRIPLE = [6.7, 7.5, 13.2]


def _repo(tmp_path, loadavg=None, prov=None, sub="repo"):
    repo = tmp_path / sub
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    data = {"kind": "gate", "run_id": "001001"}
    if loadavg is not _DROP:
        data["loadavg"] = TRIPLE if loadavg is None else loadavg
    p = prov if prov is not None else {}
    if p is not _DROP:
        data["provenance"] = dict(p)
    (g / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    return repo


class _Drop(object):
    pass


_DROP = _Drop()


def _scan(repo):
    rep, counts = [], []
    ce.check_load_witness_shape(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_triple_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_scalar_load_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, loadavg=6.7))
    assert len(rep) == 1
    assert "A153-load-witness-shape" in rep[0]["check"]
    assert counts == [1, 1, 1]


def test_a_two_element_list_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, loadavg=[6.7, 7.5]))
    assert len(rep) == 1
    assert counts == [1, 1, 1]


def test_a_negative_reading_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, loadavg=[6.7, -1.0, 13.2]))
    assert len(rep) == 1
    assert counts == [1, 1, 1]


def test_a_string_reading_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, loadavg=["6.7", "7.5", "13.2"]))
    assert len(rep) == 1
    assert counts == [1, 1, 1]


def test_the_env_pair_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, prov={"env_start": TRIPLE, "env_end": TRIPLE}))
    assert rep == []
    assert counts == [1, 3, 0]


def test_a_lone_env_start_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, prov={"env_start": TRIPLE}))
    assert len(rep) == 1
    assert "env_start/env_end" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_lone_env_end_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, prov={"env_end": TRIPLE}))
    assert len(rep) == 1
    assert counts == [1, 2, 1]


def test_a_malformed_env_snapshot_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, prov={"env_start": TRIPLE, "env_end": "high"}))
    assert len(rep) == 1
    assert "env_end" in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_a_file_with_no_witness_is_not_read(tmp_path):
    rep, counts = _scan(_repo(tmp_path, loadavg=_DROP, prov={"argv": []}))
    assert rep == []
    assert counts == [0, 0, 0]
