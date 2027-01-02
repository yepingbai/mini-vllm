"""`load_baseline` was the only unguarded ``json.load`` under ``scripts/``.

An AST pass over the ten ``scripts/*.py`` files finds 285 ``json.load`` calls
and exactly one that is not inside a ``try``: ``check_evidence.py:28776``, the
``load_baseline`` reader.  Everything downstream tolerates a bad baseline, but
the reader itself does not: a truncated file escapes as a ``JSONDecodeError``
traceback with eight ``File`` frames and the baseline's path never appears on
stderr, and a non-object payload survives ``json.load`` and then dies at the
``b.get`` on the next line as ``AttributeError: 'list' object has no attribute
'get'`` -- a message that names the type but not the file a user has to go and
fix.  A directory path leaves ``IsADirectoryError``, which is an ``OSError``
and not a ``ValueError``, so catching only the JSON error would not be enough.

These tests pin the contract a caller needs: every unreadable or non-object
baseline becomes one ``SystemExit`` line that contains the absolute path, and
the accepted shapes keep returning exactly what they returned before.
"""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_evidence.py"
BASELINE = ROOT / "scripts" / "evidence_baseline.json"

spec = importlib.util.spec_from_file_location("check_evidence_baseline_guard", SCRIPT)
ce = importlib.util.module_from_spec(spec)
sys.modules["check_evidence_baseline_guard"] = ce
spec.loader.exec_module(ce)


def _write(tmp_path, payload):
    path = tmp_path / "baseline.json"
    path.write_text(payload, encoding="utf-8")
    return path


def _fails_with_path(tmp_path, path):
    with pytest.raises(SystemExit) as excinfo:
        ce.load_baseline(str(path))
    message = str(excinfo.value)
    assert str(path) in message, message
    assert "\n" not in message.strip(), f"one line, not a traceback: {message!r}"
    return message


def test_truncated_json_names_the_file_instead_of_tracebacking(tmp_path):
    path = _write(tmp_path, '{"frozen_at": "2026-01-01T00:00:00+0800", "known": [')
    message = _fails_with_path(tmp_path, path)
    assert "JSONDecodeError" not in message
    assert "line " in message or "Expecting" in message, message


def test_a_top_level_list_is_rejected_by_type_name(tmp_path):
    path = _write(tmp_path, "[1, 2, 3]")
    message = _fails_with_path(tmp_path, path)
    assert "list" in message, message
    assert "not a JSON object" in message, message


def test_a_top_level_null_is_rejected_by_type_name(tmp_path):
    path = _write(tmp_path, "null")
    message = _fails_with_path(tmp_path, path)
    assert "NoneType" in message, message


def test_a_top_level_string_is_rejected_by_type_name(tmp_path):
    path = _write(tmp_path, '"str"')
    message = _fails_with_path(tmp_path, path)
    assert "str" in message, message


def test_a_directory_path_is_an_os_error_not_a_json_error(tmp_path):
    directory = tmp_path / "baseline-dir"
    directory.mkdir()
    _fails_with_path(tmp_path, directory)


def test_invalid_utf8_is_reported_as_an_unreadable_baseline(tmp_path):
    path = tmp_path / "baseline.json"
    path.write_bytes(b'{"frozen_at": "\xff\xfe"}')
    _fails_with_path(tmp_path, path)


def test_an_absent_path_still_means_an_empty_baseline():
    assert ce.load_baseline("") == (set(), "none")
    assert ce.load_baseline(str(ROOT / "scripts" / "no-such-baseline.json")) == (set(), "none")


def test_the_shipped_baseline_still_loads():
    known, frozen = ce.load_baseline(str(BASELINE))
    payload = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert known == set(payload.get("known") or [])
    # The shipped baseline carries ``"frozen_at": null`` and the reader has
    # always coerced it to the string ``'None'``.  That coercion is pre-existing
    # and deliberately out of scope here: this test pins it so the guard does
    # not quietly change the meaning of an absent freeze date.
    assert frozen == str(payload.get("frozen_at")) == "None"


def test_an_object_baseline_still_returns_its_known_set_and_frozen_at(tmp_path):
    path = _write(tmp_path, json.dumps({"frozen_at": "2099-01-01T00:00:00+0800",
                                        "known": ["990294:A11-index-not-reproduced"]}))
    assert ce.load_baseline(str(path)) == (
        {"990294:A11-index-not-reproduced"}, "2099-01-01T00:00:00+0800")
