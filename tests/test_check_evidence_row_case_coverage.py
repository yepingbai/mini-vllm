"""A142: a row's metrics must carry the three cases its index divides."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

THREE = ["decode_b1", "decode_b8", "prefill_512"]


def _row(cases=THREE, declared=THREE, write_config=True):
    row = {"run_id": "001000", "metrics": {c: {"baseline": {}} for c in cases}}
    if write_config:
        row["config"] = {"cases": list(declared)}
    return row


def _repo(tmp_path, row=None, sub="repo", raw=None):
    repo = tmp_path / sub
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "001000.json").write_text(
        raw if raw is not None else json.dumps(_row() if row is None else row),
        encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_row_case_coverage(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_complete_row_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_dropped_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _row(cases=THREE[:2], declared=THREE[:2])))
    assert len(rep) == 1
    assert "A142-row-case-coverage" in rep[0]["check"]
    assert "prefill_512" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_an_extra_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _row(cases=THREE + ["decode_b16"],
                                            declared=THREE + ["decode_b16"])))
    assert len(rep) == 1
    assert "decode_b16" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_config_naming_another_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _row(declared=["decode_b1", "decode_b8",
                                                       "prefill_256"])))
    assert len(rep) == 1
    assert "config.cases" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_row_without_a_config_still_checks_metrics(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _row(cases=THREE[:2], write_config=False)))
    assert len(rep) == 1
    assert "metrics" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_an_empty_metrics_block_is_the_legacy_shape_and_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"run_id": "001000", "metrics": {},
                                         "config": {"cases": list(THREE)}}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_row_without_metrics_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"run_id": "001000"}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unreadable_row_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, raw="{not json"))
    assert rep == []
    assert counts == [0, 0, 0]
