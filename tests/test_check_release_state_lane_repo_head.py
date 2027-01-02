"""A lane that pins its reading to a commit names a commit this clone holds."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from scripts.check_release_state import _a_lane_names_a_repo_head_the_clone_holds_unbound as arm


def archive(tmp_path: Path) -> Path:
    """A throwaway git repository with one commit, so shas can really resolve."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t",
         "commit", "-q", "--allow-empty", "-m", "read"],
        check=True,
    )
    return tmp_path


def head(root: Path) -> str:
    return subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()


def lane(root: Path, name: str, doc, run_id: str = "215206") -> None:
    folder = root / "benchmarks" / "results" / "gates" / run_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(
        doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8"
    )


def test_a_full_sha_that_opens_is_clean(tmp_path: Path) -> None:
    root = archive(tmp_path)
    lane(root, "lane_c1.json", {"repo_head": head(root)})
    assert arm(root) == []


def test_an_abbreviated_sha_that_opens_is_clean(tmp_path: Path) -> None:
    root = archive(tmp_path)
    lane(root, "lane_c1.json", {"repo_head": head(root)[:8]})
    assert arm(root) == []


def test_a_sha_this_clone_does_not_hold_is_flagged(tmp_path: Path) -> None:
    root = archive(tmp_path)
    lane(root, "lane_c1.json", {"repo_head": "0" * 40})
    report = arm(root)
    assert len(report) == 1
    assert "lane_c1.json" in report[0]
    assert "cannot open" in report[0]


def test_a_truncated_abbreviation_is_flagged(tmp_path: Path) -> None:
    root = archive(tmp_path)
    lane(root, "lane_c1.json", {"repo_head": "abcdef12"})
    assert len(arm(root)) == 1


def test_a_missing_field_is_not_judged(tmp_path: Path) -> None:
    root = archive(tmp_path)
    lane(root, "lane_c1.json", {"lane": "L1"})
    assert arm(root) == []


def test_a_blank_value_is_not_judged(tmp_path: Path) -> None:
    root = archive(tmp_path)
    lane(root, "lane_c1.json", {"repo_head": "   "})
    assert arm(root) == []


def test_a_word_marker_is_not_judged(tmp_path: Path) -> None:
    root = archive(tmp_path)
    lane(root, "lane_c1.json", {"repo_head": "PENDING"})
    assert arm(root) == []


def test_a_non_text_value_is_not_judged(tmp_path: Path) -> None:
    root = archive(tmp_path)
    lane(root, "lane_c1.json", {"repo_head": 22})
    assert arm(root) == []


def test_an_uppercase_sha_is_not_judged(tmp_path: Path) -> None:
    root = archive(tmp_path)
    lane(root, "lane_c1.json", {"repo_head": head(root).upper()})
    assert arm(root) == []


def test_a_padded_sha_is_read_trimmed(tmp_path: Path) -> None:
    root = archive(tmp_path)
    lane(root, "lane_c1.json", {"repo_head": f"  {head(root)}  "})
    assert arm(root) == []


def test_each_lane_file_is_read(tmp_path: Path) -> None:
    root = archive(tmp_path)
    good = head(root)
    lane(root, "lane_c1.json", {"repo_head": good})
    lane(root, "lane_c2.json", {"repo_head": "0" * 40})
    lane(root, "lane_c3.json", {"repo_head": good[:8]})
    lane(root, "lane_c4.json", {"repo_head": "1" * 40})
    report = arm(root)
    assert len(report) == 2
    assert any("lane_c2.json" in item for item in report)
    assert any("lane_c4.json" in item for item in report)


def test_the_report_carries_the_run_dir(tmp_path: Path) -> None:
    root = archive(tmp_path)
    lane(root, "lane_c1.json", {"repo_head": "0" * 40}, run_id="900123")
    assert "gates/900123/lane_c1.json" in arm(root)[0]


def test_an_unreadable_filing_is_skipped(tmp_path: Path) -> None:
    root = archive(tmp_path)
    lane(root, "lane_c1.json", "{not json")
    assert arm(root) == []


def test_a_root_outside_a_repository_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    lane(tmp_path, "lane_c1.json", {"repo_head": "0" * 40})
    assert arm(tmp_path) == []


def test_no_gates_dir_is_clean(tmp_path: Path) -> None:
    root = archive(tmp_path)
    assert arm(root) == []
