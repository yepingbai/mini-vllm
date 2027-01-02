"""A181: the metrics.csv beside a snapshot must be that snapshot's numbers."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

HEADER = "case,label,unit,baseline,candidate,ratio_vs_baseline,note\n"
BODY = ("decode_b8,B8 decode,tok/s,80.3032,78.7644,0.9808,higher_is_better\n"
        "decode_b1,B1 decode,tok/s,15.0944,15.9362,1.0558,higher_is_better\n")
CASES = {
    "decode_b8": {"baseline": 80.30323841966828, "candidate": 78.7643590802359,
                  "ratio": 0.9808366465697171},
    "decode_b1": {"baseline": 15.094359687622745, "candidate": 15.93615381587703,
                  "ratio": 1.055768786863119},
}


def _repo(tmp_path, csv_text=None, cases=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    vdir = repo / "benchmarks" / "results" / "versions" / "v001"
    vdir.mkdir(parents=True)
    (vdir / "manifest.json").write_text(
        json.dumps({"version": "v001", "cases": CASES if cases is None else cases}),
        encoding="utf-8")
    (vdir / "metrics.csv").write_text(
        HEADER + BODY if csv_text is None else csv_text, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_version_metrics_csv(
        rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_faithful_table_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 8, 0]


def test_a_stale_ratio_is_reported(tmp_path):
    csv_text = HEADER + BODY.replace("0.9808", "0.9908")
    rep, counts = _scan(_repo(tmp_path, csv_text))
    assert len(rep) == 1
    assert "A181-version-metrics-csv" in rep[0]["check"]
    assert "decode_b8.ratio" in rep[0]["msg"]
    assert counts == [1, 8, 1]


def test_a_stale_baseline_is_reported(tmp_path):
    csv_text = HEADER + BODY.replace("80.3032", "79.3032")
    rep, _ = _scan(_repo(tmp_path, csv_text))
    assert len(rep) == 1
    assert "decode_b8.baseline" in rep[0]["msg"]


def test_a_stale_candidate_is_reported(tmp_path):
    csv_text = HEADER + BODY.replace("78.7644", "77.7644")
    rep, _ = _scan(_repo(tmp_path, csv_text))
    assert len(rep) == 1
    assert "decode_b8.candidate" in rep[0]["msg"]


def test_the_printed_precision_is_respected(tmp_path):
    csv_text = HEADER + "decode_b8,x,y,80.30324,78.76436,0.98084,z\n" \
        "decode_b1,x,y,15.09436,15.93615,1.05577,z\n"
    rep, counts = _scan(_repo(tmp_path, csv_text))
    assert rep == []
    assert counts == [1, 8, 0]


def test_a_missing_case_is_reported(tmp_path):
    csv_text = HEADER + "decode_b8,x,y,80.3032,78.7644,0.9808,z\n"
    rep, counts = _scan(_repo(tmp_path, csv_text))
    assert len(rep) == 1
    assert "decode_b1: the manifest has this case and the table omits it" in rep[0]["msg"]
    assert counts == [1, 5, 1]


def test_an_unknown_case_is_reported(tmp_path):
    csv_text = HEADER + BODY + "decode_b99,x,y,1.0,1.0,1.0,z\n"
    rep, counts = _scan(_repo(tmp_path, csv_text))
    assert len(rep) == 1
    assert "decode_b99: no such case in the manifest" in rep[0]["msg"]
    assert counts == [1, 8, 1]


def test_a_non_numeric_cell_is_reported(tmp_path):
    csv_text = HEADER + BODY.replace("0.9808", "n/a")
    rep, _ = _scan(_repo(tmp_path, csv_text))
    assert len(rep) == 1
    assert "is not a number" in rep[0]["msg"]


def test_the_table_path_and_line_are_reported(tmp_path):
    csv_text = HEADER + BODY.replace("0.9808", "0.9908")
    rep, _ = _scan(_repo(tmp_path, csv_text))
    assert rep[0]["path"].endswith("v001/metrics.csv")
    assert rep[0]["line"]


def test_a_snapshot_without_a_table_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "versions" / "v001" / "metrics.csv").unlink()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_table_of_unknown_cases_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cases={}))
    assert len(rep) == 1
    assert "no such case in the manifest" in rep[0]["msg"]
    assert counts == [1, 0, 2]


def test_several_tables_are_counted(tmp_path):
    repo = _repo(tmp_path)
    vdir = repo / "benchmarks" / "results" / "versions" / "v002"
    vdir.mkdir(parents=True)
    (vdir / "manifest.json").write_text(
        json.dumps({"version": "v002", "cases": CASES}), encoding="utf-8")
    (vdir / "metrics.csv").write_text(
        HEADER + BODY.replace("0.9808", "0.9908"), encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert counts == [2, 16, 1]
