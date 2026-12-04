"""A147: a case's exact flag must follow from the ids it stores."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _case(cid="decode_b1", exp=(1, 2, 3), act=(1, 2, 3), exact=None, drop_exact=False,
          drop_lists=False):
    entry = {"id": cid, "prompt": "x"}
    if not drop_lists:
        entry["expected_token_ids"] = list(exp)
        entry["actual_token_ids"] = list(act)
    if not drop_exact:
        entry["exact"] = (list(exp) == list(act)) if exact is None else exact
    return entry


def _repo(tmp_path, cases=None, sub="repo"):
    repo = tmp_path / sub
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    d = repo / "benchmarks" / "results" / "gates" / "001001"
    d.mkdir(parents=True)
    payload = {"total": 1, "exact": 1, "cases": cases if cases is not None else [_case()]}
    (d / "accuracy.json").write_text(json.dumps(payload), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_accuracy_case_exact(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_consistent_report_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_case(), _case("decode_b8", act=(1, 9, 3))]))
    assert rep == []
    assert counts == [2, 2, 0]


def test_an_exact_flag_over_differing_ids_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_case(act=(1, 9, 3), exact=True)]))
    assert len(rep) == 1
    assert "A147-accuracy-case-exact" in rep[0]["check"]
    assert "exact=True" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_divergent_case_flagged_false_over_equal_ids_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_case(exact=False)]))
    assert "exact=False" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_length_difference_alone_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_case(act=(1, 2), exact=True)]))
    assert "exact=True" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_non_boolean_flag_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_case(exact=1)]))
    assert "exact=1" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_an_entry_without_an_exact_flag_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_case(drop_exact=True)]))
    assert "exact=None" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_an_entry_without_id_lists_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_case(drop_lists=True)]))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_report_without_cases_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001001" / "accuracy.json").write_text(
        json.dumps({"total": 0}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
