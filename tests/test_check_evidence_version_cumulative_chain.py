"""A205 -- a snapshot's cumulative must be the product of the indexes below it."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _write(tmp_path, name, manifest):
    vdir = tmp_path / "benchmarks" / "results" / "versions" / name
    vdir.mkdir(parents=True, exist_ok=True)
    if manifest is not None:
        (vdir / "manifest.json").write_text(
            manifest if isinstance(manifest, str) else json.dumps(manifest),
            encoding="utf-8")


def _scan(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_version_cumulative_chain(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def _snap(index, cumulative):
    return {"version": "v001", "perf_index": index, "cumulative": cumulative}


CHAIN = (("v001", 1.1, 1.1), ("v002", 1.2, 1.32), ("v003", 0.9, 1.188))


def test_a_closing_chain_is_clean(tmp_path):
    for name, index, cumulative in CHAIN:
        _write(tmp_path, name, _snap(index, cumulative))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [3, 3, 0]


def test_a_wrong_cumulative_fires(tmp_path):
    for name, index, cumulative in CHAIN[:2]:
        _write(tmp_path, name, _snap(index, cumulative))
    _write(tmp_path, "v002", _snap(1.2, 1.3))
    rep, counts = _scan(tmp_path)
    assert counts == [2, 2, 1]
    assert rep[0]["check"] == "A205-version-cumulative"
    assert rep[0]["level"] == "WARN"
    assert "cumulative=1.3" in rep[0]["msg"]
    assert "1.320000000000" in rep[0]["msg"]
    assert "perf_index=1.2" in rep[0]["msg"]


def test_a_rounded_cumulative_is_not_drift(tmp_path):
    _write(tmp_path, "v001", _snap(1.1, 1.1))
    _write(tmp_path, "v002", _snap(1.2, 1.32000000000004))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [2, 2, 0]


def test_non_numeric_index_is_skipped(tmp_path):
    _write(tmp_path, "v001", _snap(1.1, 1.1))
    _write(tmp_path, "v002", {"perf_index": "x", "cumulative": 1.32})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0]


def test_snapshot_without_a_manifest_is_skipped(tmp_path):
    _write(tmp_path, "v001", _snap(1.1, 1.1))
    _write(tmp_path, "v002", None)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0]


def test_unreadable_manifest_is_skipped(tmp_path):
    _write(tmp_path, "v001", _snap(1.1, 1.1))
    _write(tmp_path, "v002", "{not json")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0]


def test_boolean_cumulative_is_not_a_number(tmp_path):
    _write(tmp_path, "v001", {"perf_index": 1.1, "cumulative": True})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_versions_directory_is_quiet(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    rep = []
    counts = []
    ce.check_version_cumulative_chain(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_one_snapshot_must_close_on_its_own_index(tmp_path):
    _write(tmp_path, "v001", _snap(1.1, 1.2))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 1]
    assert "cumulative=1.2" in rep[0]["msg"]


def test_non_object_manifest_is_skipped(tmp_path):
    _write(tmp_path, "v001", [1, 2, 3])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_zero_index_is_multiplied_not_skipped(tmp_path):
    _write(tmp_path, "v001", _snap(0.0, 0.0))
    _write(tmp_path, "v002", _snap(1.2, 0.0))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [2, 2, 0]


def test_message_names_the_snapshot_and_its_own_index(tmp_path):
    _write(tmp_path, "v007", _snap(1.05, 9.9))
    rep, counts = _scan(tmp_path)
    assert "versions/v007" in rep[0]["msg"]
    assert "perf_index=1.05" in rep[0]["msg"]
    assert rep[0]["path"].endswith(os.path.join("v007", "manifest.json"))
