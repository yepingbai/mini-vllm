"""A version bundle's numbers table must be its manifest rounded to four places.

Measured: 11 bundles state 99 numeric cells and all 99 equal the manifest rounded
to four places.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

HEADER = "case,label,unit,baseline,candidate,ratio_vs_baseline,note\n"
CASES = {"decode_b1": {"baseline": 15.0943, "candidate": 15.9362, "ratio": 1.0558},
         "decode_b8": {"baseline": 80.3032, "candidate": 78.7644, "ratio": 0.9808}}


def _bundle(root, name, rows=None, cases=None, manifest=True):
    d = Path(root) / "benchmarks" / "results" / "versions" / name
    d.mkdir(parents=True, exist_ok=True)
    if manifest:
        (d / "manifest.json").write_text(json.dumps({"version": name,
                                                     "cases": CASES if cases is None else cases}))
    body = HEADER
    if rows is None:
        rows = [(case, block["baseline"], block["candidate"], block["ratio"])
                for case, block in (CASES if cases is None else cases).items()]
    for case, baseline, candidate, ratio in rows:
        body += f"{case},label,tok/s,{baseline:.4f},{candidate:.4f},{ratio:.4f},note\n"
    (d / "metrics.csv").write_text(body)


def test_a_table_that_rounds_its_manifest_is_green(tmp_path):
    _bundle(tmp_path, "v001")
    assert crs._metrics_csv_manifest_unbound(tmp_path) == []


def test_a_baseline_that_differs_in_the_third_decimal_is_red(tmp_path):
    _bundle(tmp_path, "v002")
    path = Path(tmp_path) / "benchmarks/results/versions/v002/metrics.csv"
    text = path.read_text().replace("15.0943", "15.0193", 1)
    path.write_text(text)
    bad = crs._metrics_csv_manifest_unbound(tmp_path)
    assert len(bad) == 1 and "v002" in bad[0]


def test_a_ratio_that_is_inverted_is_red(tmp_path):
    _bundle(tmp_path, "v003")
    path = Path(tmp_path) / "benchmarks/results/versions/v003/metrics.csv"
    text = path.read_text().replace("1.0558", "0.9472", 1)
    path.write_text(text)
    bad = crs._metrics_csv_manifest_unbound(tmp_path)
    assert len(bad) == 1 and "v003" in bad[0]


def test_a_table_row_for_an_unknown_case_is_red(tmp_path):
    rows = [("decode_b1", 15.0943, 15.9362, 1.0558),
            ("decode_b8", 80.3032, 78.7644, 0.9808),
            ("prefill_999", 1.0, 1.0, 1.0)]
    _bundle(tmp_path, "v004", rows=rows)
    bad = crs._metrics_csv_manifest_unbound(tmp_path)
    assert len(bad) == 1 and "prefill_999" in bad[0]


def test_a_missing_row_is_red(tmp_path):
    rows = [("decode_b1", 15.0943, 15.9362, 1.0558)]
    _bundle(tmp_path, "v005", rows=rows)
    bad = crs._metrics_csv_manifest_unbound(tmp_path)
    assert len(bad) == 1 and "decode_b8" in bad[0]


def test_the_text_names_the_case_and_the_column(tmp_path):
    _bundle(tmp_path, "v006")
    path = Path(tmp_path) / "benchmarks/results/versions/v006/metrics.csv"
    text = path.read_text().replace("78.7644", "79.7644", 1)
    path.write_text(text)
    bad = crs._metrics_csv_manifest_unbound(tmp_path)[0]
    assert "decode_b8" in bad and "candidate" in bad


def test_a_cell_that_does_not_parse_is_red(tmp_path):
    _bundle(tmp_path, "v007")
    path = Path(tmp_path) / "benchmarks/results/versions/v007/metrics.csv"
    text = path.read_text().replace("15.9362", "n/a", 1)
    path.write_text(text)
    bad = crs._metrics_csv_manifest_unbound(tmp_path)
    assert len(bad) == 1 and "v007" in bad[0]


def test_a_manifest_without_cases_is_not_judged(tmp_path):
    _bundle(tmp_path, "v008", cases={})
    assert crs._metrics_csv_manifest_unbound(tmp_path) == []


def test_a_bundle_without_a_manifest_is_not_judged(tmp_path):
    _bundle(tmp_path, "v009", manifest=False)
    assert crs._metrics_csv_manifest_unbound(tmp_path) == []


def test_a_bundle_without_a_table_is_green(tmp_path):
    d = Path(tmp_path) / "benchmarks/results/versions/v010"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"cases": CASES}))
    assert crs._metrics_csv_manifest_unbound(tmp_path) == []


def test_a_manifest_case_without_a_number_is_not_judged_for_that_cell(tmp_path):
    cases = {"decode_b1": {"baseline": None, "candidate": 15.9362, "ratio": 1.0558}}
    rows = [("decode_b1", 15.0944, 15.9362, 1.0558)]
    _bundle(tmp_path, "v011", rows=rows, cases=cases)
    assert crs._metrics_csv_manifest_unbound(tmp_path) == []


def test_two_bundles_are_reported_separately(tmp_path):
    _bundle(tmp_path, "v012")
    path = Path(tmp_path) / "benchmarks/results/versions/v012/metrics.csv"
    path.write_text(path.read_text().replace("15.9362", "15.0000", 1))
    _bundle(tmp_path, "v013", rows=[("decode_b1", 15.0943, 15.9362, 1.0558)])
    assert len(crs._metrics_csv_manifest_unbound(tmp_path)) == 2


def test_a_tree_without_versions_is_green(tmp_path):
    assert crs._metrics_csv_manifest_unbound(tmp_path) == []


def test_a_cell_past_the_fourth_decimal_is_red(tmp_path):
    cases = {"decode_b1": {"baseline": 1.0, "candidate": 1.0, "ratio": 1.0}}
    rows = [("decode_b1", 1.00016, 1.0, 1.0)]
    _bundle(tmp_path, "v015", rows=rows, cases=cases)
    bad = crs._metrics_csv_manifest_unbound(tmp_path)
    assert len(bad) == 1 and "v015" in bad[0]


def test_an_unreadable_manifest_is_skipped(tmp_path):
    d = Path(tmp_path) / "benchmarks/results/versions/v016"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text("not json")
    (d / "metrics.csv").write_text(HEADER)
    assert crs._metrics_csv_manifest_unbound(tmp_path) == []
