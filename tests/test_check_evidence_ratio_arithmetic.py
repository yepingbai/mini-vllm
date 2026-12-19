"""A85: a row's published ratio must be the division of its own two scalars."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _case(cand=100.0, base=90.0, ttft_cand=12.0, ttft_base=10.0,
          ratio=True, ttft_ratio=True):
    block = {"candidate": {"primary_tok_s": cand, "ttft_p50_ms": ttft_cand},
             "baseline": {"primary_tok_s": base, "ttft_p50_ms": ttft_base}}
    if ratio is not False:
        block["ratio_tok_s"] = (cand / base if base else 0.0) if ratio is True else ratio
    if ttft_ratio is not False:
        block["ratio_ttft_base_over_candidate"] = (
            (ttft_base / ttft_cand) if ttft_ratio is True else ttft_ratio)
    return block


def _decode():
    """A decode block carries the throughput ratio only, as the archive does."""
    return _case(ttft_ratio=False)


def _prefill():
    """A prefill block carries the ttft ratio only, as the archive does."""
    return _case(ratio=False)


def _row(run_id, decode_b8=None, decode_b1=None, prefill_512=None):
    metrics = {}
    if decode_b8 is not False:
        metrics["decode_b8"] = decode_b8 if decode_b8 is not None else _decode()
    if decode_b1 is not False:
        metrics["decode_b1"] = decode_b1 if decode_b1 is not None else _decode()
    if prefill_512 is not False:
        metrics["prefill_512"] = (prefill_512 if prefill_512 is not None
                                 else _prefill())
    return {"run_id": run_id, "metrics": metrics}


def _repo(tmp_path, *rows):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row),
                                                      encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_ratio_arithmetic(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_row_whose_ratios_are_its_own_quotients_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _row("a")))
    assert rep == []
    # three cases, two ratios each: tok_s on both decode cases, ttft on prefill
    assert counts == [1, 3, 0]


def test_a_mutated_decode_ratio_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _row("a", decode_b8=_case(ratio=1.5, ttft_ratio=False))))
    assert len(rep) == 1
    assert rep[0]["check"] == "A85-ratio-arithmetic-drift"
    assert rep[0]["level"] == "WARN"
    assert "decode_b8.ratio_tok_s=1.5" in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_a_mutated_prefill_ttft_ratio_is_flagged(tmp_path):
    row = _row("a", prefill_512=_case(ratio=False, ttft_ratio=0.5))
    rep, counts = _scan(_repo(tmp_path, row))
    assert len(rep) == 1
    assert "ratio_ttft_base_over_candidate=0.5" in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_the_prefill_ratio_is_baseline_over_candidate(tmp_path):
    """The inverted quotient must be flagged: the writer divides base by cand."""
    inverted = 12.0 / 10.0
    row = _row("a", prefill_512=_case(ratio=False, ttft_cand=12.0, ttft_base=10.0,
                                      ttft_ratio=inverted))
    rep, counts = _scan(_repo(tmp_path, row))
    assert len(rep) == 1
    assert counts == [1, 3, 1]


def test_every_row_is_read_in_a_two_row_archive(tmp_path):
    rep, counts = _scan(_repo(tmp_path,
                              _row("a", decode_b1=_case(ratio=1.2, ttft_ratio=False)),
                              _row("b", decode_b1=_case(cand=50.0, base=50.0, ttft_ratio=False))))
    assert len(rep) == 1
    assert "row 'a'" in rep[0]["msg"]
    assert counts == [2, 6, 1]


def test_a_block_without_a_ratio_is_skipped_not_accused(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _row("a", decode_b8=_case(ratio=False, ttft_ratio=False),
                                             prefill_512=_case(ratio=False, ttft_ratio=False))))
    assert rep == []
    assert counts == [1, 1, 0]  # only decode_b1 still carries a ratio


def test_a_block_missing_a_scalar_is_skipped_not_accused(tmp_path):
    block = _case(ratio=1.5, ttft_ratio=False)
    block["baseline"].pop("primary_tok_s")
    rep, counts = _scan(_repo(tmp_path, _row("a", decode_b8=block)))
    assert rep == []
    assert counts == [1, 2, 0]  # decode_b1 and prefill still carry a ratio


def test_a_zero_baseline_is_skipped_not_a_division_error(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _row("a", decode_b8=_case(base=0.0, ttft_ratio=False))))
    assert rep == []
    assert counts == [1, 2, 0]


def test_an_empty_metrics_block_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"run_id": "a", "metrics": {}}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_row_without_metrics_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"run_id": "a"}))
    assert rep == []
    assert counts == [0, 0, 0]
