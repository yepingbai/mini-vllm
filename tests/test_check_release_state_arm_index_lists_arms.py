"""Tests for the arm-index arm: the page lists exactly the arms the checker declares."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = getattr(crs, "_a_arm_index_lists_every_arm" + "_unbound")


def write_script(root: Path, names: list[str]) -> None:
    scripts = root / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    body = "".join(f"def {name}(root):\n    return []\n\n" for name in names)
    (scripts / "check_release_state.py").write_text(body, encoding="utf-8")


def write_page(root: Path, rows: list[str], stated: int | None = None) -> None:
    docs = root / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    lines = ["# Checker arm index", "", "| # | line | arm | what it reads |", "|---:|---:|---|---|"]
    for i, name in enumerate(rows, 1):
        lines.append(f"| {i} | {10 * i} | `{name}` | reads something |")
    lines.append("")
    text = "\n".join(lines)
    if stated is not None:
        text = text.replace("# Checker arm index", f"# Checker arm index\n\nArms indexed: {stated}.")
    (docs / "CHECKER_ARM_INDEX.md").write_text(text, encoding="utf-8")


def test_a_page_that_lists_every_arm_is_silent(tmp_path: Path) -> None:
    write_script(tmp_path, ["_a_one_unbound", "_a_two_unbound"])
    write_page(tmp_path, ["_a_one_unbound", "_a_two_unbound"], stated=2)
    assert arm(tmp_path) == []


def test_an_arm_with_no_row_is_reported(tmp_path: Path) -> None:
    write_script(tmp_path, ["_a_one_unbound", "_a_two_unbound"])
    write_page(tmp_path, ["_a_one_unbound"], stated=1)
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "_a_two_unbound" in bad[0]


def test_a_row_for_an_arm_that_is_gone_is_reported(tmp_path: Path) -> None:
    write_script(tmp_path, ["_a_one_unbound"])
    write_page(tmp_path, ["_a_one_unbound", "_a_gone_unbound"], stated=2)
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "_a_gone_unbound" in bad[0]


def test_a_count_that_disagrees_with_the_rows_is_reported(tmp_path: Path) -> None:
    write_script(tmp_path, ["_a_one_unbound"])
    write_page(tmp_path, ["_a_one_unbound"], stated=7)
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "7" in bad[0]


def test_a_page_without_a_count_is_reported(tmp_path: Path) -> None:
    write_script(tmp_path, ["_a_one_unbound"])
    write_page(tmp_path, ["_a_one_unbound"])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "states no arm count" in bad[0]


def test_the_missing_row_message_names_the_arm(tmp_path: Path) -> None:
    write_script(tmp_path, ["_a_two_unbound"])
    write_page(tmp_path, [], stated=0)
    assert "_a_two_unbound" in arm(tmp_path)[0]


def test_the_missing_row_message_names_the_page(tmp_path: Path) -> None:
    write_script(tmp_path, ["_a_two_unbound"])
    write_page(tmp_path, [], stated=0)
    assert "docs/CHECKER_ARM_INDEX.md" in arm(tmp_path)[0]


def test_the_missing_row_message_says_the_page_undercounts(tmp_path: Path) -> None:
    write_script(tmp_path, ["_a_two_unbound"])
    write_page(tmp_path, [], stated=0)
    assert "undercounts" in arm(tmp_path)[0]


def test_two_missing_rows_are_two_findings(tmp_path: Path) -> None:
    write_script(tmp_path, ["_a_one_unbound", "_a_two_unbound"])
    write_page(tmp_path, [], stated=0)
    assert len(arm(tmp_path)) == 2


def test_row_order_does_not_matter(tmp_path: Path) -> None:
    write_script(tmp_path, ["_a_one_unbound", "_a_two_unbound"])
    write_page(tmp_path, ["_a_two_unbound", "_a_one_unbound"], stated=2)
    assert arm(tmp_path) == []


def test_a_prose_mention_is_not_a_row(tmp_path: Path) -> None:
    write_script(tmp_path, ["_a_two_unbound"])
    docs = tmp_path / "docs"
    docs.mkdir(parents=True)
    (docs / "CHECKER_ARM_INDEX.md").write_text(
        "# Checker arm index\n\nArms indexed: 0.\n\nSee `_a_two_unbound` for details.\n", encoding="utf-8"
    )
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "_a_two_unbound" in bad[0]


def test_a_missing_page_is_silent(tmp_path: Path) -> None:
    write_script(tmp_path, ["_a_one_unbound"])
    assert arm(tmp_path) == []


def test_a_missing_script_is_silent(tmp_path: Path) -> None:
    write_page(tmp_path, ["_a_one_unbound"], stated=1)
    assert arm(tmp_path) == []


def test_a_script_with_no_arms_is_silent(tmp_path: Path) -> None:
    write_script(tmp_path, [])
    write_page(tmp_path, [], stated=0)
    assert arm(tmp_path) == []


def test_a_page_that_is_not_text_is_silent(tmp_path: Path) -> None:
    write_script(tmp_path, ["_a_one_unbound"])
    docs = tmp_path / "docs"
    docs.mkdir(parents=True)
    (docs / "CHECKER_ARM_INDEX.md").write_bytes(b"\xff\xfe\x00")
    assert arm(tmp_path) == []


def test_a_non_unbound_helper_is_not_an_arm(tmp_path: Path) -> None:
    scripts = tmp_path / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "check_release_state.py").write_text(
        "def _a_one_unbound(root):\n    return []\n\ndef helper(root):\n    return []\n", encoding="utf-8"
    )
    write_page(tmp_path, ["_a_one_unbound"], stated=1)
    assert arm(tmp_path) == []


def test_the_row_needs_its_backticks_to_count(tmp_path: Path) -> None:
    write_script(tmp_path, ["_a_one_unbound"])
    docs = tmp_path / "docs"
    docs.mkdir(parents=True)
    (docs / "CHECKER_ARM_INDEX.md").write_text(
        "# Checker arm index\n\nArms indexed: 0.\n\n| 1 | 10 | _a_one_unbound | reads |\n", encoding="utf-8"
    )
    assert len(arm(tmp_path)) == 1


def test_the_real_tree_is_silent() -> None:
    assert arm(ROOT) == []
