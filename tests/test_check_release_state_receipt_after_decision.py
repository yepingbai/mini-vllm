"""A receipt cannot be stamped before the ruling it files."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_receipt_is_assembled_after_the_decision_it_files_unbound,
)


_MISSING: object = object()


def build(
    tmp_path: Path,
    receipt: object,
    decision: object = _MISSING,
    name: str = "151513",
    receipt_name: str = "no_gate.json",
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    (base / receipt_name).write_text(json.dumps(receipt), encoding="utf-8")
    if decision is not _MISSING:
        (base / "proposals_decision.json").write_text(
            json.dumps(decision), encoding="utf-8"
        )
    return tmp_path


def one(
    tmp_path: Path,
    receipt: object,
    decision: object = _MISSING,
    receipt_name: str = "no_gate.json",
) -> list[str]:
    return _a_receipt_is_assembled_after_the_decision_it_files_unbound(
        build(tmp_path, receipt, decision, receipt_name=receipt_name)
    )


def receipt(created_at: object = _MISSING) -> dict[str, object]:
    payload: dict[str, object] = {"kind": "no_gate", "decision": "rejected"}
    if created_at is not _MISSING:
        payload["created_at"] = created_at
    return payload


def decision(decided_at: object = _MISSING) -> dict[str, object]:
    payload: dict[str, object] = {"run_id": "151513", "approved_proposal": "151513-p5"}
    if decided_at is not _MISSING:
        payload["decided_at"] = decided_at
    return payload


def test_a_receipt_stamped_after_the_ruling_is_clean(tmp_path: Path) -> None:
    assert one(
        tmp_path, receipt("2026-12-26T15:20:07+08:00"), decision("2026-12-26T15:19:31+08:00")
    ) == []


def test_a_receipt_stamped_at_the_ruling_second_is_clean(tmp_path: Path) -> None:
    assert one(
        tmp_path, receipt("2026-12-26T15:19:31+08:00"), decision("2026-12-26T15:19:31+08:00")
    ) == []


def test_mixed_offsets_are_compared_as_instants(tmp_path: Path) -> None:
    assert one(
        tmp_path, receipt("2026-12-26T07:20:07Z"), decision("2026-12-26T15:19:31+08:00")
    ) == []


def test_a_receipt_stamped_before_the_ruling_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(
        tmp_path, receipt("2026-12-26T14:00:00+08:00"), decision("2026-12-26T15:19:31+08:00")
    )
    assert "it is stamped 2026-12-26T14:00:00+08:00" in finding


def test_the_finding_names_the_ruling_it_files(tmp_path: Path) -> None:
    (finding,) = one(
        tmp_path, receipt("2026-12-26T14:00:00+08:00"), decision("2026-12-26T15:19:31+08:00")
    )
    assert "before the ruling it files at 2026-12-26T15:19:31+08:00" in finding


def test_the_finding_names_the_receipt(tmp_path: Path) -> None:
    (finding,) = one(
        tmp_path, receipt("2026-12-26T14:00:00+08:00"), decision("2026-12-26T15:19:31+08:00")
    )
    assert finding.startswith("gates/151513/no_gate.json: ")


def test_a_gate_receipt_is_read_too(tmp_path: Path) -> None:
    (finding,) = one(
        tmp_path,
        receipt("2026-12-26T14:00:00+08:00"),
        decision("2026-12-26T15:19:31+08:00"),
        receipt_name="gate.json",
    )
    assert finding.startswith("gates/151513/gate.json: ")


def test_a_receipt_without_a_decision_beside_it_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, receipt("2026-12-26T14:00:00+08:00")) == []


def test_a_receipt_without_a_stamp_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, receipt(), decision("2026-12-26T15:19:31+08:00")) == []


def test_a_decision_without_a_stamp_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, receipt("2026-12-26T14:00:00+08:00"), decision()) == []


def test_an_unparseable_receipt_stamp_is_not_judged(tmp_path: Path) -> None:
    assert one(
        tmp_path, receipt("a while ago"), decision("2026-12-26T15:19:31+08:00")
    ) == []


def test_an_unparseable_decision_stamp_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, receipt("2026-12-26T14:00:00+08:00"), decision("soon")) == []


def test_a_non_string_stamp_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, receipt(151513), decision("2026-12-26T15:19:31+08:00")) == []


def test_a_list_shaped_receipt_is_not_judged(tmp_path: Path) -> None:
    assert one(
        tmp_path, [receipt("2026-12-26T14:00:00+08:00")], decision("2026-12-26T15:19:31+08:00")
    ) == []


def test_a_tree_without_gates_is_clean(tmp_path: Path) -> None:
    assert _a_receipt_is_assembled_after_the_decision_it_files_unbound(tmp_path) == []
