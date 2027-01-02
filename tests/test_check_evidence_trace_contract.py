"""A190: a published trace must report the environment the release pins."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _summary(**kw):
    base = {"type": "summary", "scenario": "S1", "model": "Qwen3-0.6B",
            "dtype": "float32", "device": "cpu", "threads": 8, "wall_s": 2.0}
    base.update(kw)
    return base


def _trace(summary=None):
    return [summary if summary is not None else _summary()]


def _repo(tmp_path, traces=None, contract="default", raw=True):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    versions = repo / "benchmarks" / "results" / "versions"
    if contract is not None:
        (versions / "v001").mkdir(parents=True)
        body = ({"model": "Qwen3-0.6B", "dtype": "float32", "device": "cpu", "threads": 8}
                if contract == "default" else contract)
        (versions / "v001" / "manifest.json").write_text(
            json.dumps({"version": "v001", "contract": body}), encoding="utf-8")
        (versions / "index.json").write_text(
            json.dumps({"latest": "v001", "count": 1}), encoding="utf-8")
    if raw:
        d = repo / "benchmarks" / "results" / "raw"
        d.mkdir(parents=True)
        for name, records in (traces or {"T.jsonl": _trace()}).items():
            (d / name).write_text(
                "\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_trace_contract(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_contract_trace_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 3, 0]


def test_a_lower_precision_trace_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"T.jsonl": _trace(_summary(dtype="bfloat16"))}))
    assert len(rep) == 1
    assert "A190-trace-contract" in rep[0]["check"]
    assert "bfloat16" in rep[0]["msg"]


def test_another_model_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"T.jsonl": _trace(_summary(model="Qwen2-0.5B"))}))
    assert len(rep) == 1
    assert "Qwen2-0.5B" in rep[0]["msg"]


def test_another_device_family_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"T.jsonl": _trace(_summary(device="cuda"))}))
    assert len(rep) == 1
    assert "device='cuda'" in rep[0]["msg"]


def test_the_http_transport_label_is_admitted(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace(_summary(device="cpu+http"))}))
    assert rep == []
    assert counts == [1, 3, 0]


def test_the_thread_count_is_not_compared(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace(_summary(threads=32))}))
    assert rep == []
    assert counts == [1, 3, 0]


def test_a_repo_without_a_version_snapshot_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, contract=None))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_manifest_without_a_contract_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, contract={}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_summary_missing_a_field_still_checks_the_rest(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace(_summary(model=None))}))
    assert rep == []
    assert counts == [1, 2, 0]


def test_two_traces_accumulate(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"A.jsonl": _trace(), "B.jsonl": _trace()}))
    assert rep == []
    assert counts == [2, 6, 0]


def test_a_repo_without_raw_traces_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, raw=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_broken_index_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "versions" / "index.json").write_text("{", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
