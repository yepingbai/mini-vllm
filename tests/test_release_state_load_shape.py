"""``check_release_state.load`` must normalise shape, not just syntax.

``load()`` is the single reader every input of the release verifier goes
through, and every caller immediately calls ``.get()`` on the result.  A file
can be perfectly valid JSON and still be the wrong shape -- ``[]``, ``[1]``,
``"x"``, ``3``, ``null``, ``true`` -- which is exactly the corruption
``ledger_integrity`` refuses as a list-shaped row.

Returning such a document verbatim made the first ``.get()`` raise
``AttributeError`` inside ``main()``, so ``check_release_state`` -- the go/no-go
signal before a push -- exited 1 having printed zero bytes of its documented
JSON report.  A bad shape must be a reported problem, not a lost verdict.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "check_release_state.py"

sys.path.insert(0, str(ROOT))

from scripts.check_release_state import load  # noqa: E402

NON_OBJECTS = ("[]", "[1]", '"x"', "3", "null", "true", "[]\n")


def _report(root: Path) -> tuple[int, dict]:
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root)],
        capture_output=True, text=True,
    )
    return proc.returncode, proc


def test_load_normalises_a_non_object_document() -> None:
    """Every valid-JSON non-object must read as 'unusable', like a parse error."""
    for payload in NON_OBJECTS:
        assert load(payload) == {}, f"load({payload!r}) must be {{}}, got {load(payload)!r}"


def test_load_keeps_a_real_object() -> None:
    """Positive control: the normalisation must not swallow a mapping."""
    assert load('{"run_id": "x", "gates": {"G1_tests": true}}') == {
        "run_id": "x", "gates": {"G1_tests": True},
    }


def _bare_root(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    (root / "benchmarks" / "results" / "versions").mkdir(parents=True)
    (root / "benchmarks" / "results" / "dashboard").mkdir(parents=True)
    return root


def _assert_reported(proc: subprocess.CompletedProcess) -> None:
    assert proc.returncode == 1, "a corrupt input must still be a non-zero verdict"
    assert proc.stdout.strip(), (
        "check_release_state printed no report at all -- the caller gets a crash "
        f"instead of a verdict; stderr was:\n{proc.stderr}"
    )
    report = json.loads(proc.stdout)
    assert report["ok"] is False
    assert report["problems"], "a corrupt input must name itself in problems"
    assert "Traceback" not in proc.stderr


def test_a_non_utf8_document_is_unusable_not_a_traceback(tmp_path: Path) -> None:
    """Undecodable bytes are a parse failure, so ``load`` must answer ``{}``.

    ``read_text()`` with no encoding raised ``UnicodeDecodeError`` straight out
    of the ``except (json.JSONDecodeError, OSError)`` guard: the verifier -- the
    go/no-go signal before a push -- died with a traceback and printed zero
    bytes of its report, for a file it is supposed to *report* on.
    """
    root = _bare_root(tmp_path)
    path = root / "benchmarks" / "ledger" / "999001.json"
    path.write_bytes(b'{"run_id": "999001", "note": "\xff\xfe"}')

    assert load(path) == {}
    _assert_reported(_report(root)[1])


def test_a_list_shaped_ledger_row_is_reported_not_fatal(tmp_path: Path) -> None:
    root = _bare_root(tmp_path)
    (root / "benchmarks" / "ledger" / "999001.json").write_text("[]\n")
    _assert_reported(_report(root)[1])


def test_a_list_shaped_dashboard_is_reported_not_fatal(tmp_path: Path) -> None:
    root = _bare_root(tmp_path)
    (root / "benchmarks" / "ledger" / "999001.json").write_text(json.dumps({"run_id": "999001"}))
    (root / "benchmarks" / "results" / "dashboard" / "dashboard.json").write_text("[]\n")
    _assert_reported(_report(root)[1])


def test_a_list_shaped_bundle_manifest_is_reported_not_fatal(tmp_path: Path) -> None:
    root = _bare_root(tmp_path)
    (root / "benchmarks" / "ledger" / "999001.json").write_text(json.dumps({"run_id": "999001"}))
    bundle = root / "benchmarks" / "results" / "versions" / "v001"
    bundle.mkdir(parents=True)
    (bundle / "manifest.json").write_text("[]\n")
    _assert_reported(_report(root)[1])
