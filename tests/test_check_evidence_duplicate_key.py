"""A293 -- an object may not name the same member twice."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, source, ledger=None, gate=None, version=None):
    root = tmp_path / "repo"
    ledgers = root / "benchmarks" / "ledger"
    ledgers.mkdir(parents=True)
    scripts = root / "scripts"
    scripts.mkdir()
    if source is not None:
        (scripts / "check_evidence.py").write_text(source, encoding="utf-8")
    if ledger is not None:
        (ledgers / "000001.json").write_text(ledger, encoding="utf-8")
    if gate is not None:
        bundle = root / "benchmarks" / "results" / "gates" / "000001"
        bundle.mkdir(parents=True)
        (bundle / "no_gate.json").write_text(gate, encoding="utf-8")
    if version is not None:
        snap = root / "benchmarks" / "results" / "versions" / "v001"
        snap.mkdir(parents=True)
        (snap / "manifest.json").write_text(version, encoding="utf-8")
    return str(ledgers / "000001.json")


def _scan(tmp_path, **kwargs):
    rep = []
    counts = []
    ce.check_duplicate_key(rep, [_repo(tmp_path, **kwargs)], counts)
    return rep, counts


def test_clean_literal_is_clean(tmp_path):
    mod = '''def build():
    return {"cycle": "000001", "decision": "rejected"}
'''
    rep, counts = _scan(tmp_path, source=mod)
    assert counts == [1, 2, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_duplicate_key(rep, [_repo(tmp_path, None)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_repeated_key_in_a_literal_warns(tmp_path):
    mod = '''def build():
    return {"cycle": "1", "cycle": "2"}
'''
    rep, counts = _scan(tmp_path, source=mod)
    assert counts == [1, 2, 1]
    assert {f["check"] for f in rep} == {"A293-duplicate-key"}
    assert all(f["level"] == "WARN" for f in rep)


def test_two_repeats_in_one_literal_report_twice(tmp_path):
    mod = '''def build():
    return {"a": 1, "a": 2, "b": 3, "b": 4}
'''
    rep, counts = _scan(tmp_path, source=mod)
    assert counts == [1, 4, 2]
    assert len(rep) == 2


def test_non_constant_keys_are_skipped(tmp_path):
    mod = '''def build(key):
    return {key: 1, "a": 2}
'''
    rep, counts = _scan(tmp_path, source=mod)
    assert counts == [1, 1, 0]
    assert rep == []


def test_message_names_the_line(tmp_path):
    mod = '''def build():
    return {"a": 1, "a": 2}
'''
    rep, _ = _scan(tmp_path, source=mod)
    assert "line 2" in rep[0]["msg"]
    assert "'a'" in rep[0]["msg"]


def test_finding_points_at_the_literal(tmp_path):
    mod = '''def build():
    return {"a": 1, "a": 2}
'''
    rep, _ = _scan(tmp_path, source=mod)
    assert rep[0]["path"].endswith(os.path.join("scripts", "check_evidence.py"))
    assert rep[0]["line"] == ":2"


def test_repeated_member_in_a_ledger_row_warns(tmp_path):
    rep, counts = _scan(tmp_path, source=None, ledger='{"run_id": "1", "run_id": "2"}\n')
    assert counts == [1, 2, 1]
    assert rep[0]["path"].endswith(os.path.join("benchmark" + "s", "ledger", "000001.json"))


def test_repeated_member_in_a_gate_artifact_warns(tmp_path):
    rep, counts = _scan(tmp_path, source=None, gate='{"cycle": "1", "cycle": "2"}\n')
    assert counts == [1, 2, 1]
    assert rep[0]["path"].endswith("no_gate.json")


def test_repeated_member_nested_in_an_artifact_warns(tmp_path):
    rep, counts = _scan(tmp_path, source=None,
                        ledger='{"outer": {"a": 1, "a": 2}}\n')
    assert counts == [1, 3, 1]
    assert len(rep) == 1


def test_repeated_member_in_a_version_manifest_warns(tmp_path):
    rep, counts = _scan(tmp_path, source=None, version='{"a": 1, "a": 2}\n')
    assert counts == [1, 2, 1]
    assert rep[0]["path"].endswith("manifest.json")
    assert rep[0]["line"] == ""


def test_clean_artifacts_are_silent(tmp_path):
    rep, counts = _scan(tmp_path, source=None, ledger='{"a": 1}\n',
                        gate='{"b": [1, 2]}\n', version='{"c": {"d": 1}}\n')
    assert counts == [3, 4, 0]
    assert rep == []


def test_unparsable_script_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, source="def broken(:\n", ledger='{"a": 1}\n')
    assert counts == [1, 1, 0]
    assert rep == []


def test_non_json_artifacts_are_ignored(tmp_path):
    root = tmp_path / "repo"
    bundle = root / "benchmarks" / "results" / "gates" / "000001"
    bundle.mkdir(parents=True)
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    (root / "scripts").mkdir()
    (bundle / "notes.txt").write_text('{"a": 1, "a": 2}\n', encoding="utf-8")
    rep = []
    counts = []
    ce.check_duplicate_key(rep, [str(root / "benchmarks" / "ledger" / "000001.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []
