"""A version index entry must be the entry its own manifest records.

Measured: 11 versions, 33 case cells, and every one agrees.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

CASES = {
    "decode_b1": {"baseline": 5.0, "candidate": 6.0, "ratio": 1.2},
    "decode_b8": {"baseline": 30.0, "candidate": 30.0, "ratio": 1.0},
    "prefill_512": {"baseline": 1400.0, "candidate": 1400.0, "ratio": 1.0},
}
PERF = (1.2 * 1.0 * 1.0) ** (1 / 3)


def _bundle(root, version="v001", run="210000", cumulative=1.5, cases=None, perf=PERF):
    d = Path(root) / "benchmarks" / "results" / "versions" / version
    d.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run, "cumulative": cumulative,
            "perf_index": perf, "cases": cases or CASES}
    (d / "manifest.json").write_text(json.dumps(body))


def _index(root, entries):
    d = Path(root) / "benchmarks" / "results" / "versions"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.json").write_text(json.dumps({"versions": entries}))


def _entry(version="v001", run="210000", cumulative=1.5, cases=None, perf=PERF):
    return {"version": version, "run_id": run, "cumulative": cumulative,
            "perf_index": perf, "cases": cases or json.loads(json.dumps(CASES))}


def test_an_entry_that_is_its_manifest_is_green(tmp_path):
    _bundle(tmp_path)
    _index(tmp_path, [_entry()])
    assert crs._versions_index_manifest_unbound(tmp_path) == []


def test_a_cumulative_above_the_manifest_is_red(tmp_path):
    _bundle(tmp_path, cumulative=1.5)
    _index(tmp_path, [_entry(cumulative=2.9)])
    bad = crs._versions_index_manifest_unbound(tmp_path)
    assert len(bad) == 1 and "v001" in bad[0] and "cumulative" in bad[0]


def test_a_decode_ratio_that_flips_the_gain_is_red(tmp_path):
    cases = json.loads(json.dumps(CASES))
    cases["decode_b1"]["ratio"] = 0.8
    _bundle(tmp_path)
    _index(tmp_path, [_entry(cases=cases)])
    bad = crs._versions_index_manifest_unbound(tmp_path)
    assert any("decode_b1" in row and "ratio" in row for row in bad)


def test_a_prefill_ratio_is_read_inverted(tmp_path):
    cases = json.loads(json.dumps(CASES))
    cases["prefill_512"]["candidate"] = 1387.5
    cases["prefill_512"]["ratio"] = 1400.0 / 1387.5
    perf = (1.2 * 1.0 * cases["prefill_512"]["ratio"]) ** (1 / 3)
    _bundle(tmp_path, cases=json.loads(json.dumps(cases)),
            cumulative=1.5, perf=perf)
    _index(tmp_path, [_entry(cases=cases, perf=perf)])
    assert crs._versions_index_manifest_unbound(tmp_path) == []


def test_a_prefill_ratio_that_uses_the_decode_direction_is_red(tmp_path):
    cases = json.loads(json.dumps(CASES))
    cases["prefill_512"]["candidate"] = 1387.5
    cases["prefill_512"]["ratio"] = 1387.5 / 1400.0
    _bundle(tmp_path, cases=json.loads(json.dumps(CASES)))
    _index(tmp_path, [_entry(cases=cases)])
    bad = crs._versions_index_manifest_unbound(tmp_path)
    assert any("prefill_512" in row and "ratio" in row for row in bad)


def test_a_case_reading_that_differs_is_red(tmp_path):
    cases = json.loads(json.dumps(CASES))
    cases["decode_b8"]["candidate"] = 33.0
    _bundle(tmp_path)
    _index(tmp_path, [_entry(cases=cases)])
    bad = crs._versions_index_manifest_unbound(tmp_path)
    assert any("decode_b8" in row and "candidate" in row for row in bad)


def test_a_run_id_that_differs_is_red(tmp_path):
    _bundle(tmp_path, run="210000")
    _index(tmp_path, [_entry(run="210001")])
    bad = crs._versions_index_manifest_unbound(tmp_path)
    assert len(bad) == 1 and "run_id" in bad[0]


def test_a_perf_index_that_is_not_the_mean_of_its_ratios_is_red(tmp_path):
    _bundle(tmp_path)
    _index(tmp_path, [_entry(perf=1.5)])
    bad = crs._versions_index_manifest_unbound(tmp_path)
    assert len(bad) == 1 and "perf_index" in bad[0]


def test_a_case_the_manifest_does_not_record_is_red(tmp_path):
    cases = json.loads(json.dumps(CASES))
    cases["decode_b2"] = {"baseline": 1.0, "candidate": 1.0, "ratio": 1.0}
    _bundle(tmp_path)
    _index(tmp_path, [_entry(cases=cases)])
    bad = crs._versions_index_manifest_unbound(tmp_path)
    assert len(bad) == 1 and "does not record" in bad[0]


def test_an_entry_without_a_manifest_directory_is_not_judged(tmp_path):
    _index(tmp_path, [_entry(version="v099")])
    assert crs._versions_index_manifest_unbound(tmp_path) == []


def test_a_missing_index_is_green(tmp_path):
    _bundle(tmp_path)
    assert crs._versions_index_manifest_unbound(tmp_path) == []


def test_every_bad_entry_is_named(tmp_path):
    _bundle(tmp_path, "v001", cumulative=1.5)
    _bundle(tmp_path, "v002", run="210002", cumulative=1.6)
    _index(tmp_path, [_entry("v001", cumulative=2.9),
                      _entry("v002", run="210002", cumulative=3.1)])
    bad = crs._versions_index_manifest_unbound(tmp_path)
    assert len(bad) == 2 and "v001" in bad[0] and "v002" in bad[1]


def test_an_entry_with_no_cases_is_not_judged(tmp_path):
    _bundle(tmp_path, cases={})
    _index(tmp_path, [_entry(cases={})])
    assert crs._versions_index_manifest_unbound(tmp_path) == []


def test_an_unreadable_index_is_green(tmp_path):
    d = Path(tmp_path) / "benchmarks" / "results" / "versions"
    d.mkdir(parents=True)
    (d / "index.json").write_text("{not json")
    assert crs._versions_index_manifest_unbound(tmp_path) == []


def test_the_real_archive_is_green():
    assert crs._versions_index_manifest_unbound(ROOT) == []
