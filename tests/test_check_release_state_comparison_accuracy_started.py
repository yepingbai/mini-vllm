"""A gate comparison's accuracy sweep started after the comparison it certifies."""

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

ARM = crs._a_comparison_accuracy_started_after_the_comparison_it_certifies_unbound

WRITTEN = "2026-12-03T00:11:23+0800"
LATER = "2026-12-03T00:14:49+0800"
EARLIER = "2026-12-03T00:08:00+0800"


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(written, started):
    return {"created_at": written, "accuracy": {"started_at": started}}


def test_a_sweep_that_starts_after_the_write_passes(tmp_path):
    _write(tmp_path, "r1", _doc(WRITTEN, LATER))
    assert ARM(tmp_path) == []


def test_a_sweep_that_starts_on_the_same_second_passes(tmp_path):
    _write(tmp_path, "r1", _doc(WRITTEN, WRITTEN))
    assert ARM(tmp_path) == []


def test_a_sweep_that_starts_before_the_write_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(WRITTEN, EARLIER))
    assert ARM(tmp_path) == [
        f"r1: its accuracy sweep started at {EARLIER!r}, before the "
        f"comparison it certifies was written at {WRITTEN!r}"
    ]


def test_a_sweep_one_second_early_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(WRITTEN, "2026-12-03T00:11:22+0800"))
    assert len(ARM(tmp_path)) == 1


def test_a_block_without_a_start_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"created_at": WRITTEN, "accuracy": {}})
    assert ARM(tmp_path) == []


def test_a_comparison_without_a_write_time_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"started_at": EARLIER}})
    assert ARM(tmp_path) == []


def test_a_start_that_is_not_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"created_at": WRITTEN, "accuracy": {"started_at": 7}})
    assert ARM(tmp_path) == []


def test_a_write_time_that_is_not_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"created_at": 7, "accuracy": {"started_at": EARLIER}})
    assert ARM(tmp_path) == []


def test_a_start_that_does_not_parse_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(WRITTEN, "yesterday"))
    assert ARM(tmp_path) == []


def test_a_write_time_that_does_not_parse_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc("soon", LATER))
    assert ARM(tmp_path) == []


def test_an_utc_z_stamp_is_read(tmp_path):
    _write(tmp_path, "r1", _doc("2026-12-03T00:11:23Z", "2026-12-03T00:14:49Z"))
    assert ARM(tmp_path) == []


def test_two_z_stamps_out_of_order_break(tmp_path):
    _write(tmp_path, "r1", _doc("2026-12-03T00:11:23Z", "2026-12-03T00:08:00Z"))
    assert len(ARM(tmp_path)) == 1


def test_a_comparison_without_an_accuracy_block_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"created_at": WRITTEN, "metrics": {}})
    assert ARM(tmp_path) == []


def test_each_comparison_is_reported_by_its_directory(tmp_path):
    _write(tmp_path, "r1", _doc(WRITTEN, LATER))
    _write(tmp_path, "r2", _doc(WRITTEN, EARLIER))
    assert len(ARM(tmp_path)) == 1
    assert ARM(tmp_path)[0].startswith("r2: ")


def test_every_comparison_is_read(tmp_path):
    _write(tmp_path, "r1", _doc(WRITTEN, EARLIER))
    _write(tmp_path, "r2", _doc(WRITTEN, EARLIER))
    assert len(ARM(tmp_path)) == 2


def test_a_directory_without_a_comparison_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "no_gate.json").write_text(json.dumps(_doc(WRITTEN, EARLIER)))
    assert ARM(tmp_path) == []


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
