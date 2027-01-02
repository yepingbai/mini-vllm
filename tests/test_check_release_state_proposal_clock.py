"""A proposal must not be stamped before the round that filed it opened."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _a_proposal_clock_is_not_earlier_than_its_round_unbound


_MISSING: object = object()


def build(tmp_path: Path, proposals: object, run_id: str = "055741") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "proposals.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"cycle": run_id, "proposals": proposals}), encoding="utf-8")
    return tmp_path


def filed(filed_clock: object = _MISSING, proposal_id: str = "055741-p1") -> dict[str, object]:
    payload: dict[str, object] = {"id": proposal_id, "title": "a proposal"}
    if filed_clock is not _MISSING:
        payload["filed_clock"] = filed_clock
    return payload


def one(tmp_path: Path, proposals: object, run_id: str = "055741") -> list[str]:
    return _a_proposal_clock_is_not_earlier_than_its_round_unbound(build(tmp_path, proposals, run_id))


def test_a_filing_after_the_round_opened_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, [filed("06:02:11")]) == []


def test_a_filing_at_the_rounds_own_clock_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, [filed("05:57:41")]) == []


def test_a_filing_before_the_round_opened_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [filed("05:41:02")])
    assert "earlier than the round's own clock 05:57:41" in finding


def test_a_clock_that_is_not_hh_mm_ss_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [filed("6:2:1")])
    assert "not an HH:MM:SS clock" in finding


def test_an_hour_out_of_range_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [filed("25:00:00")])
    assert "not an HH:MM:SS clock" in finding


def test_a_minute_out_of_range_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [filed("05:97:00")])
    assert "not an HH:MM:SS clock" in finding


def test_a_clock_that_is_not_text_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [filed(55741)])
    assert "not an HH:MM:SS clock" in finding


def test_a_filing_that_crossed_midnight_is_not_judged_backwards(tmp_path: Path) -> None:
    assert one(tmp_path, [filed("00:00:10")], run_id="235900") == []


def test_a_filing_exactly_twelve_hours_early_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [filed("05:57:41")], run_id="175741")
    assert "earlier than the round's own clock" in finding


def test_a_proposal_without_a_filed_clock_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [filed()]) == []


def test_a_round_named_without_six_digits_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [filed("05:41:02")], run_id="05574x") == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "055741" / "proposals.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([filed("05:41:02")]), encoding="utf-8")
    assert _a_proposal_clock_is_not_earlier_than_its_round_unbound(tmp_path) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _a_proposal_clock_is_not_earlier_than_its_round_unbound(root) == []
