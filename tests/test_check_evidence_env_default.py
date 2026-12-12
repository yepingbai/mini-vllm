"""A298 -- one environment variable may not carry two different fallbacks."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, files):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    for name, text in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, files):
    rep = []
    counts = []
    ce.check_env_default(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_one_fallback_is_clean(tmp_path):
    files = {
        "scripts/a.py": 'A = os.environ.get("MINI_VLLM_BENCH_MODEL", "")\n',
        "benchmarks/b.py": 'B = os.environ.get("MINI_VLLM_BENCH_MODEL", "")\n',
    }
    rep, counts = _scan(tmp_path, files)
    assert counts == [2, 2, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_env_default(rep, [_repo(tmp_path, {})], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_two_fallbacks_warn_on_both_sites(tmp_path):
    files = {
        "scripts/a.py": 'A = os.environ.get("MINI_VLLM_BENCH_MODEL", "")\n',
        "benchmarks/b.py": 'B = os.environ.get("MINI_VLLM_BENCH_MODEL", "/models/x")\n',
    }
    rep, counts = _scan(tmp_path, files)
    assert counts == [2, 2, 1]
    assert {f["check"] for f in rep} == {"A298-env-default"}
    assert len(rep) == 2
    assert all(f["level"] == "WARN" for f in rep)


def test_the_majority_fallback_blames_the_outlier(tmp_path):
    mod = (
        'A = os.environ.get("K", "")\n'
        'B = os.environ.get("K", "")\n'
        'C = os.environ.get("K", "")\n'
        'D = os.environ.get("K", "/models/x")\n'
    )
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 4, 1]
    assert len(rep) == 1
    assert rep[0]["line"] == ":4"


def test_a_missing_fallback_differs_from_an_empty_one(tmp_path):
    files = {
        "scripts/a.py": 'A = os.environ.get("K")\n',
        "scripts/b.py": 'B = os.environ.get("K", "")\n',
    }
    rep, counts = _scan(tmp_path, files)
    assert counts == [2, 2, 1]
    assert any("<no fallback>" in f["msg"] for f in rep)


def test_os_getenv_is_read_too(tmp_path):
    files = {
        "scripts/a.py": 'A = os.getenv("K", "a")\n',
        "scripts/b.py": 'B = os.environ.get("K", "b")\n',
    }
    rep, counts = _scan(tmp_path, files)
    assert counts == [2, 2, 1]
    assert len(rep) == 2


def test_a_computed_name_is_skipped(tmp_path):
    mod = 'A = os.environ.get(NAME, "a")\nB = os.environ.get("K2", "b")\n'
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_tie_blames_every_site(tmp_path):
    mod = (
        'A = os.environ.get("K", "a")\n'
        'B = os.environ.get("K", "a")\n'
        'C = os.environ.get("K", "b")\n'
        'D = os.environ.get("K", "b")\n'
    )
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 4, 1]
    assert len(rep) == 4


def test_tests_are_in_scope(tmp_path):
    files = {
        "scripts/a.py": 'A = os.environ.get("K", "")\n',
        "tests/test_x.py": 'B = os.environ.get("K", "other")\n',
    }
    rep, counts = _scan(tmp_path, files)
    assert counts == [2, 2, 1]
    assert len(rep) == 2


def test_archived_gate_scripts_are_out_of_scope(tmp_path):
    files = {
        "scripts/a.py": 'A = os.environ.get("K", "")\n',
        "benchmarks/results/gates/001/x.py": 'B = os.environ.get("K", "/old")\n',
    }
    rep, counts = _scan(tmp_path, files)
    assert counts == [1, 1, 0]
    assert rep == []


def test_message_names_the_variable_and_both_fallbacks(tmp_path):
    files = {
        "scripts/a.py": 'A = os.environ.get("MINI_VLLM_BENCH_MODEL", "")\n',
        "benchmarks/bench_cpu.py": 'B = os.environ.get("MINI_VLLM_BENCH_MODEL", "/models/x")\n',
    }
    rep, _ = _scan(tmp_path, files)
    assert any("MINI_VLLM_BENCH_MODEL" in f["msg"] for f in rep)
    assert any("/models/x" in f["msg"] for f in rep)
    assert any('""' in f["msg"] for f in rep)


def test_finding_points_at_the_read(tmp_path):
    files = {
        "scripts/a.py": 'A = os.environ.get("K", "")\n',
        "benchmarks/bench_cpu.py": '\n\nB = os.environ.get("K", "/m")\n',
    }
    rep, _ = _scan(tmp_path, files)
    hit = [f for f in rep if f["path"].endswith(os.path.join("benchmarks", "bench_cpu.py"))]
    assert hit and hit[0]["line"] == ":3"


def test_two_names_each_consistent_are_clean(tmp_path):
    mod = (
        'A = os.environ.get("K1", "")\n'
        'B = os.environ.get("K2", "8")\n'
        'C = os.environ.get("K1", "")\n'
        'D = os.environ.get("K2", "8")\n'
    )
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 4, 0]
    assert rep == []


def test_an_unparsable_file_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, {"scripts/check_evidence.py": "def broken(:\n"})
    assert counts == [0, 0, 0]
    assert rep == []
