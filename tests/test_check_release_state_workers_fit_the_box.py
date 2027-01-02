"""A gate asks for no more workers than the box it stamps has CPUs."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _the_workers_a_gate_asks_for_fit_the_box_it_states_unbound,
)


_MISSING: object = object()


def build(
    tmp_path: Path,
    provenance: object = _MISSING,
    config: object = _MISSING,
    name: str = "164603",
    extra: object = _MISSING,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {"run_id": name, "schema_version": 2}
    if provenance is not _MISSING:
        payload["provenance"] = provenance
    if config is not _MISSING:
        payload["config"] = config
    if extra is not _MISSING:
        payload["metrics"] = extra
    (base / "comparison.json").write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, provenance: object, config: object) -> list[str]:
    return _the_workers_a_gate_asks_for_fit_the_box_it_states_unbound(
        build(tmp_path, provenance, config)
    )


def prov(cpus: object = 32) -> dict[str, object]:
    return {"python_version": "3.11.6", "cpu_count": cpus}


def cfg(threads: object = 8) -> dict[str, object]:
    return {"rounds": 4, "reps": 1, "threads": threads}


def test_eight_workers_on_a_thirty_two_cpu_box_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, prov(), cfg()) == []


def test_eight_workers_on_an_eight_cpu_box_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, prov(8), cfg(8)) == []


def test_eight_workers_on_a_four_cpu_box_is_flagged(tmp_path: Path) -> None:
    report = one(tmp_path, prov(4), cfg(8))
    assert len(report) == 1
    assert "8 worker" in report[0]
    assert "4 CPUs" in report[0]
    assert "164603" in report[0]


def test_one_worker_on_zero_cpus_is_flagged(tmp_path: Path) -> None:
    report = one(tmp_path, prov(0), cfg(1))
    assert len(report) == 1
    assert "1 worker" in report[0] and "0 CPUs" in report[0]


def test_sixteen_workers_on_two_cpus_is_flagged(tmp_path: Path) -> None:
    report = one(tmp_path, prov(2), cfg(16))
    assert len(report) == 1
    assert "16 worker" in report[0]


def test_a_missing_thread_count_is_not_a_violation(tmp_path: Path) -> None:
    assert one(tmp_path, prov(4), {"rounds": 4}) == []


def test_a_missing_cpu_count_is_not_a_violation(tmp_path: Path) -> None:
    assert one(tmp_path, {"python_version": "3.11.6"}, cfg(16)) == []


def test_a_boolean_thread_count_is_not_a_count(tmp_path: Path) -> None:
    assert one(tmp_path, prov(1), cfg(True)) == []


def test_a_boolean_cpu_count_is_not_a_count(tmp_path: Path) -> None:
    assert one(tmp_path, prov(False), cfg(8)) == []


def test_a_string_thread_count_is_not_a_count(tmp_path: Path) -> None:
    assert one(tmp_path, prov(4), cfg("8")) == []


def test_a_float_cpu_count_is_not_a_whole_count(tmp_path: Path) -> None:
    assert one(tmp_path, prov(4.0), cfg(8)) == []


def test_a_comparison_without_provenance_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, _MISSING, cfg(8)) == []


def test_a_comparison_without_config_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, prov(4), _MISSING) == []


def test_a_provenance_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [32], cfg(8)) == []


def test_a_repo_with_no_gate_archive_reports_nothing(tmp_path: Path) -> None:
    assert _the_workers_a_gate_asks_for_fit_the_box_it_states_unbound(tmp_path) == []
