"""Every lane verdict must say why that lane ended where it did."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    VERDICT_REASON_GRANDFATHERED,
    _each_verdict_says_why_unbound,
)


def build(tmp_path: Path, verdicts: object, run_id: str = "022051") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "proposals.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {"cycle": run_id}
    if verdicts is not _MISSING:
        payload["verdicts"] = verdicts
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


class _Missing:
    pass


_MISSING = _Missing()


def one(tmp_path: Path, verdicts: object, run_id: str = "022051") -> list[str]:
    return _each_verdict_says_why_unbound(build(tmp_path, verdicts, run_id))


def test_a_stated_reason_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, [{"lane": "lane1", "verdict": "approved", "reason": "锁协议里一处可测的谎"}]) == []


def test_a_missing_key_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, _MISSING) == []


def test_an_empty_reason_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"verdict": "rejected", "reason": "   "}])
    assert "does not say why" in finding


def test_a_padded_reason_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"verdict": "rejected", "reason": " 变量太小"}])
    assert "whitespace to trim" in finding


def test_a_wrapping_reason_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"verdict": "rejected", "reason": "第一行\n第二行"}])
    assert "second line" in finding


def test_a_missing_verdict_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"reason": "有理由但没判词"}])
    assert "names no verdict" in finding


def test_an_entry_without_a_reason_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [{"verdict": "rejected"}]) == []


def test_a_structured_reason_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [{"verdict": "rejected", "reason": {"why": "结构"}}]) == []


def test_a_mapping_shaped_verdicts_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"lane1": "approved"}) == []


def test_an_entry_that_is_not_a_mapping_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, ["lane1 approved"]) == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "022051" / "proposals.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
    assert _each_verdict_says_why_unbound(tmp_path) == []


def test_the_grandfathered_round_is_not_judged(tmp_path: Path) -> None:
    assert "124836" in VERDICT_REASON_GRANDFATHERED
    assert one(tmp_path, [{"verdict": "rejected", "reason": " 裁白"}], run_id="124836") == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _each_verdict_says_why_unbound(root) == []
