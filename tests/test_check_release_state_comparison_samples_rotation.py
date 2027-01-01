"""A gate comparison files the samples its declared rotation performs."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "check_release_state", ROOT / "scripts" / "check_release_state.py"
)
assert SPEC is not None and SPEC.loader is not None
crs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(crs)

ARM = crs._a_comparison_samples_are_the_rotation_it_declares_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(doc))


def _doc(samples=8, reps=1, rounds=4):
    return {
        "config": {"reps": reps, "rounds": rounds},
        "metrics": {
            "decode_b8": {"baseline": {"samples": samples}, "candidate": {"samples": samples}},
            "decode_b1": {"baseline": {"samples": samples}, "candidate": {"samples": samples}},
        },
    }


def test_the_declared_rotation_passes(tmp_path):
    _write(tmp_path, "r1", _doc(samples=8, reps=1, rounds=4))
    assert ARM(tmp_path) == []


def test_two_reps_over_four_rounds_passes(tmp_path):
    _write(tmp_path, "r1", _doc(samples=16, reps=2, rounds=4))
    assert ARM(tmp_path) == []


def test_one_round_one_rep_passes(tmp_path):
    _write(tmp_path, "r1", _doc(samples=2, reps=1, rounds=1))
    assert ARM(tmp_path) == []


def test_a_short_side_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(samples=6, reps=1, rounds=4))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json files 6 samples for baseline on decode_b1, but 1 reps"
        " over 4 rounds measures a side 8 times",
        "gates/r1/comparison.json files 6 samples for candidate on decode_b1, but 1 reps"
        " over 4 rounds measures a side 8 times",
        "gates/r1/comparison.json files 6 samples for baseline on decode_b8, but 1 reps"
        " over 4 rounds measures a side 8 times",
        "gates/r1/comparison.json files 6 samples for candidate on decode_b8, but 1 reps"
        " over 4 rounds measures a side 8 times",
    ]


def test_a_long_side_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(samples=12, reps=1, rounds=4))
    assert len(ARM(tmp_path)) == 4


def test_a_missing_samples_skips(tmp_path):
    _write(tmp_path, "r1", {"config": {"reps": 1, "rounds": 4},
                            "metrics": {"decode_b8": {"baseline": {}}}})
    assert ARM(tmp_path) == []


def test_a_missing_reps_skips(tmp_path):
    _write(tmp_path, "r1", {"config": {"rounds": 4},
                            "metrics": {"decode_b8": {"baseline": {"samples": 6}}}})
    assert ARM(tmp_path) == []


def test_a_missing_rounds_skips(tmp_path):
    _write(tmp_path, "r1", {"config": {"reps": 1},
                            "metrics": {"decode_b8": {"baseline": {"samples": 6}}}})
    assert ARM(tmp_path) == []


def test_a_missing_config_skips(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": {"baseline": {"samples": 6}}}})
    assert ARM(tmp_path) == []


def test_a_missing_metrics_skips(tmp_path):
    _write(tmp_path, "r1", {"config": {"reps": 1, "rounds": 4}})
    assert ARM(tmp_path) == []


def test_a_config_that_is_not_an_object_skips(tmp_path):
    _write(tmp_path, "r1", {"config": [1], "metrics": {}})
    assert ARM(tmp_path) == []


def test_a_string_reps_skips(tmp_path):
    _write(tmp_path, "r1", {"config": {"reps": "1", "rounds": 4},
                            "metrics": {"decode_b8": {"baseline": {"samples": 6}}}})
    assert ARM(tmp_path) == []


def test_a_bool_reps_skips(tmp_path):
    _write(tmp_path, "r1", {"config": {"reps": True, "rounds": 4},
                            "metrics": {"decode_b8": {"baseline": {"samples": 6}}}})
    assert ARM(tmp_path) == []


def test_a_bool_samples_skips(tmp_path):
    _write(tmp_path, "r1", {"config": {"reps": 1, "rounds": 4},
                            "metrics": {"decode_b8": {"baseline": {"samples": True}}}})
    assert ARM(tmp_path) == []


def test_a_side_that_is_not_an_object_skips(tmp_path):
    _write(tmp_path, "r1", {"config": {"reps": 1, "rounds": 4},
                            "metrics": {"decode_b8": {"baseline": 3}}})
    assert ARM(tmp_path) == []


def test_a_case_that_is_not_an_object_skips(tmp_path):
    _write(tmp_path, "r1", {"config": {"reps": 1, "rounds": 4},
                            "metrics": {"decode_b8": [1, 2]}})
    assert ARM(tmp_path) == []


def test_a_doc_that_is_not_an_object_skips(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps([1, 2]))
    assert ARM(tmp_path) == []


def test_a_missing_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []


def test_each_breaking_run_is_named(tmp_path):
    _write(tmp_path, "r1", _doc(samples=6))
    _write(tmp_path, "r2", _doc(samples=10))
    _write(tmp_path, "r3", _doc(samples=8))
    found = ARM(tmp_path)
    assert len(found) == 8
    assert all("r1" in m or "r2" in m for m in found)
