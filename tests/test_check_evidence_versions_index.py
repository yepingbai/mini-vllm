"""A87: the versions catalogue must be the projection of its bundles."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _cases(scale=1.0):
    return {case: {"baseline": 10.0 * scale, "candidate": 11.0 * scale,
                   "ratio": 1.1 * scale} for case in ce.A87_CASES}


def _manifest(version, run_id, cycle, perf, cumulative, **over):
    man = {"schema_version": 1, "version": version, "run_id": run_id,
           "created_at": f"2026-12-0{cycle}T00:00:00+0800", "cycle": cycle,
           "perf_index": perf, "cumulative": cumulative,
           "candidate_sha": f"sha{cycle}", "proposal_id": f"P-{cycle}",
           "cases": _cases()}
    man.update(over)
    return man


def _bundle(repo, man):
    d = repo / "benchmarks" / "results" / "versions" / man["version"]
    d.mkdir(parents=True, exist_ok=True)
    (d / "manifest.json").write_text(json.dumps(man), encoding="utf-8")


def _entry(man, **over):
    ent = {"version": man["version"], "run_id": man["run_id"],
           "created_at": man["created_at"], "cycle": man["cycle"],
           "perf_index": man["perf_index"], "cumulative": man["cumulative"],
           "candidate_sha": man["candidate_sha"],
           "proposal_id": man["proposal_id"], "cases": man["cases"]}
    ent.update(over)
    return ent


def _repo(tmp_path, bundles, entries=None, latest=None, count=None,
          write_index=True, index_text=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    vdir = repo / "benchmarks" / "results" / "versions"
    vdir.mkdir(parents=True, exist_ok=True)
    for man in bundles:
        _bundle(repo, man)
    ents = [_entry(m) for m in bundles] if entries is None else entries
    if write_index:
        idx = {"schema_version": 1, "updated_at": "2026-12-04T00:00:00+0800",
               "count": len(ents) if count is None else count,
               "latest": ents[-1]["version"] if latest is None else latest,
               "versions": ents}
        (vdir / "index.json").write_text(
            index_text if index_text is not None else json.dumps(idx),
            encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_versions_index(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


A = _manifest("v001", "20261130-004831", 1, 1.09, 1.09)
B = _manifest("v002", "011820", 3, 1.13, 1.09 * 1.13)


def test_a_catalogue_that_projects_its_bundles_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [A]))
    assert rep == []
    # 4 scalars + 3 numbers + 9 case numbers + 1 prefix product + 8 catalogue
    assert counts == [1, 25, 0]


def test_two_bundles_count_separately(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [A, B]))
    assert rep == []
    assert counts == [2, 42, 0]


def test_a_rewritten_perf_index_is_flagged(tmp_path):
    rep, _ = _scan(_repo(tmp_path, [A], entries=[_entry(A, perf_index=1.5)]))
    # the field disagrees with the manifest, and the prefix product no longer lands
    assert len(rep) == 2
    assert {f["check"] for f in rep} == {"A87-versions-index-drift"}
    assert any("perf_index" in f["msg"] for f in rep)


def test_a_rewritten_cumulative_breaks_its_own_prefix_product(tmp_path):
    rep, _ = _scan(_repo(tmp_path, [A, B],
                         entries=[_entry(A), _entry(B, cumulative=1.4)]))
    # the field disagrees with the manifest, and the prefix product disagrees too
    assert len(rep) == 2
    assert all(f["check"] == "A87-versions-index-drift" for f in rep)


def test_a_wrong_run_id_is_flagged(tmp_path):
    rep, _ = _scan(_repo(tmp_path, [A], entries=[_entry(A, run_id="999999")]))
    assert len(rep) == 1
    assert "run_id" in rep[0]["msg"]


def test_a_dropped_entry_is_flagged(tmp_path):
    rep, _ = _scan(_repo(tmp_path, [A, B], entries=[_entry(A)]))
    assert any("count" in f["msg"] or "lists" in f["msg"] for f in rep)
    assert all(f["check"] == "A87-versions-index-drift" for f in rep)


def test_a_phantom_entry_is_flagged(tmp_path):
    ghost = _manifest("v009", "999999", 9, 1.01, 1.01)
    rep, _ = _scan(_repo(tmp_path, [A], entries=[_entry(A), _entry(ghost)]))
    assert any("v009" in f["msg"] for f in rep)


def test_a_stale_latest_is_flagged(tmp_path):
    rep, _ = _scan(_repo(tmp_path, [A, B], latest="v001"))
    assert len(rep) == 1
    assert "latest" in rep[0]["msg"]


def test_an_unsorted_duplicated_catalogue_is_flagged(tmp_path):
    rep, _ = _scan(_repo(tmp_path, [A, B], entries=[_entry(B), _entry(A)],
                         latest="v001"))
    checks = {f["check"] for f in rep}
    assert checks == {"A87-versions-index-drift"}
    assert any("ascending" in f["msg"] for f in rep)


def test_a_missing_or_unreadable_catalogue_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [A], write_index=False))
    assert len(rep) == 1
    assert rep[0]["check"] == "A87-versions-index-unreadable"
    assert counts[0] == 1 and counts[2] == 1

    rep, _ = _scan(_repo(tmp_path / "b", [A], index_text="{not json"))
    assert [f["check"] for f in rep] == ["A87-versions-index-unreadable"]


def test_the_real_archive_passes(tmp_path):
    root = Path(__file__).resolve().parents[1]
    rep, counts = [], []
    ce.check_versions_index(rep, [str(root / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [11, 195, 0]
