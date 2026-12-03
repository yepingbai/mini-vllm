"""A20: a bundle's ``contract`` must match the row's recorded environment.

Every frozen bundle carries ``contract`` -- model, dtype, device, threads -- and
all four are writer constants typed in by ``version_snapshot``.  The accepted row
beside it does record the environment the gate ran in: ``model.path``,
``config.threads`` and ``provenance.torch_version`` (a ``+cpu`` wheel tag).  No
arm read them together, so a bundle could claim eight threads over a row that ran
with four.

A20 binds model, threads and device.  ``dtype`` stays unbound on purpose: the row
records no dtype at all, so it remains the writer's assertion and the arm says so
rather than inventing a witness.  A row predating ``config``/``provenance``
(v001-v007) is counted as legacy, not accused.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402


def _tree(tmp_path: Path, contract=None, row=None, run_id="900001", version="v900") -> Path:
    manifest = {
        "run_id": run_id,
        "version": version,
        "contract": contract if contract is not None else {
            "model": "Qwen3-0.6B", "dtype": "float32", "device": "cpu", "threads": 8},
    }
    bundle = tmp_path / "benchmarks" / "results" / "versions" / version
    ledger = tmp_path / "benchmarks" / "ledger"
    bundle.mkdir(parents=True, exist_ok=True)
    ledger.mkdir(parents=True, exist_ok=True)
    (bundle / "manifest.json").write_text(json.dumps(manifest, indent=1))
    if row is None:
        row = {
            "model": {"path": "/models/Qwen3-0.6B", "sha256": "ab"},
            "config": {"threads": 8},
            "provenance": {"torch_version": "2.15.0+cpu"},
        }
    (ledger / f"{run_id}.json").write_text(json.dumps(row, indent=1))
    return tmp_path / "benchmarks"


def _scan(tree: Path):
    rep, counts = [], []
    ce.check_bundle_contract(rep, [str(tree)], counts)
    return rep, counts


def test_a_contract_that_matches_its_row_is_bound(tmp_path):
    tree = _tree(tmp_path)

    rep, counts = _scan(tree)

    assert [f for f in rep if f["check"].startswith("A20")] == []
    assert counts == [1, 1, 1, 0]


def test_a_contract_claiming_more_threads_than_the_row_ran_is_a_drift(tmp_path):
    tree = _tree(tmp_path, contract={"model": "Qwen3-0.6B", "dtype": "float32",
                                     "device": "cpu", "threads": 16})

    rep, counts = _scan(tree)

    bad = [f for f in rep if f["check"] == "A20-contract-drift"]
    assert len(bad) == 1
    assert "16" in bad[0]["msg"] and "8" in bad[0]["msg"]
    assert counts == [1, 1, 0, 0]


def test_a_contract_naming_another_model_is_a_drift(tmp_path):
    tree = _tree(tmp_path, contract={"model": "Qwen3-8B", "dtype": "float32",
                                     "device": "cpu", "threads": 8})

    rep, _ = _scan(tree)

    bad = [f for f in rep if f["check"] == "A20-contract-drift"]
    assert len(bad) == 1
    assert "Qwen3-8B" in bad[0]["msg"]


def test_a_gpu_device_over_a_cpu_wheel_is_a_drift(tmp_path):
    tree = _tree(tmp_path, contract={"model": "Qwen3-0.6B", "dtype": "float32",
                                     "device": "cuda", "threads": 8})

    rep, _ = _scan(tree)

    bad = [f for f in rep if f["check"] == "A20-contract-drift"]
    assert len(bad) == 1
    assert "cuda" in bad[0]["msg"] and "+cpu" in bad[0]["msg"]


def test_dtype_is_left_unbound_and_never_accused(tmp_path):
    # the row records no dtype, so a wrong one here is not this arm's finding
    tree = _tree(tmp_path, contract={"model": "Qwen3-0.6B", "dtype": "bfloat16",
                                     "device": "cpu", "threads": 8})

    rep, counts = _scan(tree)

    assert [f for f in rep if f["check"].startswith("A20")] == []
    assert counts[2] == 1


def test_a_row_predating_config_and_provenance_is_counted_not_accused(tmp_path):
    tree = _tree(tmp_path, row={"model": {"path": "/models/other"}})

    rep, counts = _scan(tree)

    assert [f for f in rep if f["check"].startswith("A20")] == []
    assert counts == [1, 0, 0, 1]


def test_a_bundle_without_a_contract_is_not_accused(tmp_path):
    tree = _tree(tmp_path)
    bundle = tree / "results" / "versions" / "v900"
    (bundle / "manifest.json").write_text(json.dumps({"run_id": "900001"}, indent=1))

    rep, counts = _scan(tree)

    assert [f for f in rep if f["check"].startswith("A20")] == []
    assert counts == [1, 0, 0, 1]


def test_a_row_whose_config_names_no_threads_still_binds_model_and_device(tmp_path):
    tree = _tree(tmp_path, contract={"model": "Qwen3-8B", "dtype": "float32",
                                     "device": "cpu", "threads": 8},
                 row={"model": {"path": "/models/Qwen3-0.6B"}, "config": {},
                      "provenance": {"torch_version": "2.15.0+cpu"}})

    rep, counts = _scan(tree)

    bad = [f for f in rep if f["check"] == "A20-contract-drift"]
    assert len(bad) == 1
    assert "threads" not in bad[0]["msg"]
    assert counts[1] == 1
