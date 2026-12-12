"""A196 -- env.json's own CPU and KV geometry must close."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

ENV = {"cpus": {"logical": 32, "affinity": 32, "physical": 16},
       "extra": {"kvcache": {"block_size": 32, "num_blocks": 128, "tokens_capacity": 4096}}}


def _scan(tmp_path, env=ENV):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    if env is not None:
        (results / "env.json").write_text(json.dumps(env), encoding="utf-8")
    rep = []
    counts = []
    ce.check_env_geometry(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_coherent_snapshot_is_clean(tmp_path):
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 3, 0]


def test_more_physical_cores_than_logical_fires(tmp_path):
    env = json.loads(json.dumps(ENV))
    env["cpus"]["physical"] = 64
    rep, counts = _scan(tmp_path, env=env)
    assert counts == [1, 3, 1]
    assert rep[0]["check"] == "A196-env-geometry"
    assert rep[0]["level"] == "WARN"
    assert "physical cores=64" in rep[0]["msg"]
    assert rep[0]["path"].endswith("env.json")


def test_affinity_above_logical_fires(tmp_path):
    env = json.loads(json.dumps(ENV))
    env["cpus"]["affinity"] = 64
    rep, counts = _scan(tmp_path, env=env)
    assert counts == [1, 3, 1]
    assert "affinity=64" in rep[0]["msg"]


def test_more_affinity_than_logical_is_the_only_claim(tmp_path):
    env = json.loads(json.dumps(ENV))
    env["cpus"]["affinity"] = 8
    rep, counts = _scan(tmp_path, env=env)
    assert rep == []
    assert counts == [1, 3, 0]


def test_kv_capacity_must_be_its_geometry(tmp_path):
    env = json.loads(json.dumps(ENV))
    env["extra"]["kvcache"]["tokens_capacity"] = 4000
    rep, counts = _scan(tmp_path, env=env)
    assert counts == [1, 3, 1]
    assert "tokens_capacity=4000" in rep[0]["msg"]


def test_kv_capacity_boundary_product_is_clean(tmp_path):
    env = json.loads(json.dumps(ENV))
    env["extra"]["kvcache"].update({"block_size": 16, "num_blocks": 256,
                                    "tokens_capacity": 4096})
    rep, counts = _scan(tmp_path, env=env)
    assert rep == []
    assert counts == [1, 3, 0]


def test_missing_kv_block_leaves_the_cpu_claims(tmp_path):
    env = dict(ENV)
    env["extra"] = {}
    rep, counts = _scan(tmp_path, env=env)
    assert rep == []
    assert counts == [1, 2, 0]


def test_missing_cpus_block_leaves_the_kv_claim(tmp_path):
    env = {"extra": ENV["extra"]}
    rep, counts = _scan(tmp_path, env=env)
    assert rep == []
    assert counts == [1, 1, 0]


def test_string_numbers_are_not_geometry(tmp_path):
    env = json.loads(json.dumps(ENV))
    env["extra"]["kvcache"]["num_blocks"] = "128"
    rep, counts = _scan(tmp_path, env=env)
    assert rep == []
    assert counts == [1, 2, 0]


def test_boolean_is_not_a_count(tmp_path):
    env = json.loads(json.dumps(ENV))
    env["cpus"]["physical"] = True
    rep, counts = _scan(tmp_path, env=env)
    assert rep == []
    assert counts == [1, 2, 0]


def test_missing_env_is_quiet(tmp_path):
    rep, counts = _scan(tmp_path, env=None)
    assert rep == []
    assert counts == [0, 0, 0]


def test_unreadable_env_is_quiet(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True)
    (results / "env.json").write_text('{"cpus": ', encoding="utf-8")
    rep = []
    counts = []
    ce.check_env_geometry(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0]
