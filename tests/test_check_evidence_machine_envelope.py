"""A195 -- the three snapshots of the machine must describe one machine."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

ENV = {"cpus": {"logical": 32, "affinity": 32, "physical": 16},
       "threads": {"torch": 16, "interop": 1},
       "kernel": "6.6.119-49.27.tl4.x86_64",
       "python": "3.11.6",
       "torch": "2.15.0+cpu"}
HW = {"logical_cpus": 32, "torch_threads": 16, "read_gbs": 62.7}
PLATFORM = "Linux-6.6.119-49.27.tl4.x86_64-x86_64-with-glibc2.38"
PROV = {"cpu_count": 32, "python_version": "3.11.6", "torch_version": "2.15.0+cpu",
        "platform": PLATFORM, "argv": ["run_gate.py"]}


def _scan(tmp_path, env=ENV, hw=HW, gates=None, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    if env is not None:
        (results / "env.json").write_text(json.dumps(env), encoding="utf-8")
    if hw is not None:
        (results / "hw.json").write_text(json.dumps(hw), encoding="utf-8")
    if gates is None:
        gates = {"111001": PROV}
    for name, provenance in gates.items():
        gdir = results / "gates" / name
        gdir.mkdir(parents=True, exist_ok=True)
        (gdir / "comparison.json").write_text(json.dumps({"provenance": provenance}),
                                              encoding="utf-8")
    rep = []
    counts = []
    ce.check_machine_envelope(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_matching_snapshots_are_clean(tmp_path):
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [2, 6, 0]


def test_hw_logical_cpu_drift_fires(tmp_path):
    hw = dict(HW, logical_cpus=64)
    rep, counts = _scan(tmp_path, hw=hw)
    assert counts == [2, 6, 1]
    assert rep[0]["check"] == "A195-machine-envelope"
    assert rep[0]["level"] == "WARN"
    assert "logical_cpus=64" in rep[0]["msg"]
    assert rep[0]["path"].endswith("hw.json")


def test_hw_torch_thread_drift_fires(tmp_path):
    hw = dict(HW, torch_threads=8)
    rep, counts = _scan(tmp_path, hw=hw)
    assert counts == [2, 6, 1]
    assert "torch_threads=8" in rep[0]["msg"]


def test_gate_cpu_count_drift_fires(tmp_path):
    prov = dict(PROV, cpu_count=16)
    rep, counts = _scan(tmp_path, gates={"111001": prov})
    assert counts == [2, 6, 1]
    assert "cpu_count=16" in rep[0]["msg"]
    assert rep[0]["path"].endswith(os.path.join("111001", "comparison.json"))


def test_gate_python_version_drift_fires(tmp_path):
    prov = dict(PROV, python_version="3.12.9")
    rep, counts = _scan(tmp_path, gates={"111001": prov})
    assert counts == [2, 6, 1]
    assert "python_version='3.12.9'" in rep[0]["msg"]


def test_gate_torch_version_drift_fires(tmp_path):
    prov = dict(PROV, torch_version="2.16.0+cpu")
    rep, counts = _scan(tmp_path, gates={"111001": prov})
    assert counts == [2, 6, 1]
    assert "torch_version='2.16.0+cpu'" in rep[0]["msg"]


def test_gate_kernel_drift_fires(tmp_path):
    prov = dict(PROV, platform="Linux-6.1.0-generic-x86_64-with-glibc2.38")
    rep, counts = _scan(tmp_path, gates={"111001": prov})
    assert counts == [2, 6, 1]
    assert "does not begin" in rep[0]["msg"]


def test_platform_suffix_is_not_a_claim(tmp_path):
    prov = dict(PROV, platform="Linux-6.6.119-49.27.tl4.x86_64-aarch64-with-glibc2.39")
    rep, counts = _scan(tmp_path, gates={"111001": prov})
    assert rep == []
    assert counts == [2, 6, 0]


def test_provenance_less_gate_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, gates={"111001": None})
    assert rep == []
    assert counts == [1, 2, 0]


def test_missing_env_is_quiet(tmp_path):
    rep, counts = _scan(tmp_path, env=None)
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_hw_leaves_the_gate_claims(tmp_path):
    rep, counts = _scan(tmp_path, hw=None)
    assert rep == []
    assert counts == [1, 4, 0]


def test_string_cpu_count_is_not_numeric_evidence(tmp_path):
    prov = dict(PROV, cpu_count="32")
    rep, counts = _scan(tmp_path, gates={"111001": prov})
    assert rep == []
    assert counts == [2, 5, 0]
