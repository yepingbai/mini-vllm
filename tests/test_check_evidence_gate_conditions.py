"""A71: the acceptance function a row recorded must be the one still enforced."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

SOURCE = '''
CASE_FLOORS = {"decode_b1": 0.98, "decode_b8": 0.98, "prefill_512": 0.95}
CONSISTENCY_RULE = "median"
CONSISTENCY_THRESHOLD = 1.0
    parser.add_argument("--min-perf-index", type=float, default=1.03)
    parser.add_argument("--max-cv", type=float, default=0.08)
    parser.add_argument("--min-samples", type=int, default=2,
    parser.add_argument("--sentinel-min-ratio", type=float, default=0.90)
    parser.add_argument("--sentinel-max-cv", type=float, default=0.20)
    parser.add_argument("--cooldown", type=float, default=2.0,
    parser.add_argument("--burn-in", type=int, default=1,
'''

CONFIG = {
    "floors": {"decode_b1": 0.98, "decode_b8": 0.98, "prefill_512": 0.95},
    "min_perf_index": 1.03,
    "max_cv": 0.08,
    "min_samples": 2,
    "sentinel_min_ratio": 0.9,
    "sentinel_max_cv": 0.2,
    "cooldown": 2.0,
    "burn_in": 1,
    "consistency": {"rule": "median", "threshold": 1.0},
}


def _repo(tmp_path, config=None, source=SOURCE, run_id="120000", with_config=True):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    scripts = repo / "scripts"
    scripts.mkdir()
    (scripts / "run_gate.py").write_text(source, encoding="utf-8")
    row = {"run_id": run_id, "decision": "accepted"}
    if with_config:
        row["config"] = dict(config if config is not None else CONFIG)
    (ledger / f"{run_id}.json").write_text(json.dumps(row), encoding="utf-8")
    return ledger


def _scan(root):
    rep, counts = [], []
    ce.check_gate_conditions(rep, [str(root)], counts)
    return rep, counts


def test_config_that_matches_the_script_is_quiet(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    # 9 recorded conditions + 3 per-case floors
    assert rep == []
    assert counts == [1, 12, 0]


def test_a_looser_floor_than_the_script_holds_is_flagged(tmp_path):
    config = dict(CONFIG, floors={"decode_b1": 0.98, "decode_b8": 0.94,
                                  "prefill_512": 0.95})
    rep, counts = _scan(_repo(tmp_path, config))
    assert len(rep) == 1
    assert rep[0]["check"] == "A71-gate-condition-drift"
    assert rep[0]["level"] == "WARN"
    assert "floors.decode_b8" in rep[0]["msg"]
    assert counts == [1, 12, 1]


def test_a_lower_perf_index_bar_than_the_script_holds_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, dict(CONFIG, min_perf_index=1.01)))
    assert len(rep) == 1
    assert "min_perf_index" in rep[0]["msg"]
    assert counts == [1, 12, 1]


def test_a_different_consistency_rule_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, dict(CONFIG,
                                             consistency={"rule": "mean",
                                                           "threshold": 1.0})))
    assert len(rep) == 1
    assert "consistency.rule" in rep[0]["msg"]
    assert counts == [1, 12, 1]


def test_a_looser_cv_ceiling_than_the_script_holds_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, dict(CONFIG, max_cv=0.1)))
    assert len(rep) == 1
    assert "max_cv" in rep[0]["msg"]
    assert counts == [1, 12, 1]


def test_row_without_a_config_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, with_config=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_source_without_the_floors_skips_them_instead_of_guessing(tmp_path):
    config = dict(CONFIG, floors={"decode_b1": 0.5, "decode_b8": 0.5,
                                  "prefill_512": 0.5})
    rep, counts = _scan(_repo(tmp_path, config,
                              source=SOURCE.replace(
                                  'CASE_FLOORS = {"decode_b1": 0.98, "decode_b8": 0.98, '
                                  '"prefill_512": 0.95}\n', "")))
    assert rep == []
    assert counts == [1, 9, 0]
