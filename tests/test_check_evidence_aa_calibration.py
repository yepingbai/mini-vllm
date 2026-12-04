"""A83: the A/A calibration's envelope must be the max of its own draws."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CASES = ("decode_b1", "decode_b8", "prefill_512")


def _run(name, ratios, index=None, rho=None, shown=None, rounds=4):
    """One draw: a displayed block plus the detail block that pools it."""
    index = _geo(ratios) if index is None else index
    cases = {}
    for case, ratio in zip(CASES, ratios):
        cases[case] = {
            "pooled_case_ratio": ratio,
            "rho": ratio if rho is None else rho,
            "per_round_ratio": [ratio] * rounds,
        }
    display = {"run": name, "perf_index": index}
    for case, ratio in zip(CASES, ratios):
        display[case] = round(ratio, 4) if shown is None else shown
    detail = {"run": name, "pooled_perf_index": index, "cases": cases}
    return display, detail


def _geo(values):
    out = 1.0
    for v in values:
        out *= v
    return out ** (1.0 / len(values))


def _summary(runs, envelope=None, detail=None):
    pis = [r["perf_index"] for r in runs]
    return {
        "envelope": {"n": len(runs), "min": min(pis), "max": max(pis)}
        if envelope is None else envelope,
        "runs": runs,
        "runs_detail": [d for d in (detail or [])] if detail is not None else None,
    }


def _repo(tmp_path, summary=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    path = repo / ce.A11_ENVELOPE
    path.parent.mkdir(parents=True, exist_ok=True)
    if summary is not None:
        path.write_text(json.dumps(summary), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_aa_calibration(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def _build(tmp_path, draws, **kw):
    displays, details = [], []
    for name, ratios in draws:
        d, t = _run(name, ratios, **kw)
        displays.append(d)
        details.append(t)
    return _repo(tmp_path, _summary(displays, detail=details))


def test_a_calibration_whose_arithmetic_holds_is_clean(tmp_path):
    rep, counts = _scan(_build(tmp_path, [("gate_aa", (1.0, 1.0, 1.0))]))
    assert rep == []
    # 3 envelope keys + index + pooled index + 3 rho + 3 displayed cases
    assert counts == [1, 11, 0]


def test_the_envelope_spans_every_draw(tmp_path):
    rep, counts = _scan(_build(tmp_path, [("a", (1.01, 0.99, 1.02)),
                                          ("b", (0.98, 1.03, 1.0))]))
    assert rep == []
    assert counts == [1, 19, 0]


def test_an_envelope_max_that_is_not_the_maximum_is_flagged(tmp_path):
    repo = _build(tmp_path, [("a", (1.01, 0.99, 1.02)), ("b", (0.98, 1.03, 1.0))])
    summary = json.loads((repo / ce.A11_ENVELOPE).read_text(encoding="utf-8"))
    summary["envelope"]["max"] = 1.04
    (repo / ce.A11_ENVELOPE).write_text(json.dumps(summary), encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert rep[0]["check"] == "A83-aa-calibration-drift"
    assert rep[0]["level"] == "WARN"
    assert "envelope.max" in rep[0]["msg"]
    assert counts == [1, 19, 1]


def test_an_envelope_count_that_hides_a_draw_is_flagged(tmp_path):
    repo = _build(tmp_path, [("a", (1.0, 1.0, 1.0)), ("b", (1.0, 1.0, 1.0))])
    summary = json.loads((repo / ce.A11_ENVELOPE).read_text(encoding="utf-8"))
    summary["envelope"]["n"] = 1
    (repo / ce.A11_ENVELOPE).write_text(json.dumps(summary), encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "envelope.n" in rep[0]["msg"]
    assert counts == [1, 19, 1]


def test_a_run_index_that_disagrees_with_its_detail_is_flagged(tmp_path):
    repo = _build(tmp_path, [("a", (1.01, 1.02, 1.03))])
    summary = json.loads((repo / ce.A11_ENVELOPE).read_text(encoding="utf-8"))
    summary["runs"][0]["perf_index"] = 1.5
    summary["envelope"]["max"] = 1.5
    summary["envelope"]["min"] = 1.5
    (repo / ce.A11_ENVELOPE).write_text(json.dumps(summary), encoding="utf-8")
    rep, counts = _scan(repo)
    msgs = [r["msg"] for r in rep]
    assert len(rep) == 1
    assert "perf_index=1.5" in msgs[0]
    assert counts == [1, 11, 1]


def test_a_pooled_index_that_does_not_follow_from_its_cases_is_flagged(tmp_path):
    display, detail = _run("a", (1.01, 1.02, 1.03))
    detail["pooled_perf_index"] = 1.2
    display["perf_index"] = 1.2
    repo = _repo(tmp_path, _summary([display], detail=[detail]))
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "cube root" in rep[0]["msg"]
    assert counts == [1, 11, 1]


def test_a_rho_that_is_not_the_mean_of_its_rounds_is_flagged(tmp_path):
    display, detail = _run("a", (1.01, 1.02, 1.03))
    detail["cases"]["decode_b1"]["rho"] = 1.5
    repo = _repo(tmp_path, _summary([display], detail=[detail]))
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "rho=1.5" in rep[0]["msg"]
    assert counts == [1, 11, 1]


def test_a_displayed_case_rounded_away_from_its_pool_is_flagged(tmp_path):
    repo = _build(tmp_path, [("a", (1.00486825, 1.02, 1.03))], shown=1.0059)
    rep, counts = _scan(repo)
    assert len(rep) == 3
    assert all("displays" in r["msg"] for r in rep)
    assert counts == [1, 11, 3]


def test_a_near_miss_inside_the_rounding_window_is_not_flagged(tmp_path):
    display, detail = _run("a", (1.0048682500488395, 1.02, 1.03))
    display["decode_b1"] = 1.0049
    repo = _repo(tmp_path, _summary([display], detail=[detail]))
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 11, 0]


def test_a_missing_or_blockless_calibration_is_skipped(tmp_path):
    assert _scan(_repo(tmp_path)) == ([], [0, 0, 0])
    rep, counts = _scan(_repo(tmp_path, {"findings": ["x"]}))
    assert rep == []
    assert counts == [0, 0, 0]
