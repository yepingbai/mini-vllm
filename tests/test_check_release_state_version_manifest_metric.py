"""A version snapshot must publish the number its own row published.

11 manifests, every one stating exactly its row's ``perf_index``.  The pins hold
an honest snapshot green and a headline its ledger row does not support red, and
leave a snapshot without a number unjudged.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _row(root, run, index):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run, "decision": "accepted"}
    if index is not None:
        body["perf_index"] = index
    (ledger / f"{run}.json").write_text(json.dumps(body))


def _manifest(root, version, run, index):
    folder = Path(root) / "benchmarks" / "results" / "versions" / version
    folder.mkdir(parents=True, exist_ok=True)
    body = {"version": version, "run_id": run}
    if index is not None:
        body["perf_index"] = index
    (folder / "manifest.json").write_text(json.dumps(body))


def test_an_honest_snapshot_is_green(tmp_path):
    _row(tmp_path, "120000", 1.0969)
    _manifest(tmp_path, "v001", "120000", 1.0969)
    assert crs._version_manifest_metric_unbound(tmp_path) == []


def test_a_different_headline_is_red(tmp_path):
    _row(tmp_path, "120001", 1.0969)
    _manifest(tmp_path, "v002", "120001", 1.1000)
    bad = crs._version_manifest_metric_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("versions/v002:")


def test_the_text_names_both_numbers_and_the_run(tmp_path):
    _row(tmp_path, "120002", 1.0)
    _manifest(tmp_path, "v003", "120002", 1.03)
    text = crs._version_manifest_metric_unbound(tmp_path)[0]
    assert "1.030000" in text and "1.000000" in text and "120002" in text


def test_float_noise_inside_the_tolerance_is_green(tmp_path):
    _row(tmp_path, "120003", 1.0969167441521719)
    _manifest(tmp_path, "v004", "120003", 1.0969167441521718)
    assert crs._version_manifest_metric_unbound(tmp_path) == []


def test_a_gap_past_the_tolerance_is_red(tmp_path):
    _row(tmp_path, "120004", 1.09691674)
    _manifest(tmp_path, "v005", "120004", 1.09691675)
    assert len(crs._version_manifest_metric_unbound(tmp_path)) == 1


def test_a_snapshot_without_a_number_is_not_judged(tmp_path):
    _row(tmp_path, "120005", 1.0969)
    _manifest(tmp_path, "v006", "120005", None)
    assert crs._version_manifest_metric_unbound(tmp_path) == []


def test_a_row_without_a_number_is_not_judged(tmp_path):
    _row(tmp_path, "120006", None)
    _manifest(tmp_path, "v007", "120006", 1.0969)
    assert crs._version_manifest_metric_unbound(tmp_path) == []


def test_a_non_numeric_headline_is_not_judged(tmp_path):
    _row(tmp_path, "120007", 1.0969)
    _manifest(tmp_path, "v008", "120007", "1.0969")
    assert crs._version_manifest_metric_unbound(tmp_path) == []


def test_a_snapshot_without_a_run_is_not_judged(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "versions" / "v009"
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(json.dumps({"version": "v009", "perf_index": 1.2}))
    assert crs._version_manifest_metric_unbound(tmp_path) == []


def test_a_snapshot_whose_row_is_missing_is_not_judged(tmp_path):
    _manifest(tmp_path, "v010", "120010", 1.2)
    assert crs._version_manifest_metric_unbound(tmp_path) == []


def test_every_offending_snapshot_is_reported(tmp_path):
    _row(tmp_path, "120011", 1.0)
    _manifest(tmp_path, "v011", "120011", 1.1)
    _row(tmp_path, "120012", 1.0)
    _manifest(tmp_path, "v012", "120012", 1.2)
    assert len(crs._version_manifest_metric_unbound(tmp_path)) == 2


def test_the_real_archive_is_green():
    assert crs._version_manifest_metric_unbound(ROOT) == []


def test_the_archive_population_is_the_measured_one():
    manifests = list((ROOT / "benchmarks/results/versions").glob("v*/manifest.json"))
    ledger = ROOT / "benchmarks/ledger"
    judged = 0
    for path in manifests:
        run = json.loads(path.read_text()).get("run_id")
        if run and (ledger / f"{run}.json").exists():
            judged += 1
    assert len(manifests) == 11 and judged == 11


def test_the_arm_is_wired_into_the_check_list():
    source = (ROOT / "scripts" / "check_release_state.py").read_text()
    assert "bad_version_metric" in source
