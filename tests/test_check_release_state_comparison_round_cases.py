"""A gate comparison's rounds carry the cases its config names."""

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

ARM = crs._a_comparison_rounds_carry_the_cases_it_configured_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(cases, rounds):
    return {"config": {"cases": cases}, "rounds": rounds}


FULL = {"round": 1, "decode_b8": 1.0, "decode_b1": 1.0, "prefill_512": 1.0}


def test_a_round_that_carries_the_configured_cases_passes(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8", "decode_b1", "prefill_512"], [FULL]))
    assert ARM(tmp_path) == []


def test_a_round_missing_one_of_two_configured_cases_breaks(tmp_path):
    round_ = {"round": 1, "decode_b8": 1.0}
    _write(tmp_path, "r1", _doc(["decode_b8", "decode_b1"], [round_]))
    assert ARM(tmp_path) == ["r1: round 1 is missing the case decode_b1 its config names"]


def test_a_round_that_carries_extras_alongside_the_cases_passes(tmp_path):
    round_ = dict(FULL, extra_case=1.0, order="ABBA")
    _write(tmp_path, "r1", _doc(["decode_b8", "decode_b1", "prefill_512"], [round_]))
    assert ARM(tmp_path) == []


def test_every_round_is_judged(tmp_path):
    good = {"round": 1, "decode_b8": 1.0, "decode_b1": 1.0}
    bad_round = {"round": 2, "decode_b8": 1.0}
    _write(tmp_path, "a", _doc(["decode_b8", "decode_b1"], [good]))
    _write(tmp_path, "b", _doc(["decode_b8", "decode_b1"], [bad_round]))
    assert len(ARM(tmp_path)) == 1
    assert ARM(tmp_path)[0].startswith("b: ")


def test_only_the_first_bad_round_per_comparison_is_reported(tmp_path):
    missing = {"round": 1, "decode_b8": 1.0}
    also_missing = {"round": 2, "decode_b8": 1.0}
    _write(tmp_path, "r1", _doc(["decode_b8", "decode_b1"], [missing, also_missing]))
    assert len(ARM(tmp_path)) == 1


def test_a_round_carrying_none_of_the_cases_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], [{"round": 1, "order": "ABBA"}]))
    assert ARM(tmp_path) == []


def test_a_round_missing_two_cases_names_the_first_alphabetically(tmp_path):
    _write(tmp_path, "r1", _doc(["alpha", "beta", "gamma"], [{"round": 1, "beta": 1.0}]))
    assert ARM(tmp_path) == ["r1: round 1 is missing the case alpha its config names"]


def test_a_comparison_without_a_config_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"rounds": [FULL]})
    assert ARM(tmp_path) == []


def test_a_comparison_without_cases_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"threads": 8}, "rounds": [FULL]})
    assert ARM(tmp_path) == []


def test_an_empty_case_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc([], [FULL]))
    assert ARM(tmp_path) == []


def test_a_case_list_without_names_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc([1, 2], [FULL]))
    assert ARM(tmp_path) == []


def test_a_comparison_whose_rounds_is_not_a_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"cases": ["decode_b8"]}, "rounds": 4})
    assert ARM(tmp_path) == []


def test_a_round_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], [1, 2]))
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", [1, 2, 3])
    assert ARM(tmp_path) == []


def test_a_directory_without_a_comparison_is_skipped(tmp_path):
    (tmp_path / "benchmarks" / "results" / "gates" / "r1").mkdir(parents=True)
    assert ARM(tmp_path) == []


def test_an_empty_root_passes(tmp_path):
    assert ARM(tmp_path) == []


def test_a_root_without_a_gates_tree_passes(tmp_path):
    (tmp_path / "elsewhere").mkdir()
    assert ARM(tmp_path) == []


def test_the_worktree_passes_the_arm():
    assert ARM(ROOT) == []
