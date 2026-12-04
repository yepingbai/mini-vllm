"""A143: a version bundle's metrics.csv must carry every case the release divides."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

THREE = ["decode_b1", "decode_b8", "prefill_512"]


def _repo(tmp_path, rows=None, write_csv=True, sub="repo"):
    repo = tmp_path / sub
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    d = repo / "benchmarks" / "results" / "versions" / "v001"
    d.mkdir(parents=True)
    if write_csv:
        cases = THREE if rows is None else rows
        text = "case,label,unit,baseline,candidate,ratio_vs_baseline,note\n"
        for case in cases:
            text += "%s,x,tok/s,1,1,1,higher_is_better\n" % case
        (d / "metrics.csv").write_text(text, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_version_case_coverage(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_complete_bundle_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_dropped_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, rows=THREE[:2]))
    assert len(rep) == 1
    assert "A143-version-case-coverage" in rep[0]["check"]
    assert "prefill_512" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_duplicate_rows_are_allowed(tmp_path):
    rep, counts = _scan(_repo(tmp_path, rows=["decode_b1", "decode_b8", "decode_b8",
                                              "prefill_512"]))
    assert rep == []
    assert counts == [1, 1, 0]


def test_an_extra_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, rows=THREE + ["decode_b16"]))
    assert len(rep) == 1
    assert "decode_b16" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_single_case_bundle_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, rows=["decode_b8"]))
    assert len(rep) == 1
    assert counts == [1, 1, 1]


def test_a_bundle_without_a_csv_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, write_csv=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_header_only_csv_is_reported(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "versions" / "v001" / "metrics.csv").write_text(
        "case,label,unit,baseline,candidate,ratio_vs_baseline,note\n",
        encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "decode_b1" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_case_set_that_agrees_is_clean_even_when_larger(tmp_path):
    rep, counts = _scan(_repo(tmp_path, rows=THREE + ["decode_b1"]))
    assert rep == []
    assert counts == [1, 1, 0]
