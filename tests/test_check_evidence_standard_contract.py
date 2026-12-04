"""A63: the release standard's frozen benchmark must be what the gates ran."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

DOC = """
| 项 | 值 |
| --- | --- |
| 模型 | `/m/models/Qwen3-0.6B` |
| dtype | float32 |
| 线程 | `torch=8`，`OMP=8`，`MKL=8`，`interop=1` |
| 场景 | `decode_b1`（128→16）、`decode_b8`（8×128→16）、`prefill_512`（512→1） |
"""

CASES = ["decode_b8", "decode_b1", "prefill_512"]


def _repo(tmp_path, doc=DOC, cases=None, threads=8, contract=None,
          name="132000"):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    (base / "docs").mkdir()
    (base / "docs" / "RELEASE_STANDARD.md").write_text(doc, encoding="utf-8")
    gate = base / "benchmarks" / "results" / "gates" / name
    gate.mkdir(parents=True)
    (gate / "comparison.json").write_text(json.dumps(
        {"config": {"threads": threads, "cases": cases or CASES}}))
    if contract is not None:
        ver = base / "benchmarks" / "results" / "versions" / "v001"
        ver.mkdir(parents=True)
        (ver / "manifest.json").write_text(json.dumps({"contract": contract}))
    return base / "benchmarks" / "ledger"


def _scan(root):
    rep, counts = [], []
    ce.check_standard_contract(rep, [str(root)], counts)
    return rep, counts


def test_matching_gate_is_quiet(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 0, 0]


def test_other_case_list_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cases=["decode_b8", "decode_b1"]))
    assert len(rep) == 1
    assert rep[0]["check"] == "A63-standard-contract-drift"
    assert rep[0]["level"] == "WARN"
    assert "cases" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_other_thread_count_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, threads=16))
    assert len(rep) == 1
    assert "threads: gate=16 standard=8" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_bundle_with_other_dtype_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, contract={
        "model": "Qwen3-0.6B", "dtype": "bfloat16", "threads": 8}))
    assert len(rep) == 1
    assert "dtype" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_bundle_matching_the_standard_is_quiet(tmp_path):
    rep, counts = _scan(_repo(tmp_path, contract={
        "model": "/opt/Qwen3-0.6B", "dtype": "float32", "threads": 8}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_document_without_the_table_is_quiet(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc="# nothing here\n"))
    assert rep == []
    assert counts == [0, 0, 0]
