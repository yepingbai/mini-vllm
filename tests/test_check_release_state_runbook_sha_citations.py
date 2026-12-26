"""A runbook section's cited commit is one this clone can open."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_runbook_sha_citations_name_objects_the_clone_holds_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git(root: Path, *args: str, stdin: str | None = None) -> str:
    done = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.email=cycle@example.invalid",
            "-c",
            "user.name=cycle",
            *args,
        ],
        input=stdin,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


@pytest.fixture()
def repo(tmp_path: Path):
    root = tmp_path
    (root / "docs").mkdir()
    _git(root, "init", "-q")
    _git(root, "commit", "-q", "--allow-empty", "-m", "one")
    commit = _git(root, "rev-parse", "HEAD")[:8]
    blob = _git(root, "hash-object", "-w", "--stdin", stdin="hello\n")[:8]
    return root, commit, blob


def _runbook(root: Path, text: str) -> None:
    (root / "docs" / "CYCLE_RUNBOOK.md").write_text(text, encoding="utf-8")


def test_a_cited_commit_the_clone_holds_is_not_reported(checked, repo):
    root, commit, _ = repo
    _runbook(root, f"## 8.001 第 000001 轮：施工\n\n- 施工提交 `{commit}`\n")
    assert checked._runbook_sha_citations_name_objects_the_clone_holds_unbound(root) == []


def test_a_cited_id_the_clone_lacks_is_reported(checked, repo):
    root, _, _ = repo
    _runbook(root, "## 8.001 第 000001 轮：施工\n\n- 施工提交 `deadbeef`\n")
    findings = checked._runbook_sha_citations_name_objects_the_clone_holds_unbound(root)
    assert len(findings) == 1
    assert "deadbeef" in findings[0] and "8.001" in findings[0]


def test_the_grandfathered_id_is_not_reported(checked, repo):
    root, _, _ = repo
    _runbook(root, "## 8.061 第 085243 轮：施工\n\n- 产物提交 `d0d9f4ff`\n")
    assert checked._runbook_sha_citations_name_objects_the_clone_holds_unbound(root) == []


def test_a_cited_blob_is_not_reported(checked, repo):
    root, _, blob = repo
    _runbook(root, f"## 8.001 第 000001 轮：施工\n\n- 记录 `{blob}`\n")
    assert checked._runbook_sha_citations_name_objects_the_clone_holds_unbound(root) == []


def test_only_eight_character_ids_in_backticks_are_judged(checked, repo):
    root, commit, _ = repo
    _runbook(
        root,
        "## 8.001 第 000001 轮：施工\n\n"
        "- 一个全文 id " + commit + "0" + "\n"
        "- 一个不裹反引号的 id deadbeef\n",
    )
    assert checked._runbook_sha_citations_name_objects_the_clone_holds_unbound(root) == []


def test_an_id_outside_a_numbered_section_is_not_judged(checked, repo):
    root, _, _ = repo
    _runbook(root, "写在章节外的 `deadbeef`\n\n## 8.001 第 000001 轮：施工\n\n- 无\n")
    assert checked._runbook_sha_citations_name_objects_the_clone_holds_unbound(root) == []


def test_one_missing_id_cited_twice_is_reported_once(checked, repo):
    root, _, _ = repo
    _runbook(
        root,
        "## 8.001 第 000001 轮：施工\n\n- `deadbeef`\n\n## 8.002 第 000001 轮：收敛\n\n- `deadbeef`\n",
    )
    findings = checked._runbook_sha_citations_name_objects_the_clone_holds_unbound(root)
    assert len(findings) == 1
    assert "8.001" in findings[0]


def test_a_runbook_without_ids_is_not_reported(checked, repo):
    root, _, _ = repo
    _runbook(root, "## 8.001 第 000001 轮：施工\n\n- 没有 id\n")
    assert checked._runbook_sha_citations_name_objects_the_clone_holds_unbound(root) == []


def test_an_empty_runbook_is_not_judged(checked, repo):
    root, _, _ = repo
    _runbook(root, "")
    assert checked._runbook_sha_citations_name_objects_the_clone_holds_unbound(root) == []


def test_a_missing_runbook_is_not_judged(checked, tmp_path):
    assert checked._runbook_sha_citations_name_objects_the_clone_holds_unbound(tmp_path) == []


def test_the_archive_itself_reports_nothing(checked):
    assert checked._runbook_sha_citations_name_objects_the_clone_holds_unbound(ROOT) == []


def test_it_is_wired_into_the_run():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "= " + ARM + "(root)" in source
    assert "a runbook section cites a commit this clone cannot open: " in source


def test_the_docstring_states_what_it_measured():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    start = source.index(f"def {ARM}")
    body = source[start : start + 2400]
    assert "Read one relation per cited id" in body
    assert "Measured: 679 sections cite 887" in body
    assert "Not judged" in body
