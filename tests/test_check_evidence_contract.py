"""A20: a bundle's ``contract`` must match the row's recorded environment.

Every frozen bundle carries ``contract`` -- model, dtype, device, threads -- and
all four are writer constants typed in by ``version_snapshot``.  The accepted row
beside it does record the environment the gate ran in: ``model.path``,
``config.threads`` and ``provenance.torch_version`` (a ``+cpu`` wheel tag).  No
arm read them together, so a bundle could claim eight threads over a row that ran
with four.

A20 requires the four keys to be stated at all, then binds model, threads and
device.  ``dtype``'s VALUE stays unbound on purpose: the row records no dtype at
all, so it remains the writer's assertion and the arm says so rather than
inventing a witness.  A row predating ``config``/``provenance`` (v001-v007) is
counted as legacy, not accused.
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
    assert counts == [1, 1, 1, 0, 0]


def test_a_contract_claiming_more_threads_than_the_row_ran_is_a_drift(tmp_path):
    tree = _tree(tmp_path, contract={"model": "Qwen3-0.6B", "dtype": "float32",
                                     "device": "cpu", "threads": 16})

    rep, counts = _scan(tree)

    bad = [f for f in rep if f["check"] == "A20-contract-drift"]
    assert len(bad) == 1
    assert "16" in bad[0]["msg"] and "8" in bad[0]["msg"]
    assert counts == [1, 1, 0, 0, 0]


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
    assert counts == [1, 0, 0, 1, 0]


def test_a_manifest_without_a_contract_object_is_silent_but_a_missing_key_is_not(tmp_path):
    # Two eras are distinguished: no contract object at all is the pre-contract
    # archive and stays legacy (A13 owns a manifest that should have one), while
    # a contract that omits one of its four keys is now accused -- deleting
    # contract.dtype from a real bundle used to leave the run byte-identically
    # green.
    whole = _tree(tmp_path / "whole")
    bundle = whole / "results" / "versions" / "v900"
    (bundle / "manifest.json").write_text(json.dumps({"run_id": "900001"}, indent=1))
    rep_whole, counts_whole = _scan(whole)

    assert [f for f in rep_whole if f["check"].startswith("A20")] == []
    assert counts_whole == [1, 0, 0, 1, 0]

    key = _tree(tmp_path / "key", contract={"model": "Qwen3-0.6B",
                                            "device": "cpu", "threads": 8})
    rep_key, counts_key = _scan(key)

    bad = [f for f in rep_key if f["check"] == "A20-contract-drift"]
    assert len(bad) == 1
    assert "dtype" in bad[0]["msg"] and "does not state" in bad[0]["msg"]
    # accused once, and not then also counted bindable or legacy
    assert counts_key == [1, 0, 0, 0, 1]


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


# --- threads is a number, not a repr -------------------------------------
# A bundle spells its contract by hand in JSON and a row's ``config`` comes
# from the gate's argv, so the same thread count can arrive as the text "8"
# over the integer 8.  A bare ``!=`` read that pair as drift and reported an
# ERROR, while A13 -- which compares the very same two values -- used
# ``_a13_float`` and stayed silent.  One file, two rules for one value; these
# three cases pin the single rule: numbers when both sides are numbers,
# literal equality only when a side is not.

def test_a_numeric_text_thread_over_an_int_row_is_not_a_drift(tmp_path):
    tree = _tree(tmp_path, contract={"model": "Qwen3-0.6B", "dtype": "float32",
                                     "device": "cpu", "threads": "8"})

    rep, counts = _scan(tree)

    assert [f for f in rep if f["check"].startswith("A20")] == []
    assert counts == [1, 1, 1, 0, 0]


def test_a_numeric_text_thread_that_really_differs_still_drifts(tmp_path):
    # the numeric rule must not swallow a genuine disagreement
    tree = _tree(tmp_path, contract={"model": "Qwen3-0.6B", "dtype": "float32",
                                     "device": "cpu", "threads": "4"})

    rep, counts = _scan(tree)

    bad = [f for f in rep if f["check"] == "A20-contract-drift"]
    assert len(bad) == 1
    assert "4" in bad[0]["msg"] and "8" in bad[0]["msg"]
    assert counts == [1, 1, 0, 0, 0]


def test_threads_that_do_not_parse_as_numbers_still_compare_literally(tmp_path):
    # neither side parses, so the pre-existing literal test stands
    tree = _tree(tmp_path,
                 contract={"model": "Qwen3-0.6B", "dtype": "float32",
                           "device": "cpu", "threads": "eight"},
                 row={"model": {"path": "/models/Qwen3-0.6B"},
                      "config": {"threads": "eight"},
                      "provenance": {"torch_version": "2.15.0+cpu"}})

    rep, counts = _scan(tree)

    assert [f for f in rep if f["check"].startswith("A20")] == []
    assert counts == [1, 1, 1, 0, 0]

    other = _tree(tmp_path / "other",
                  contract={"model": "Qwen3-0.6B", "dtype": "float32",
                            "device": "cpu", "threads": "eight"},
                  row={"model": {"path": "/models/Qwen3-0.6B"},
                       "config": {"threads": "8"},
                       "provenance": {"torch_version": "2.15.0+cpu"}})

    rep_other, _ = _scan(other)

    bad = [f for f in rep_other if f["check"] == "A20-contract-drift"]
    assert len(bad) == 1
