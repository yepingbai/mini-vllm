"""A235 -- a frozen version's snapshot cannot predate the version it froze."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _manifest(tmp_path, version, created="2026-12-03T03:37:06+0800",
              snap="2026-12-03T03:37:08+0800", payload="auto"):
    path = tmp_path / "benchmarks" / "results" / "versions" / version / "manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if payload != "auto":
        path.write_text(payload, encoding="utf-8")
        return path
    data = {"schema_version": 1, "version": version, "run_id": "033005", "decision": "accepted"}
    if created is not None:
        data["created_at"] = created
    if snap is not None:
        data["snapshot_at"] = snap
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_manifest_snapshot_order(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_snapshot_taken_after_the_record_is_clean(tmp_path):
    _manifest(tmp_path, "v011")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_a_snapshot_taken_at_the_same_instant_is_clean(tmp_path):
    _manifest(tmp_path, "v011", snap="2026-12-03T03:37:06+0800")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_a_snapshot_that_predates_the_record_warns(tmp_path):
    _manifest(tmp_path, "v011", snap="2026-12-03T03:37:05+0800")
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 1, 0, 1, 0]
    assert rep[0]["level"] == "WARN"


def test_a_snapshot_a_day_early_warns(tmp_path):
    _manifest(tmp_path, "v011", snap="2026-12-02T03:37:08+0800")
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 1, 0, 1, 0]


def test_a_manifest_without_a_snapshot_makes_no_claim(tmp_path):
    _manifest(tmp_path, "v011", snap=None)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 0]


def test_a_manifest_without_a_creation_stamp_makes_no_claim(tmp_path):
    _manifest(tmp_path, "v011", created=None)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 0]


def test_an_unparseable_stamp_is_counted_apart(tmp_path):
    _manifest(tmp_path, "v011", snap="yesterday afternoon")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0, 1]


def test_a_stamp_without_an_offset_is_counted_apart(tmp_path):
    _manifest(tmp_path, "v011", snap="2026-12-03T03:37:08")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0, 1]


def test_a_different_offset_is_compared_on_the_instant_not_the_text(tmp_path):
    # 2026-12-03T03:37:08+0800 is 2026-12-02T19:37:08+0000, which is still after
    # the record minted at 2026-12-03T03:37:06+0800.
    _manifest(tmp_path, "v011", created="2026-12-03T03:37:06+0800",
              snap="2026-12-02T19:37:08+0000")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_an_offset_that_makes_the_snapshot_earlier_warns(tmp_path):
    # 2026-12-02T18:37:08+0000 is 2026-12-03T02:37:08+0800, before the record.
    _manifest(tmp_path, "v011", created="2026-12-03T03:37:06+0800",
              snap="2026-12-02T18:37:08+0000")
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 1, 0, 1, 0]


def test_the_warning_names_the_version_and_both_stamps(tmp_path):
    _manifest(tmp_path, "v007", created="2026-11-30T08:20:58+0800",
              snap="2026-11-30T08:20:57+0800")
    rep, _ = _scan(tmp_path)
    assert "v007" in rep[0]["msg"]
    assert "2026-11-30T08:20:57+0800" in rep[0]["msg"]
    assert "2026-11-30T08:20:58+0800" in rep[0]["msg"]


def test_a_broken_manifest_payload_makes_no_claim(tmp_path):
    _manifest(tmp_path, "v011", payload="{not json")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_only_the_manifest_that_predates_warns(tmp_path):
    _manifest(tmp_path, "v010", snap="2026-12-02T09:58:33+0800", created="2026-12-02T09:58:30+0800")
    _manifest(tmp_path, "v011", snap="2026-12-03T03:37:01+0800", created="2026-12-03T03:37:06+0800")
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert "v011" in rep[0]["msg"]
    assert counts == [2, 2, 1, 1, 0]


def test_a_version_directory_without_a_manifest_is_silent(tmp_path):
    (tmp_path / "benchmarks" / "results" / "versions" / "v011").mkdir(parents=True)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]
