"""A96: the gate registry's self-description must still be its writer's."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

WRITER = '''"""writer"""
SCHEMA_VERSION = 1


def build():
    return {
        "schema_version": SCHEMA_VERSION,
        "source": "benchmarks/ledger/*.json",
        "rule": "scripts.record_ledger.reproducibility",
        "entries": [],
    }
'''

RULE_MODULE = '''def reproducibility(comparison):
    return None
'''

GOOD = {
    "schema_version": 1,
    "source": "benchmarks/ledger/*.json",
    "rule": "scripts.record_ledger.reproducibility",
    "entries": [],
}


def _repo(tmp_path, registry=GOOD, writer=WRITER, rule=RULE_MODULE):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "benchmarks" / "results").mkdir(parents=True)
    (repo / "scripts").mkdir(parents=True)
    if writer is not None:
        (repo / "scripts" / "gate_registry.py").write_text(writer, encoding="utf-8")
    if rule is not None:
        (repo / "scripts" / "record_ledger.py").write_text(rule, encoding="utf-8")
    if registry is not None:
        text = registry if isinstance(registry, str) else json.dumps(registry)
        (repo / "benchmarks" / "results" / "gate_registry.json").write_text(text, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_registry_contract(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_registry_that_repeats_its_writer_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 4, 0]


def test_a_bumped_schema_version_is_flagged(tmp_path):
    reg = dict(GOOD, schema_version=2)
    rep, counts = _scan(_repo(tmp_path, registry=reg))
    assert len(rep) == 1 and counts[2] == 1
    assert "schema_version 2" in rep[0]["msg"]


def test_a_stale_source_is_flagged(tmp_path):
    reg = dict(GOOD, source="benchmarks/results/gates/*")
    rep, _ = _scan(_repo(tmp_path, registry=reg))
    assert len(rep) == 1 and rep[0]["check"] == "A96-registry-contract-drift"


def test_a_rule_that_names_nothing_is_flagged(tmp_path):
    rule = "def other(comparison):\n    return None\n"
    rep, counts = _scan(_repo(tmp_path, rule=rule))
    assert len(rep) == 1 and "defines no module-level" in rep[0]["msg"]
    assert counts[1] == 4 and counts[2] == 1


def test_an_unreadable_registry_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, registry="{not json"))
    assert len(rep) == 1 and counts[0] == 0 and counts[2] == 1


def test_without_a_writer_or_a_registry_the_arm_stays_silent(tmp_path):
    assert _scan(_repo(tmp_path, registry=None)) == ([], [0, 0, 0])
    assert _scan(_repo(tmp_path / "b", writer=None)) == ([], [0, 0, 0])
