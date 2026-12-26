"""A68: an accuracy verdict must be measured against the committed golden."""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

MODEL = "f" * 64
IDS = [12095, 13, 576]


def _accuracy(golden_sha="auto", model=MODEL, rows=None):
    rows = rows if rows is not None else [
        {"id": "acc-01", "prompt": "The capital of France is",
         "expected_token_ids": list(IDS), "exact": True, "first_mismatch": None},
    ]
    data = {"kind": "accuracy", "mode": "exact", "total": len(rows),
            "exact": len(rows), "passed": True, "cases": rows,
            "model_sha256": model}
    if golden_sha != "omit":
        data["golden_sha256"] = golden_sha
    return data


def _repo(tmp_path, data, golden=None):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    gates = base / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    golden_dir = base / "benchmarks" / "golden"
    golden_dir.mkdir(parents=True)
    g = golden if golden is not None else {
        "schema_version": 1,
        "model": {"path": "/model", "model_sha256": MODEL},
        "accuracy_cases": [
            {"id": "acc-01", "prompt": "The capital of France is",
             "prompt_token_ids": [785, 6722, 3], "expected_token_ids": list(IDS)},
        ],
    }
    blob = json.dumps(g, indent=1).encode("utf-8")
    (golden_dir / "golden.json").write_bytes(blob)
    d = gates / "120000"
    d.mkdir()
    if data.get("golden_sha256") == "auto":
        data["golden_sha256"] = hashlib.sha256(blob).hexdigest()
    (d / "accuracy.json").write_text(json.dumps(data), encoding="utf-8")
    return base / "benchmarks" / "ledger"


def _scan(root):
    rep, counts = [], []
    ce.check_accuracy_ground_truth(rep, [str(root)], counts)
    return rep, counts


def test_artifact_matching_the_golden_is_quiet(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _accuracy()))
    # golden digest + model digest + prompt + expected ids
    assert rep == []
    assert counts == [1, 4, 0]


def test_other_golden_digest_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _accuracy(golden_sha="0" * 64)))
    assert len(rep) == 1
    assert rep[0]["check"] == "A68-accuracy-ground-truth"
    assert rep[0]["level"] == "WARN"
    assert "golden_sha256" in rep[0]["msg"]
    assert counts == [1, 4, 1]


def test_other_model_digest_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _accuracy(model="a" * 64)))
    assert len(rep) == 1
    assert "ran model" in rep[0]["msg"]
    assert counts == [1, 4, 1]


def test_expected_ids_the_golden_does_not_hold_are_flagged(tmp_path):
    rows = [{"id": "acc-01", "prompt": "The capital of France is",
             "expected_token_ids": [1, 2, 3], "exact": True,
             "first_mismatch": None}]
    rep, counts = _scan(_repo(tmp_path, _accuracy(rows=rows)))
    assert len(rep) == 1
    assert "expects token ids the golden does not hold" in rep[0]["msg"]
    assert counts == [1, 4, 1]


def test_prompt_the_golden_does_not_hold_is_flagged(tmp_path):
    rows = [{"id": "acc-01", "prompt": "something else",
             "expected_token_ids": list(IDS), "exact": True,
             "first_mismatch": None}]
    rep, counts = _scan(_repo(tmp_path, _accuracy(rows=rows)))
    assert len(rep) == 1
    assert "prompt the golden does not" in rep[0]["msg"]
    assert counts == [1, 4, 1]


def test_case_the_golden_does_not_define_is_skipped(tmp_path):
    rows = [{"id": "acc-99", "prompt": "x", "expected_token_ids": [1],
             "exact": True, "first_mismatch": None}]
    rep, counts = _scan(_repo(tmp_path, _accuracy(rows=rows)))
    assert rep == []
    assert counts == [1, 2, 0]


def test_missing_golden_is_quiet(tmp_path):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    gates = base / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    d = gates / "120000"
    d.mkdir()
    (d / "accuracy.json").write_text(json.dumps(_accuracy()), encoding="utf-8")
    rep, counts = [], []
    ce.check_accuracy_ground_truth(rep, [str(base / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0]
