"""A214 -- a snapshot manifest's case numbers must be its ledger numbers."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

CASES = [("decode_b1", "primary_tok_s", 15.094359687622745, 15.93615381587703),
         ("decode_b8", "decode_tok_s", 80.30323841966828, 78.7643590802359),
         ("prefill_512", "ttft_p50_ms", 1157.4533022940159, 901.6266828402877)]


def _cases(**over):
    out = {}
    for case, _f, base, cand in CASES:
        b, c = over.get(case, (base, cand))
        try:
            ratio = (c / b) if case != "prefill_512" else (b / c)
        except TypeError:
            ratio = None
        out[case] = {"baseline": b, "candidate": c, "ratio": ratio}
    return out


def _metrics(cases=None):
    cases = cases if cases is not None else _cases()
    return {case: {"baseline": {field: cases[case]["baseline"]},
                   "candidate": {field: cases[case]["candidate"]}}
            for case, field, _b, _c in CASES if case in cases}


def _bundle(tmp_path, cases=None, metrics=None, name="v001", manifest=True, ledger=True):
    vdir = tmp_path / "benchmarks" / "results" / "versions" / name
    vdir.mkdir(parents=True, exist_ok=True)
    if manifest:
        (vdir / "manifest.json").write_text(
            json.dumps({"cases": cases if cases is not None else _cases()}), encoding="utf-8")
    if ledger:
        (vdir / "ledger.jsonl").write_text(
            json.dumps({"metrics": metrics if metrics is not None else _metrics()}), encoding="utf-8")


def _scan(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_version_manifest_cases(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_manifest_that_is_its_row_is_clean(tmp_path):
    _bundle(tmp_path)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 3, 7, 0]


def test_a_baseline_from_another_release_fires(tmp_path):
    _bundle(tmp_path)
    _bundle(tmp_path, cases=_cases(decode_b1=(15.1, 15.93615381587703)))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 3, 7, 1]
    assert rep[0]["check"] == "A214-manifest-cases"
    assert rep[0]["level"] == "WARN"
    assert "decode_b1 baseline is 15.1 but the row holds 15.094359687622745" in rep[0]["msg"]


def test_a_rounded_candidate_fires(tmp_path):
    _bundle(tmp_path)
    _bundle(tmp_path, cases=_cases(decode_b8=(80.30323841966828, 78.7644)))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 3, 7, 1]
    assert "decode_b8 candidate is 78.7644 but the row holds 78.7643590802359" in rep[0]["msg"]


def test_a_case_the_row_does_not_carry_fires(tmp_path):
    _bundle(tmp_path)
    cases = _cases()
    cases["decode_zzz"] = {"baseline": 1.0, "candidate": 2.0, "ratio": 2.0}
    _bundle(tmp_path, cases=cases)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 4, 7, 2]
    assert "decode_zzz is not a case the row carries" in rep[0]["msg"]


def test_a_case_the_manifest_dropped_fires(tmp_path):
    _bundle(tmp_path)
    cases = _cases()
    del cases["prefill_512"]
    _bundle(tmp_path, cases=cases)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 2, 5, 1]
    assert "cases list [] the row does not carry and omit ['prefill_512']" in rep[0]["msg"]


def test_a_missing_number_in_the_row_fires(tmp_path):
    _bundle(tmp_path)
    _bundle(tmp_path, metrics={"decode_b1": {"baseline": {}, "candidate": {}}})
    rep, counts = _scan(tmp_path)
    assert counts[3] >= 1
    assert "decode_b1 has no baseline number in the row" in rep[0]["msg"]


def test_a_string_in_place_of_a_number_fires(tmp_path):
    _bundle(tmp_path)
    _bundle(tmp_path, cases=_cases(decode_b1=("15.09", 15.93615381587703)))
    rep, counts = _scan(tmp_path)
    assert counts[3] == 1
    assert "decode_b1 baseline is '15.09' but the row holds" in rep[0]["msg"]


def test_a_bundle_without_a_manifest_is_skipped(tmp_path):
    _bundle(tmp_path, manifest=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_bundle_without_a_ledger_copy_is_skipped(tmp_path):
    _bundle(tmp_path, ledger=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_an_empty_case_block_is_skipped(tmp_path):
    _bundle(tmp_path, cases={})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_five_of_many_drifting_claims_are_named(tmp_path):
    _bundle(tmp_path)
    cases = _cases(decode_b1=(1.0, 2.0), decode_b8=(3.0, 4.0), prefill_512=(5.0, 6.0))
    _bundle(tmp_path, cases=cases)
    rep, counts = _scan(tmp_path)
    assert counts[3] == 6
    assert len(rep) == 1
    assert rep[0]["msg"].count("but the row holds") == 5


def test_two_bundles_accumulate(tmp_path):
    _bundle(tmp_path, name="v001")
    _bundle(tmp_path, name="v002")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [2, 6, 14, 0]
