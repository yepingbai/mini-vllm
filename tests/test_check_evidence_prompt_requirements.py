"""A106: the numbers the cycle prompt orders must equal what enforces them."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

DOC = """门禁：perf_index≥1.03 且 accuracy 12/12 且 pytest 全绿且 4 轮中位数>1.0
```bash
python scripts/run_gate.py --rounds 4 --accuracy
```
"""

CODE = '''parser.add_argument("--rounds", type=int, default=4,
                    help="rounds")
parser.add_argument("--min-perf-index", type=float, default=1.03,
                    help="bar")
'''


def _golden(cases=12):
    return json.dumps({"accuracy_cases": [{"id": f"c{i}"} for i in range(cases)], "perf_cases": []})


def _repo(tmp_path, doc=DOC, code=CODE, golden=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "benchmarks" / "golden").mkdir()
    (repo / "benchmarks" / "golden" / "golden.json").write_text(
        golden if golden is not None else _golden(), encoding="utf-8")
    (repo / "docs").mkdir()
    (repo / "docs" / "SCHEDULED_CYCLE_PROMPT.md").write_text(doc, encoding="utf-8")
    (repo / "scripts").mkdir()
    (repo / "scripts" / "run_gate.py").write_text(code, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_prompt_requirements(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_the_stated_requirements_that_match_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [3, 3, 0]


def test_a_bar_the_gate_does_not_default_to_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=DOC.replace("perf_index≥1.03", "perf_index≥1.05")))
    assert len(rep) == 1
    assert "perf_index bar" in rep[0]["msg"]
    assert "1.05" in rep[0]["msg"] and "1.03" in rep[0]["msg"]
    assert counts == [3, 3, 1]


def test_a_round_count_the_gate_does_not_default_to_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=DOC.replace("--rounds 4", "--rounds 8")))
    assert len(rep) == 1
    assert "gate rounds" in rep[0]["msg"]
    assert "8" in rep[0]["msg"] and "4" in rep[0]["msg"]
    assert counts == [3, 3, 1]


def test_an_accuracy_fraction_the_prompt_states_must_be_a_full_pass(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=DOC.replace("accuracy 12/12", "accuracy 11/12")))
    assert len(rep) == 1
    assert "requires accuracy 11/12" in rep[0]["msg"]
    assert counts == [3, 3, 1]


def test_a_fraction_the_golden_cannot_produce_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, golden=_golden(13)))
    assert len(rep) == 1
    assert "freezes 13 accuracy case(s)" in rep[0]["msg"]
    assert counts == [3, 3, 1]


def test_a_bar_the_gate_stopped_carrying_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, code=CODE.replace(
        'parser.add_argument("--min-perf-index", type=float, default=1.03,\n                    help="bar")\n', "")))
    assert len(rep) == 1
    assert "run_gate.py no longer both state" in rep[0]["msg"]
    assert counts == [3, 2, 1]


def test_a_prompt_that_stopped_stating_accuracy_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=DOC.replace("且 accuracy 12/12", "")))
    assert len(rep) == 1
    assert "no longer states an accuracy fraction" in rep[0]["msg"]
    assert counts == [3, 2, 1]


def test_a_tree_without_the_documents_is_not_an_error(tmp_path):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
