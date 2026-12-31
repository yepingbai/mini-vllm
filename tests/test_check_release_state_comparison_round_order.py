"""A gate comparison alternates the order of consecutive rounds."""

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

ARM = crs._a_comparison_alternates_the_order_of_its_rounds_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _rounds(*orders):
    return {"rounds": [{"round": i + 1, "order": o} for i, o in enumerate(orders)]}


def test_alternating_orders_pass(tmp_path):
    _write(tmp_path, "r1", _rounds("ABBA", "BAAB", "ABBA", "BAAB"))
    assert ARM(tmp_path) == []


def test_the_reverse_start_passes(tmp_path):
    _write(tmp_path, "r1", _rounds("BAAB", "ABBA", "BAAB", "ABBA"))
    assert ARM(tmp_path) == []


def test_two_neighbouring_rounds_in_the_same_order_break(tmp_path):
    _write(tmp_path, "r1", _rounds("ABBA", "ABBA"))
    assert ARM(tmp_path) == [
        "r1: files two neighbouring rounds in the same order 'ABBA', so its rounds do not alternate"
    ]


def test_a_repeat_later_in_the_run_breaks(tmp_path):
    _write(tmp_path, "r1", _rounds("ABBA", "BAAB", "BAAB", "ABBA"))
    assert ARM(tmp_path) == [
        "r1: files two neighbouring rounds in the same order 'BAAB', so its rounds do not alternate"
    ]


def test_a_four_round_repeat_breaks_the_same_way(tmp_path):
    _write(tmp_path, "r1", _rounds("ABBA", "BAAB", "ABBA", "ABBA"))
    assert ARM(tmp_path) == [
        "r1: files two neighbouring rounds in the same order 'ABBA', so its rounds do not alternate"
    ]


def test_a_single_round_passes(tmp_path):
    _write(tmp_path, "r1", _rounds("ABBA"))
    assert ARM(tmp_path) == []


def test_an_empty_round_list_passes(tmp_path):
    _write(tmp_path, "r1", {"rounds": []})
    assert ARM(tmp_path) == []


def test_a_comparison_without_rounds_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"run_id": "r1"})
    assert ARM(tmp_path) == []


def test_rounds_that_are_not_a_list_are_skipped(tmp_path):
    _write(tmp_path, "r1", {"rounds": "ABBA"})
    assert ARM(tmp_path) == []


def test_a_round_without_an_order_is_skipped_and_the_kept_orders_compare(tmp_path):
    _write(tmp_path, "r1", {"rounds": [{"round": 1, "order": "ABBA"}, {"round": 2}, {"round": 3, "order": "ABBA"}]})
    assert ARM(tmp_path) == [
        "r1: files two neighbouring rounds in the same order 'ABBA', so its rounds do not alternate"
    ]


def test_an_order_that_is_not_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"rounds": [{"round": 1, "order": "ABBA"}, {"round": 2, "order": 2}]})
    assert ARM(tmp_path) == []


def test_a_round_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"rounds": ["ABBA", {"round": 2, "order": "ABBA"}]})
    assert ARM(tmp_path) == []


def test_skipped_entries_do_not_bridge_a_repeat(tmp_path):
    _write(tmp_path, "r1", {"rounds": [{"order": "ABBA"}, {"order": "BAAB"}, {"order": "ABBA"}]})
    assert ARM(tmp_path) == []


def test_a_non_object_comparison_is_skipped(tmp_path):
    _write(tmp_path, "r1", ["ABBA"])
    assert ARM(tmp_path) == []


def test_only_the_first_repeat_per_comparison_is_reported(tmp_path):
    _write(tmp_path, "r1", _rounds("ABBA", "ABBA", "ABBA"))
    assert len(ARM(tmp_path)) == 1


def test_each_comparison_is_judged_on_its_own(tmp_path):
    _write(tmp_path, "r1", _rounds("ABBA", "BAAB"))
    _write(tmp_path, "r2", _rounds("BAAB", "BAAB"))
    assert ARM(tmp_path) == [
        "r2: files two neighbouring rounds in the same order 'BAAB', so its rounds do not alternate"
    ]


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
