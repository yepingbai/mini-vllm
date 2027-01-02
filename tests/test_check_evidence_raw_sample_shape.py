"""A146: a stored sample must state the measurement shape its case has."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

FIELDS = list(ce.A146_SAMPLE_FIELDS)
PREFILL_NULLS = set(ce.A146_PREFILL_NULLS)


def _sample(case, drop=None, extra=False, nulls=None):
    nulls = PREFILL_NULLS if nulls is None else set(nulls)
    out = {}
    for name in FIELDS:
        if name in (drop or ()):
            continue
        out[name] = None if name in nulls else 1.5
    if extra:
        out["spare_field"] = 1.0
    return out


def _repo(tmp_path, decode_sample=None, prefill_sample=None, sub="repo"):
    repo = tmp_path / sub
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    d = repo / "benchmarks" / "results" / "gates" / "001001"
    d.mkdir(parents=True)
    data = {"baseline": {
        "decode_b1": [decode_sample if decode_sample is not None
                      else _sample("decode_b1", nulls=())],
        "decode_b8": [_sample("decode_b8", nulls=())],
        "prefill_512": [prefill_sample if prefill_sample is not None
                        else _sample("prefill_512")],
    }}
    (d / "raw.json").write_text(json.dumps(data), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_raw_sample_shape(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_well_formed_store_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [3, 3, 0]


def test_a_sample_missing_a_field_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, decode_sample=_sample("decode_b1", drop=["cpu_util"], nulls=())))
    assert len(rep) == 1
    assert "A146-raw-sample-shape" in rep[0]["check"]
    assert "cpu_util" in rep[0]["msg"]
    assert counts == [3, 3, 1]


def test_a_sample_with_an_extra_field_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, decode_sample=_sample("decode_b1", extra=True, nulls=())))
    assert "spare_field" in rep[0]["msg"]
    assert counts == [3, 3, 1]


def test_a_decode_sample_with_a_null_latency_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, decode_sample=_sample("decode_b1", nulls=["itl_p50_ms"])))
    assert "itl_p50_ms" in rep[0]["msg"]
    assert counts == [3, 3, 1]


def test_a_prefill_sample_that_states_decode_tok_s_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, prefill_sample=_sample("prefill_512", nulls=[])))
    assert "decode_tok_s" in rep[0]["msg"]
    assert counts == [3, 3, 1]


def test_a_null_in_an_unexpected_place_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, prefill_sample=_sample("prefill_512", nulls=PREFILL_NULLS | {"wall_s"})))
    assert "wall_s" in rep[0]["msg"]
    assert counts == [3, 3, 1]


def test_a_non_numeric_measurement_is_reported(tmp_path):
    sample = _sample("decode_b1", nulls=())
    sample["wall_s"] = "3.8"
    rep, counts = _scan(_repo(tmp_path, decode_sample=sample))
    assert "wall_s" in rep[0]["msg"]
    assert counts == [3, 3, 1]


def test_a_sample_that_is_not_an_object_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, decode_sample=[1.0, 2.0]))
    assert "is not an object" in rep[0]["msg"]
    assert counts == [3, 3, 1]
