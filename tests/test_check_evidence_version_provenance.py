"""A92: every version catalogue entry must join to an accepted ledger row."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

SHA = "d99e440578d31e3e4a1f311b2c8201459ad7d17"


def _row(run_id="r1", decision="accepted", perf=1.1, sha=SHA, prop="P-1",
         created="2026-11-30T00:55:53+0800"):
    return {"run_id": run_id, "created_at": created, "decision": decision,
            "perf_index": perf, "proposal_id": prop,
            "candidate": {"repo": "/x", "sha": sha, "branch": "b", "dirty": False}}


def _entry(version="v001", run_id="r1", perf=1.1, sha=SHA[:8], prop="P-1",
           created="2026-11-30T00:55:53+0800"):
    return {"version": version, "run_id": run_id, "perf_index": perf,
            "candidate_sha": sha, "proposal_id": prop, "created_at": created,
            "cumulative": 1.1}


def _repo(tmp_path, entries=None, rows=None):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for row in (rows if rows is not None else [_row()]):
        (ledger / (row["run_id"] + ".json")).write_text(json.dumps(row), encoding="utf-8")
    (repo / "benchmarks" / "results" / "versions").mkdir(parents=True, exist_ok=True)
    index = {"schema_version": 1, "count": len(entries or [_entry()]),
             "latest": "v001", "versions": entries if entries is not None else [_entry()]}
    (repo / ce.A92_INDEX).write_text(json.dumps(index), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_version_provenance(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_catalogue_that_joins_its_rows_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts[0] == 1 and counts[1] == 5 and counts[2] == 0


def test_a_candidate_sha_that_is_a_prefix_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, entries=[_entry(sha=SHA[:7])]))
    assert rep == [] and counts[2] == 0


def test_a_candidate_sha_from_another_tree_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, entries=[_entry(sha="deadbeef")]))
    assert len(rep) == 1 and "candidate_sha" in rep[0]["msg"]


def test_a_stale_perf_index_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, entries=[_entry(perf=1.5)]))
    assert len(rep) == 1 and "perf_index" in rep[0]["msg"]


def test_a_stale_proposal_id_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, entries=[_entry(prop="P-9")]))
    assert len(rep) == 1 and "proposal_id" in rep[0]["msg"]


def test_a_re_decided_row_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, rows=[_row(decision="rejected")]))
    assert len(rep) == 1 and "accepted" in rep[0]["msg"]


def test_an_entry_without_a_row_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, entries=[_entry(run_id="gone")]))
    assert len(rep) == 1 and counts[0] == 1 and counts[2] == 1


def test_an_absent_catalogue_is_silent(tmp_path):
    repo = _repo(tmp_path)
    (repo / ce.A92_INDEX).unlink()
    rep, counts = _scan(repo)
    assert rep == [] and counts[:2] == [0, 0]
