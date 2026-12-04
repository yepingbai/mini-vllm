"""A94: the catalogue's updated_at must not predate its own newest version."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _index(stamps=("2026-11-30T00:55:53+0800", "2026-12-01T10:00:00+0800"),
           updated="2026-12-01T10:00:00+0800"):
    entries = [{"version": "v%03d" % (i + 1), "run_id": "r%d" % i, "created_at": st}
               for i, st in enumerate(stamps)]
    return {"schema_version": 1, "count": len(entries), "latest": entries[-1]["version"],
            "updated_at": updated, "versions": entries}


def _repo(tmp_path, index=None, write=True):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    (repo / "benchmarks" / "results" / "versions").mkdir(parents=True, exist_ok=True)
    if write:
        (repo / ce.A94_INDEX).write_text(json.dumps(_index() if index is None else index),
                                        encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_catalogue_freshness(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_catalogue_updated_with_its_newest_entry_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts[0] == 2 and counts[1] == 1 and counts[2] == 0


def test_an_earlier_update_than_the_newest_entry_is_flagged(tmp_path):
    idx = _index(updated="2026-11-01T00:00:00+0800")
    rep, counts = _scan(_repo(tmp_path, index=idx))
    assert len(rep) == 1
    assert rep[0]["check"] == "A94-catalogue-clock-drift"
    assert counts[2] == 1


def test_the_same_second_is_allowed(tmp_path):
    idx = _index(updated="2026-12-01T10:00:00+0800")
    rep, counts = _scan(_repo(tmp_path, index=idx))
    assert rep == [] and counts[2] == 0


def test_a_missing_updated_at_is_advisory(tmp_path):
    idx = _index()
    del idx["updated_at"]
    rep, counts = _scan(_repo(tmp_path, index=idx))
    assert len(rep) == 1
    assert rep[0]["check"] == "A94-catalogue-clock-unreadable"


def test_an_absent_index_is_silent(tmp_path):
    rep, counts = _scan(_repo(tmp_path, write=False))
    assert rep == [] and counts[:2] == [0, 0]
