"""A84: the post-freeze append must be the draws its own summary describes."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _draw(cycle, index, dirty=False, same=True, pair=None):
    pair = [f"sha-{cycle}", f"sha-{cycle}"] if pair is None else pair
    return {"cycle": cycle, "perf_index": index, "sha_pair": pair,
            "same_sha": same, "candidate_dirty": dirty}


def _block(draws, n=None, mean=None, sd=None, lo=None, hi=None, inside=None):
    pis = [d["perf_index"] for d in draws]
    return {
        "n": len(draws) if n is None else n,
        "mean": sum(pis) / len(pis) if mean is None else mean,
        "sample_sd": _sd(pis) if sd is None else sd,
        "min": min(pis),
        "max": max(pis),
        "all_inside_frozen_bounds": True if inside is None else inside,
        "caveat": "n=4 is not a pool.",
        "draws": draws,
    }


def _sd(values):
    m = sum(values) / len(values)
    return (sum((v - m) ** 2 for v in values) / (len(values) - 1)) ** 0.5


def _repo(tmp_path, draws=(), block=None, envelope=None, rows=True):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    path = repo / ce.A11_ENVELOPE
    path.parent.mkdir(parents=True, exist_ok=True)
    if block is not False:
        if block is None:
            block = _block(list(draws))
        if envelope is None:
            pis = [d["perf_index"] for d in draws] or [1.0]
            envelope = {"n": len(pis), "min": min(pis), "max": max(pis)}
        path.write_text(json.dumps({"envelope": envelope,
                                    "post_freeze_same_sha": block}), encoding="utf-8")
    if rows:
        for d in draws:
            (repo / "benchmarks" / "ledger" / f"{d['cycle']}.json").write_text(
                json.dumps({"run_id": d["cycle"]}), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_post_freeze_append(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


DRAWS = [_draw("113627", 1.0016785379884938), _draw("200739", 1.027357705087405),
         _draw("231304", 1.02), _draw("122003", 1.01)]


def test_an_append_that_matches_its_draws_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, DRAWS))
    assert rep == []
    # n + mean + min + max + sample_sd + bounds + 4 same_sha + 4 ledger rows
    assert counts == [1, 14, 0]


def test_a_stale_count_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, DRAWS, block=_block(DRAWS, n=3)))
    assert len(rep) == 1
    assert "post_freeze_same_sha.n" in rep[0]["msg"]
    assert rep[0]["check"] == "A84-post-freeze-append-drift"
    assert rep[0]["level"] == "WARN"
    assert counts == [1, 14, 1]


def test_a_stale_mean_is_flagged(tmp_path):
    rep, _ = _scan(_repo(tmp_path, DRAWS, block=_block(DRAWS, mean=1.0)))
    assert len(rep) == 1
    assert "post_freeze_same_sha.mean" in rep[0]["msg"]


def test_a_stale_sample_sd_is_flagged(tmp_path):
    rep, _ = _scan(_repo(tmp_path, DRAWS, block=_block(DRAWS, sd=0.05)))
    assert len(rep) == 1
    assert "sample_sd" in rep[0]["msg"]


def test_stale_min_and_max_are_flagged(tmp_path):
    block = _block(DRAWS)
    block["min"] = 0.98
    block["max"] = 1.09
    rep, counts = _scan(_repo(tmp_path, DRAWS, block=block))
    assert len(rep) == 2
    assert counts == [1, 14, 2]


def test_a_containment_flag_its_draws_break_is_flagged(tmp_path):
    block = _block(DRAWS)
    rep, counts = _scan(_repo(tmp_path, DRAWS, block=block,
                              envelope={"n": 3, "min": 1.0, "max": 1.005}))
    assert len(rep) == 1
    assert "all_inside_frozen_bounds" in rep[0]["msg"]
    assert counts == [1, 14, 1]


def test_a_same_sha_flag_contradicting_its_pair_is_flagged(tmp_path):
    draws = list(DRAWS)
    draws[0] = _draw("113627", 1.0016785379884938, same=True,
                     pair=["sha-a", "sha-b"])
    rep, _ = _scan(_repo(tmp_path, draws))
    assert len(rep) == 1
    assert "same_sha" in rep[0]["msg"]


def test_a_draw_whose_ledger_row_is_gone_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, DRAWS, rows=False))
    assert len(rep) == len(DRAWS)
    assert all("no provenance" in r["msg"] for r in rep)
    assert counts == [1, 14, 4]


def test_a_draw_naming_another_cycles_row_is_flagged(tmp_path):
    repo = _repo(tmp_path, DRAWS)
    (repo / "benchmarks" / "ledger" / "200739.json").write_text(
        json.dumps({"run_id": "999999"}), encoding="utf-8")
    rep, _ = _scan(repo)
    assert len(rep) == 1
    assert "'999999'" in rep[0]["msg"]


def test_a_missing_or_blockless_calibration_is_skipped(tmp_path):
    assert _scan(_repo(tmp_path, block=False)) == ([], [0, 0, 0])
    repo = tmp_path / "repo2"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    path = repo / ce.A11_ENVELOPE
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"envelope": {"n": 1, "min": 1.0, "max": 1.0}}),
                    encoding="utf-8")
    assert _scan(repo) == ([], [0, 0, 0])
