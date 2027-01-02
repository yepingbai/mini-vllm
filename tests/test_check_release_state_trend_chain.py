"""A version bundle's trend chain must be the product of the rounds it lists.

Measured: 697 of 903 points carry both a numeric perf_index and a numeric
cumulative across 11 bundles, and all 697 agree with their own list; all 11
headers equal their list's final value.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _bundle(root, name, points, header=None):
    d = Path(root) / "benchmarks" / "results" / "versions" / name
    d.mkdir(parents=True, exist_ok=True)
    product = 1.0
    body_points = []
    for n, (decision, index) in enumerate(points, start=1):
        if index is not None and decision == "accepted":
            product *= index
        body_points.append({"n": n, "run_id": f"00{n:04d}", "decision": decision,
                            "perf_index": index, "cumulative": product})
    (d / "trend.json").write_text(json.dumps(
        {"points": body_points, "cumulative": product if header is None else header}))


def test_a_chain_that_multiplies_its_accepted_rounds_is_green(tmp_path):
    _bundle(tmp_path, "v001", [("accepted", 1.02), ("accepted", 1.05)])
    assert crs._trend_chain_unbound(tmp_path) == []


def test_a_rejected_round_carries_the_product_forward(tmp_path):
    _bundle(tmp_path, "v002", [("accepted", 1.03), ("rejected", 1.09),
                               ("accepted", 1.01)])
    assert crs._trend_chain_unbound(tmp_path) == []


def test_a_point_that_skips_a_round_is_red(tmp_path):
    _bundle(tmp_path, "v003", [("accepted", 1.02), ("accepted", 1.05)])
    path = Path(tmp_path) / "benchmarks/results/versions/v003/trend.json"
    data = json.loads(path.read_text())
    data["points"][1]["cumulative"] = 1.05
    path.write_text(json.dumps(data))
    bad = crs._trend_chain_unbound(tmp_path)
    assert len(bad) == 1 and "v003" in bad[0]


def test_a_point_that_counts_a_rejected_round_is_red(tmp_path):
    _bundle(tmp_path, "v004", [("accepted", 1.02), ("rejected", 1.10)])
    path = Path(tmp_path) / "benchmarks/results/versions/v004/trend.json"
    data = json.loads(path.read_text())
    data["points"][1]["cumulative"] = 1.02 * 1.10
    path.write_text(json.dumps(data))
    bad = crs._trend_chain_unbound(tmp_path)
    assert len(bad) == 1 and "v004" in bad[0]


def test_a_header_that_disagrees_with_the_list_end_is_red(tmp_path):
    _bundle(tmp_path, "v005", [("accepted", 1.02)], header=1.5)
    bad = crs._trend_chain_unbound(tmp_path)
    assert len(bad) == 1 and "header" in bad[0]


def test_the_text_names_the_point_and_both_numbers(tmp_path):
    _bundle(tmp_path, "v006", [("accepted", 1.02), ("accepted", 1.05)])
    path = Path(tmp_path) / "benchmarks/results/versions/v006/trend.json"
    data = json.loads(path.read_text())
    data["points"][1]["cumulative"] = 1.0
    path.write_text(json.dumps(data))
    bad = crs._trend_chain_unbound(tmp_path)[0]
    assert "point 2" in bad and "1.071" in bad


def test_a_point_without_a_perf_index_is_skipped(tmp_path):
    _bundle(tmp_path, "v007", [("accepted", 1.02), ("rejected", None)])
    assert crs._trend_chain_unbound(tmp_path) == []


def test_a_point_without_a_cumulative_is_skipped(tmp_path):
    _bundle(tmp_path, "v008", [("accepted", 1.02)])
    path = Path(tmp_path) / "benchmarks/results/versions/v008/trend.json"
    data = json.loads(path.read_text())
    data["points"][0].pop("cumulative")
    path.write_text(json.dumps(data))
    assert crs._trend_chain_unbound(tmp_path) == []


def test_a_bundle_without_a_numeric_header_is_green(tmp_path):
    _bundle(tmp_path, "v009", [("accepted", 1.02)])
    path = Path(tmp_path) / "benchmarks/results/versions/v009/trend.json"
    data = json.loads(path.read_text())
    data["cumulative"] = None
    path.write_text(json.dumps(data))
    assert crs._trend_chain_unbound(tmp_path) == []


def test_a_bundle_without_points_is_not_judged(tmp_path):
    d = Path(tmp_path) / "benchmarks/results/versions/v010"
    d.mkdir(parents=True)
    (d / "trend.json").write_text(json.dumps({"points": [], "cumulative": 9.9}))
    assert crs._trend_chain_unbound(tmp_path) == []


def test_a_boolean_index_is_not_judged(tmp_path):
    d = Path(tmp_path) / "benchmarks/results/versions/v011"
    d.mkdir(parents=True)
    (d / "trend.json").write_text(json.dumps(
        {"points": [{"n": 1, "decision": "accepted", "perf_index": True,
                     "cumulative": 5.0}], "cumulative": 1.0}))
    assert crs._trend_chain_unbound(tmp_path) == []


def test_an_unreadable_bundle_is_skipped(tmp_path):
    d = Path(tmp_path) / "benchmarks/results/versions/v012"
    d.mkdir(parents=True)
    (d / "trend.json").write_text("not json")
    assert crs._trend_chain_unbound(tmp_path) == []


def test_two_bundles_are_reported_separately(tmp_path):
    _bundle(tmp_path, "v013", [("accepted", 1.02)], header=2.0)
    _bundle(tmp_path, "v014", [("accepted", 1.03)], header=3.0)
    assert len(crs._trend_chain_unbound(tmp_path)) == 2


def test_a_tree_without_versions_is_green(tmp_path):
    assert crs._trend_chain_unbound(tmp_path) == []


def test_a_single_accepted_round_sets_the_chain_to_its_own_index(tmp_path):
    _bundle(tmp_path, "v015", [("accepted", 1.0423)], header=1.0423 + 1e-9)
    assert crs._trend_chain_unbound(tmp_path) == []
