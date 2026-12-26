"""A149: a pooled side must state the nine measurements it is pooled from."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

FIELDS = list(ce.A149_SIDE_FIELDS)


def _side(prefill=False, drop=None, empty_series=False, samples=1, extra=False):
    out = {}
    for field in FIELDS:
        if field in (drop or ()):
            continue
        if field == "decode_tok_s":
            out[field] = None if prefill else 2.0
        elif field == "samples":
            out[field] = samples
        elif field in ce.A149_SIDE_SERIES:
            out[field] = [] if empty_series else [1.0, 2.0]
        else:
            out[field] = 1.5
    if extra:
        out["spare"] = 1.0
    return out


def _repo(tmp_path, decode_side=None, prefill_side=None, sub="repo"):
    repo = tmp_path / sub
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    d = repo / "benchmarks" / "results" / "gates" / "001001"
    d.mkdir(parents=True)
    metrics = {
        "decode_b1": {"baseline": decode_side if decode_side is not None else _side(),
                      "candidate": _side(), "ratio_tok_s": 1.05},
        "decode_b8": {"baseline": _side(), "candidate": _side(),
                      "ratio_tok_s": 1.05},
        "prefill_512": {"baseline": prefill_side if prefill_side is not None
                        else _side(prefill=True),
                        "candidate": _side(prefill=True),
                        "ratio_ttft_base_over_candidate": 1.05},
    }
    (d / "comparison.json").write_text(
        json.dumps({"metrics": metrics}), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_comparison_side_shape(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_well_formed_comparison_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [6, 6, 0]


def test_a_side_missing_a_measurement_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, decode_side=_side(drop=["ttft_cv"])))
    assert len(rep) == 1
    assert "A149-comparison-side-shape" in rep[0]["check"]
    assert "ttft_cv" in rep[0]["msg"]
    assert counts == [6, 6, 1]


def test_a_side_with_an_extra_field_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, decode_side=_side(extra=True)))
    assert "spare" in rep[0]["msg"]
    assert counts == [6, 6, 1]


def test_a_decode_side_with_a_null_decode_rate_is_reported(tmp_path):
    side = _side()
    side["decode_tok_s"] = None
    rep, counts = _scan(_repo(tmp_path, decode_side=side))
    assert "decode_tok_s" in rep[0]["msg"]
    assert counts == [6, 6, 1]


def test_a_prefill_side_that_states_a_decode_rate_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, prefill_side=_side()))
    assert "prefill side" in rep[0]["msg"]
    assert counts == [6, 6, 1]


def test_an_empty_series_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, decode_side=_side(empty_series=True)))
    assert "primary_tok_s_values" in rep[0]["msg"]
    assert counts == [6, 6, 1]


def test_a_side_without_samples_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, decode_side=_side(samples=0)))
    assert "samples=0" in rep[0]["msg"]
    assert counts == [6, 6, 1]


def test_a_comparison_without_metrics_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001001" / "comparison.json").write_text(
        json.dumps({"kind": "gate"}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
