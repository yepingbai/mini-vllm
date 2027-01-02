"""A89: the G4 page's headline counts must be the JSON's tallies."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _registry(void=3, clean=59, exempt=("a", "b", "c"), violations=()):
    return {"summary": {"recorded_true_unmeasured": void, "measured_clean": clean},
            "by_status": {"measured_clean": clean},
            "invariant": {"exempt_run_ids": list(exempt),
                          "violations": list(violations)}}


def _md(void=3, clean=59, exempt=3, violations=0, drop=None):
    lines = [
        "# G4 可复现性登记（GATE_REGISTRY）",
        "",
        "- 作废编号 **G4-E1**：下表中 `recorded_true_unmeasured` 的全部行（%d 条）。" % void,
        "| 可引用的 G4 绿点（`measured_clean`） | **%d** |" % clean,
        "- 豁免集：固定的 %d 个历史 run id（见 JSON 的" % exempt,
        "- 当前违规：%d 条" % violations,
        "",
    ]
    if drop:
        lines = [l for l in lines if drop not in l]
    return "\n".join(lines)


def _repo(tmp_path, md=None, registry=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    (repo / "benchmarks" / "results").mkdir(parents=True, exist_ok=True)
    (repo / ce.A89_REGISTRY_JSON).write_text(
        json.dumps(_registry() if registry is None else registry), encoding="utf-8")
    if md is not False:
        (repo / ce.A89_REGISTRY_MD).write_text(
            _md() if md is None else md, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_registry_headline(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_header_that_states_the_json_tallies_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts[1] == 4 and counts[2] == 0


def test_a_wrong_void_count_is_flagged(tmp_path):
    rep, _ = _scan(_repo(tmp_path, md=_md(void=4)))
    assert len(rep) == 1
    assert rep[0]["check"] == "A89-registry-headline-drift"
    assert "g4-e1" in rep[0]["msg"]


def test_a_wrong_quotable_green_count_is_flagged(tmp_path):
    rep, _ = _scan(_repo(tmp_path, md=_md(clean=58)))
    assert len(rep) == 1
    assert "measured-clean" in rep[0]["msg"]


def test_a_wrong_exemption_size_is_flagged(tmp_path):
    rep, _ = _scan(_repo(tmp_path, md=_md(exempt=23)))
    assert len(rep) == 1
    assert "exempt" in rep[0]["msg"]


def test_a_wrong_violation_count_is_flagged(tmp_path):
    rep, _ = _scan(_repo(tmp_path, md=_md(violations=2)))
    assert len(rep) == 1
    assert "violations" in rep[0]["msg"]


def test_a_missing_sentence_is_skipped_not_passed(tmp_path):
    rep, counts = _scan(_repo(tmp_path, md=_md(drop="当前违规")))
    assert rep == []
    assert counts[1] == 3


def test_a_missing_page_or_json_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, md=False))
    assert rep == [] and counts == [0, 0, 0]
    rep, counts = _scan(_repo(tmp_path / "b", registry={}))
    # no tally for the two summary counts, and an empty exemption set
    assert len(rep) == 3
    assert counts[1] == 4 and counts[2] == 3
