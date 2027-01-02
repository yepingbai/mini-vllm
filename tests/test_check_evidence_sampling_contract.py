"""A72: the standard's sampling statement must be the one the runners make."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

DOC = """## 4. G3

| 项 | 值 |
| --- | --- |
| 场景 | `decode_b1` |
| 采样 | greedy，`ignore_eos=True`，seed=0 |
"""

BENCH_GATE = '''
def run_case(engine):
    engine.add_request(list(tokens),
        SamplingParams(temperature=0.0, max_tokens=16, ignore_eos=True))


def warm(engine):
    engine.generate(prompts,
        SamplingParams(temperature=0.0, max_tokens=8, ignore_eos=True))


def main():
    torch.manual_seed(0)
'''

ACCURACY = '''
def run(engine):
    result = engine.generate([case["prompt_token_ids"]],
        SamplingParams(
            temperature=0.0,
            max_tokens=len(case["expected_token_ids"]),
            ignore_eos=True,
        ))[0]
    torch.manual_seed(0)
'''

GOLDEN = {"schema_version": 1,
          "generation": {"dtype": "float32", "temperature": 0.0,
                         "ignore_eos": True, "max_new_tokens": 16}}


def _repo(tmp_path, doc=DOC, bench=BENCH_GATE, accuracy=ACCURACY, golden=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "docs" / "RELEASE_STANDARD.md").write_text(doc, encoding="utf-8")
    (repo / "benchmarks" / "bench_gate.py").write_text(bench, encoding="utf-8")
    (repo / "benchmarks" / "check_accuracy.py").write_text(accuracy, encoding="utf-8")
    (repo / "benchmarks" / "golden").mkdir()
    (repo / "benchmarks" / "golden" / "golden.json").write_text(
        json.dumps(GOLDEN if golden is None else golden), encoding="utf-8")
    return repo / "benchmarks" / "ledger"


def _scan(root):
    rep, counts = [], []
    ce.check_sampling_contract(rep, [str(root)], counts)
    return rep, counts


def test_runners_that_obey_the_document_are_quiet(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    # 2 bench_gate sites + 1 accuracy site, each temperature and ignore_eos,
    # two torch seeds and the golden's two values
    assert rep == []
    assert counts == [2, 10, 0]


def test_a_sampling_temperature_the_document_does_not_state_is_flagged(tmp_path):
    bench = BENCH_GATE.replace("temperature=0.0, max_tokens=16",
                               "temperature=0.5, max_tokens=16")
    rep, counts = _scan(_repo(tmp_path, bench=bench))
    assert len(rep) == 1
    assert rep[0]["check"] == "A72-sampling-contract-drift"
    assert rep[0]["level"] == "WARN"
    assert "temperature=0.5" in rep[0]["msg"]
    assert counts == [2, 10, 1]


def test_an_eos_flag_the_document_does_not_state_is_flagged(tmp_path):
    bench = BENCH_GATE.replace("max_tokens=16, ignore_eos=True",
                               "max_tokens=16, ignore_eos=False")
    rep, counts = _scan(_repo(tmp_path, bench=bench))
    assert len(rep) == 1
    assert "ignore_eos=False" in rep[0]["msg"]
    assert counts == [2, 10, 1]


def test_a_seed_the_document_does_not_name_is_flagged(tmp_path):
    bench = BENCH_GATE.replace("torch.manual_seed(0)", "torch.manual_seed(7)")
    rep, counts = _scan(_repo(tmp_path, bench=bench))
    assert len(rep) == 1
    assert "torch.manual_seed(7)" in rep[0]["msg"]
    assert counts == [2, 10, 1]


def test_a_golden_temperature_the_document_does_not_state_is_flagged(tmp_path):
    golden = {"schema_version": 1,
              "generation": {"temperature": 0.7, "ignore_eos": True}}
    rep, counts = _scan(_repo(tmp_path, golden=golden))
    assert len(rep) == 1
    assert "generation.temperature=0.7" in rep[0]["msg"]
    assert counts == [2, 10, 1]


def test_a_golden_without_ignore_eos_is_flagged(tmp_path):
    golden = {"schema_version": 1,
              "generation": {"temperature": 0.0, "ignore_eos": False}}
    rep, counts = _scan(_repo(tmp_path, golden=golden))
    assert len(rep) == 1
    assert "generation.ignore_eos" in rep[0]["msg"]
    assert counts == [2, 10, 1]


def test_a_document_that_stops_stating_the_sampling_line_checks_nothing(tmp_path):
    doc = DOC.replace("| 采样 | greedy，`ignore_eos=True`，seed=0 |\n", "")
    rep, counts = _scan(_repo(tmp_path, doc=doc))
    assert rep == []
    assert counts == [0, 0, 0]
