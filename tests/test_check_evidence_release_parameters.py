"""A105: the gate settings the standard documents must equal their defaults."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

DOC = """预热：`--burn-in`（默认 1）
重复：每 variant 4 个 round × 每轮每侧 2 个样本
```bash
--sentinel-cases decode_b8 --sentinel-min-ratio 0.90 --sentinel-max-cv 0.20
```
"""

CODE = '''parser.add_argument("--rounds", type=int, default=4,
                    help="rounds")
parser.add_argument("--min-samples", type=int, default=2, help="samples")
parser.add_argument("--sentinel-min-ratio", type=float, default=0.90)
parser.add_argument("--sentinel-max-cv", type=float, default=0.20)
parser.add_argument("--burn-in", type=int, default=1, help="warm")
'''


def _repo(tmp_path, doc=DOC, code=CODE):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "docs" / "RELEASE_STANDARD.md").write_text(doc, encoding="utf-8")
    (repo / "scripts").mkdir()
    (repo / "scripts" / "run_gate.py").write_text(code, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_release_parameters(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_the_documented_settings_that_match_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [5, 5, 0]


def test_a_sentinel_pair_the_gate_does_not_default_to_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=DOC.replace("--sentinel-max-cv 0.20", "--sentinel-max-cv 0.30")))
    assert len(rep) == 1
    assert "sentinel-max-cv" in rep[0]["msg"]
    assert "0.3" in rep[0]["msg"] and "0.2" in rep[0]["msg"]
    assert counts == [5, 5, 1]


def test_a_burn_in_the_gate_does_not_default_to_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=DOC.replace("默认 1", "默认 3")))
    assert len(rep) == 1
    assert "burn-in" in rep[0]["msg"]
    assert counts[2] == 1


def test_every_stated_round_count_must_match(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=DOC.replace("4 个 round", "4 个 round 5 个 round")))
    assert len(rep) == 1
    assert "rounds = 5" in rep[0]["msg"]
    assert counts == [5, 6, 1]


def test_a_samples_claim_the_gate_does_not_default_to_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=DOC.replace("每轮每侧 2 个样本", "每轮每侧 3 个样本")))
    assert len(rep) == 1
    assert "samples per round and side" in rep[0]["msg"]
    assert counts[2] == 1


def test_a_setting_the_gate_stopped_carrying_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, code=CODE.replace(
        'parser.add_argument("--burn-in", type=int, default=1, help="warm")\n', "")))
    assert len(rep) == 1
    assert "run_gate.py no longer states" in rep[0]["msg"]
    assert counts == [5, 4, 1]


def test_a_setting_the_doc_stopped_stating_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=DOC.replace(" --sentinel-min-ratio 0.90", "")))
    assert len(rep) == 1
    assert "RELEASE_STANDARD.md no longer states" in rep[0]["msg"]
    assert counts == [5, 4, 1]


def test_a_tree_without_the_documents_is_not_an_error(tmp_path):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
