"""A gate's stamped script digest is the script its own commit holds."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from scripts.check_release_state import (
    _the_gate_script_digest_is_the_script_its_tree_holds_unbound as arm,
)


_MISSING: object = object()


def git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return out.stdout.strip()


def repo_with(tmp_path: Path, bodies: list[str]) -> tuple[Path, list[str]]:
    """Build a small repo whose run_gate.py walks through ``bodies``."""
    if not (tmp_path / ".git").exists():
        git(tmp_path, "init", "-q")
        git(tmp_path, "config", "user.email", "t@example.com")
        git(tmp_path, "config", "user.name", "t")
    script = tmp_path / "scripts" / "run_gate.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    shas: list[str] = []
    for body in bodies:
        script.write_text(body, encoding="utf-8")
        git(tmp_path, "add", "-A")
        git(tmp_path, "commit", "-q", "-m", body)
        shas.append(git(tmp_path, "rev-parse", "HEAD"))
    return tmp_path, shas


def record(
    tmp_path: Path,
    commit: object,
    digest: object,
    name: str = "175600",
    provenance: object = _MISSING,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {"run_id": name, "candidate": {"sha": commit} if commit is not _MISSING else {}}
    if provenance is not _MISSING:
        payload["provenance"] = provenance
    elif digest is not _MISSING:
        payload["provenance"] = {"gate_script_sha256": digest}
    (base / "comparison.json").write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def sha(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def test_a_digest_matching_its_commit_is_clean(tmp_path: Path) -> None:
    root, shas = repo_with(tmp_path, ["print('one')\n"])
    assert arm(record(root, shas[0], sha("print('one')\n"))) == []


def test_a_digest_of_an_older_script_is_flagged(tmp_path: Path) -> None:
    root, shas = repo_with(tmp_path, ["print('one')\n", "print('two')\n"])
    report = arm(record(root, shas[1], sha("print('one')\n")))
    assert len(report) == 1
    assert "175600" in report[0]
    assert shas[1][:12] in report[0]


def test_a_digest_of_a_newer_script_is_flagged(tmp_path: Path) -> None:
    root, shas = repo_with(tmp_path, ["print('one')\n", "print('two')\n"])
    report = arm(record(root, shas[0], sha("print('two')\n")))
    assert len(report) == 1


def test_two_records_against_one_commit_both_report(tmp_path: Path) -> None:
    root, shas = repo_with(tmp_path, ["print('one')\n"])
    record(root, shas[0], "0" * 64, name="175601")
    record(root, shas[0], "1" * 64, name="175602")
    assert len(arm(root)) == 2


def test_a_correct_record_beside_a_wrong_one_is_not_flagged(tmp_path: Path) -> None:
    root, shas = repo_with(tmp_path, ["print('one')\n"])
    record(root, shas[0], sha("print('one')\n"), name="175603")
    record(root, shas[0], "0" * 64, name="175604")
    report = arm(root)
    assert len(report) == 1 and "175604" in report[0]


def test_a_commit_the_clone_lacks_is_not_judged(tmp_path: Path) -> None:
    root, _ = repo_with(tmp_path, ["print('one')\n"])
    assert arm(record(root, "9" * 40, sha("print('one')\n"))) == []


def test_a_repo_without_git_is_not_judged(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "175600"
    base.mkdir(parents=True)
    (base / "comparison.json").write_text(
        json.dumps({"candidate": {"sha": "a" * 40}, "provenance": {"gate_script_sha256": "b" * 64}}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_missing_digest_is_not_a_claim(tmp_path: Path) -> None:
    root, shas = repo_with(tmp_path, ["print('one')\n"])
    assert arm(record(root, shas[0], _MISSING)) == []


def test_a_missing_commit_is_not_judged(tmp_path: Path) -> None:
    root, _ = repo_with(tmp_path, ["print('one')\n"])
    assert arm(record(root, _MISSING, sha("print('one')\n"))) == []


def test_a_digest_that_is_not_a_string_is_not_judged(tmp_path: Path) -> None:
    root, shas = repo_with(tmp_path, ["print('one')\n"])
    assert arm(record(root, shas[0], 7)) == []


def test_a_commit_that_is_not_a_string_is_not_judged(tmp_path: Path) -> None:
    root, _ = repo_with(tmp_path, ["print('one')\n"])
    assert arm(record(root, 7, sha("print('one')\n"))) == []


def test_a_provenance_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    root, shas = repo_with(tmp_path, ["print('one')\n"])
    assert arm(record(root, shas[0], _MISSING, provenance=[1])) == []


def test_a_candidate_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    root, _ = repo_with(tmp_path, ["print('one')\n"])
    base = root / "benchmarks" / "results" / "gates" / "175600"
    base.mkdir(parents=True, exist_ok=True)
    (base / "comparison.json").write_text(
        json.dumps({"candidate": "abc", "provenance": {"gate_script_sha256": "b" * 64}}),
        encoding="utf-8",
    )
    assert arm(root) == []


def test_a_repo_with_no_gate_archive_reports_nothing(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_empty_commit_is_not_judged(tmp_path: Path) -> None:
    root, _ = repo_with(tmp_path, ["print('one')\n"])
    assert arm(record(root, "", sha("print('one')\n"))) == []
