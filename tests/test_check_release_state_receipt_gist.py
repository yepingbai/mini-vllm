"""A receipt that states a gist must state a non-empty line."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _receipt_gist_is_a_stated_line_unbound


def build(tmp_path: Path, rounds: dict[str, object]) -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates"
    for rel, doc in rounds.items():
        path = gates / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, doc: object, name: str = "no_gate.json") -> list[str]:
    return _receipt_gist_is_a_stated_line_unbound(
        build(tmp_path, {f"165252/{name}": doc})
    )


def test_a_stated_gist_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"gist": "relation 非空字符串只读臂"}) == []


def test_an_empty_gist_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"gist": ""})
    assert "gates/165252/no_gate.json states gist=''" in finding
    assert "no line a reader can quote" in finding


def test_a_whitespace_gist_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"gist": "   "})) == 1


def test_a_null_gist_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"gist": None})) == 1


def test_a_list_gist_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"gist": ["a", "b"]})) == 1


def test_a_receipt_without_a_gist_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"cycle": "165252", "decision": "rejected"}) == []


def test_a_non_object_receipt_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, ["gist"]) == []


def test_a_gate_receipt_is_read_too(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"gist": ""}, name="gate.json")) == 1


def test_other_files_in_the_gate_dir_are_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"gist": ""}, name="proposals.json") == []


def test_every_offending_receipt_is_reported(tmp_path: Path) -> None:
    root = build(
        tmp_path,
        {
            "165252/no_gate.json": {"gist": ""},
            "165252/gate.json": {"gist": None},
            "160655/no_gate.json": {"gist": "写了 relation 的提案要写一句非空的话"},
        },
    )
    assert len(_receipt_gist_is_a_stated_line_unbound(root)) == 2


def test_the_finding_names_the_round_and_the_file(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"gist": ""}, name="gate.json")
    assert finding.startswith("gates/165252/gate.json")


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _receipt_gist_is_a_stated_line_unbound(root) == []
