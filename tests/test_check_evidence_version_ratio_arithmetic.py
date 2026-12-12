"""A204 -- a snapshot's ratio must be the ratio of the two numbers beside it."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

HEADER = "case,label,unit,baseline,candidate,ratio_vs_baseline,note\n"


def _snapshot(tmp_path, name, manifest, rows):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    vdir = tmp_path / "benchmarks" / "results" / "versions" / name
    vdir.mkdir(parents=True, exist_ok=True)
    if manifest is not None:
        (vdir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    if rows is not None:
        (vdir / "metrics.csv").write_text(HEADER + "".join(rows), encoding="utf-8")
    rep = []
    counts = []
    ce.check_version_ratio_arithmetic(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def _manifest(cases):
    return {"version": "v001", "cases": cases}


CASES = {
    "decode_b8": {"baseline": 80.0, "candidate": 88.0, "ratio": 1.1},
    "prefill_512": {"baseline": 1000.0, "candidate": 900.0, "ratio": 1000.0 / 900.0},
}
ROWS = [
    "decode_b8,B8 decode,tok/s,80.0,88.0,1.1,higher_is_better\n",
    "prefill_512,prefill TTFT,ms,1000.0,900.0,1.1111,lower_is_better\n",
]


def test_direction_aware_ratios_are_clean(tmp_path):
    rep, counts = _snapshot(tmp_path, "v001", _manifest(CASES), ROWS)
    assert rep == []
    assert counts == [1, 2, 0]


def test_ratio_divided_the_wrong_way_round_fires_on_both_documents(tmp_path):
    cases = dict(CASES, prefill_512={"baseline": 1000.0, "candidate": 900.0, "ratio": 0.9})
    rows = ["prefill_512,prefill TTFT,ms,1000.0,900.0,0.9,lower_is_better\n"]
    rep, counts = _snapshot(tmp_path, "v001", _manifest(cases), rows)
    assert counts == [1, 1, 2]
    assert rep[0]["check"] == "A204-version-ratio"
    assert rep[0]["level"] == "WARN"
    assert "prefill_512 says ratio=0.9" in rep[0]["msg"]
    assert "table prints ratio_vs_baseline='0.9'" in rep[0]["msg"]


def test_manifest_ratio_alone_is_enough_to_fire(tmp_path):
    cases = dict(CASES, decode_b8={"baseline": 80.0, "candidate": 88.0, "ratio": 0.909})
    rows = ["decode_b8,B8 decode,tok/s,80.0,88.0,1.1,higher_is_better\n"]
    rep, counts = _snapshot(tmp_path, "v001", _manifest(cases), rows)
    assert counts == [1, 1, 1]
    assert "decode_b8 says ratio=0.909" in rep[0]["msg"]
    assert "table prints" not in rep[0]["msg"]


def test_table_ratio_alone_is_enough_to_fire(tmp_path):
    rows = ["decode_b8,B8 decode,tok/s,80.0,88.0,0.909,higher_is_better\n"]
    rep, counts = _snapshot(tmp_path, "v001", _manifest(CASES), rows)
    assert counts == [1, 1, 1]
    assert "table prints ratio_vs_baseline='0.909'" in rep[0]["msg"]


def test_case_without_a_direction_is_not_a_claim(tmp_path):
    cases = {"decode_b8": {"baseline": 80.0, "candidate": 88.0, "ratio": 1.1}}
    rows = ["decode_b8,B8 decode,tok/s,80.0,88.0,1.1,flat\n"]
    rep, counts = _snapshot(tmp_path, "v001", _manifest(cases), rows)
    assert rep == []
    assert counts == [1, 0, 0]


def test_case_without_a_table_row_is_not_a_claim(tmp_path):
    cases = {"decode_b1": {"baseline": 15.0, "candidate": 16.0, "ratio": 16.0 / 15.0}}
    rep, counts = _snapshot(tmp_path, "v001", _manifest(cases), ROWS)
    assert rep == []
    assert counts == [1, 0, 0]


def test_zero_denominator_is_skipped(tmp_path):
    cases = {"decode_b8": {"baseline": 0.0, "candidate": 88.0, "ratio": 1.1}}
    rows = ["decode_b8,B8 decode,tok/s,0.0,88.0,1.1,higher_is_better\n"]
    rep, counts = _snapshot(tmp_path, "v001", _manifest(cases), rows)
    assert rep == []
    assert counts == [1, 0, 0]


def test_boolean_ratio_is_not_a_number(tmp_path):
    cases = {"decode_b8": {"baseline": 80.0, "candidate": 88.0, "ratio": True}}
    rows = ["decode_b8,B8 decode,tok/s,80.0,88.0,1.1,higher_is_better\n"]
    rep, counts = _snapshot(tmp_path, "v001", _manifest(cases), rows)
    assert rep == []
    assert counts == [1, 0, 0]


def test_snapshot_without_a_table_is_skipped(tmp_path):
    rep, counts = _snapshot(tmp_path, "v001", _manifest(CASES), None)
    assert rep == []
    assert counts == [0, 0, 0]


def test_snapshot_without_a_manifest_is_skipped(tmp_path):
    rep, counts = _snapshot(tmp_path, "v001", None, ROWS)
    assert rep == []
    assert counts == [0, 0, 0]


def test_unreadable_manifest_is_skipped(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    vdir = tmp_path / "benchmarks" / "results" / "versions" / "v001"
    vdir.mkdir(parents=True)
    (vdir / "manifest.json").write_text("{not json", encoding="utf-8")
    (vdir / "metrics.csv").write_text(HEADER + ROWS[0], encoding="utf-8")
    rep = []
    counts = []
    ce.check_version_ratio_arithmetic(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_printed_precision_is_not_drift(tmp_path):
    cases = {"decode_b8": {"baseline": 80.0, "candidate": 88.0, "ratio": 1.10004}}
    rows = ["decode_b8,B8 decode,tok/s,80.0,88.0,1.1,higher_is_better\n"]
    rep, counts = _snapshot(tmp_path, "v001", _manifest(cases), rows)
    assert rep == []
    assert counts == [1, 1, 0]
