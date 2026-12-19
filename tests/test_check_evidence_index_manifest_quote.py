"""A180: the version index must quote the snapshot it points at."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _entry(**over):
    row = {"version": "v001", "run_id": "001001", "perf_index": 1.05,
           "cumulative": 1.05, "candidate_sha": "abc1234",
           "proposal_id": "p-1", "decision": "accepted",
           "cases": {"decode_b8": {"baseline": 10.0, "candidate": 10.5,
                                   "ratio": 1.05}}}
    row.update(over)
    return row


def _manifest(**over):
    m = {"version": "v001", "run_id": "001001", "perf_index": 1.05,
         "cumulative": 1.05, "candidate_sha": "abc1234",
         "proposal_id": "p-1", "decision": "accepted",
         "cases": {"decode_b8": {"baseline": 10.0, "candidate": 10.5,
                                 "ratio": 1.05}}}
    m.update(over)
    return m


def _repo(tmp_path, rows=None, manifests=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    vroot = repo / "benchmarks" / "results" / "versions"
    vroot.mkdir(parents=True)
    (vroot / "index.json").write_text(
        json.dumps({"versions": rows if rows is not None else [_entry()]}),
        encoding="utf-8")
    for name, data in (manifests if manifests is not None else {"v001": _manifest()}).items():
        d = vroot / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_index_manifest_quote(
        rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_quoting_row_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 9, 0]


def test_a_stale_perf_index_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, rows=[_entry(perf_index=1.09)]))
    assert len(rep) == 1
    assert "A180-index-manifest-quote" in rep[0]["check"]
    assert "perf_index: index 1.09 vs manifest 1.05" in rep[0]["msg"]
    assert counts == [1, 9, 1]


def test_a_stale_cumulative_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, rows=[_entry(cumulative=1.2)]))
    assert len(rep) == 1
    assert "cumulative" in rep[0]["msg"]
    assert counts == [1, 9, 1]


def test_a_stale_run_id_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, rows=[_entry(run_id="002002")]))
    assert len(rep) == 1
    assert "run_id: index '002002'" in rep[0]["msg"]
    assert counts == [1, 9, 1]


def test_a_stale_case_ratio_is_reported(tmp_path):
    rows = [_entry(cases={"decode_b8": {"baseline": 10.0, "candidate": 10.5,
                                        "ratio": 1.5}})]
    rep, counts = _scan(_repo(tmp_path, rows=rows))
    assert len(rep) == 1
    assert "decode_b8.ratio" in rep[0]["msg"]
    assert counts == [1, 9, 1]


def test_a_stale_case_baseline_is_reported(tmp_path):
    rows = [_entry(cases={"decode_b8": {"baseline": 9.0, "candidate": 10.5,
                                        "ratio": 1.05}})]
    rep, _ = _scan(_repo(tmp_path, rows=rows))
    assert len(rep) == 1
    assert "decode_b8.baseline" in rep[0]["msg"]


def test_the_index_path_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, rows=[_entry(decision="rejected")]))
    assert rep[0]["path"].endswith("versions/index.json")
    assert rep[0]["line"]


def test_several_drifts_are_reported_together(tmp_path):
    rep, counts = _scan(_repo(tmp_path, rows=[_entry(perf_index=1.09,
                                                     decision="rejected")]))
    assert len(rep) == 1
    assert counts == [1, 9, 2]


def test_a_row_without_a_snapshot_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, rows=[_entry(version="v099")]))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_missing_index_skips_the_arm(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "versions" / "index.json").unlink()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unparseable_index_skips_the_arm(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "versions" / "index.json").write_text(
        "{", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_several_rows_are_compared(tmp_path):
    second = _entry(version="v002", run_id="002002")
    second_manifest = _manifest(version="v002", run_id="003003")
    repo = _repo(tmp_path, rows=[_entry(), second],
                 manifests={"v001": _manifest(), "v002": second_manifest})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert counts == [2, 18, 1]
