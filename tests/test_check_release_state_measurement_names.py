"""A record's measurements must name every number they report."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _measurement_names_say_what_was_measured_unbound


def build(tmp_path: Path, measurements: object, run_id: str = "001746") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "lane_p5.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {"cycle": run_id}
    if measurements is not _MISSING:
        payload["measurements"] = measurements
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


class _Missing:
    pass


_MISSING = _Missing()


def one(tmp_path: Path, measurements: object) -> list[str]:
    return _measurement_names_say_what_was_measured_unbound(build(tmp_path, measurements))


def test_a_named_number_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"delete_all_index": 1.0039}) == []


def test_a_missing_key_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, _MISSING) == []


def test_an_empty_name_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"  ": 1.0})
    assert "says nothing" in finding


def test_a_padded_name_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {" delete_all_index": 1.0039})
    assert "whitespace to trim" in finding


def test_a_trailing_space_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"delete_all_index ": 1.0039})) == 1


def test_a_wrapping_name_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"delete_all_index\nsecond line": 1.0039})
    assert "second line" in finding


def test_a_string_value_is_read(tmp_path: Path) -> None:
    assert one(tmp_path, {"logits_to_token_share_b8": "0.56%"}) == []


def test_an_empty_string_value_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"probe_finalize": ""}) == []


def test_a_structured_value_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"what": "structure", "value": {"nested": 1}}) == []


def test_a_list_shaped_measurements_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, ["delete_all_index 1.0039"]) == []


def test_a_string_shaped_measurements_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, "delete_all_index 1.0039") == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "001746" / "lane_p5.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
    assert _measurement_names_say_what_was_measured_unbound(tmp_path) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _measurement_names_say_what_was_measured_unbound(root) == []
