"""Tests for the standard's run citations arm.

``_standard_cites_runs_the_archive_files_unbound`` binds every six-digit run id
cited as a whole token in ``docs/RELEASE_STANDARD.md`` to a filed ledger row or a
filed gate bundle.
"""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_standard_cites_runs_the_archive_files_unbound"

PAGE = """# 发布标准

- 门禁：`062415` 的 4 轮中位 perf_index 1.00795，样本 sd `0.017459`，
  总体 sd `0.016332` = 1.63pp。
- 超时：本轮 `004831` 按 timeout 记录。
- 分支戳：`attn-kv-20261130-113000` 是两个 cycle 的目录名，不是 run id。
- 日期戳：`20261130-004831` 也不是一个 run id。
"""


def _module():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _root(tmp_path, page=PAGE, ledger=("062415",), gates=("004831",)):
    (tmp_path / "docs").mkdir()
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    (tmp_path / "benchmarks" / "results" / "gates").mkdir(parents=True)
    (tmp_path / "docs" / "RELEASE_STANDARD.md").write_text(page, encoding="utf-8")
    for run in ledger:
        (tmp_path / "benchmarks" / "ledger" / (run + ".json")).write_text(
            json.dumps({"run_id": run}), encoding="utf-8"
        )
    for run in gates:
        (tmp_path / "benchmarks" / "results" / "gates" / run).mkdir()
    return tmp_path


def test_the_real_page_cites_filed_runs(arm):
    assert arm(ROOT) == []


def test_a_missing_page_is_not_judged(arm, tmp_path):
    assert arm(tmp_path) == []


def test_a_tree_without_either_archive_is_not_judged(arm, tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "RELEASE_STANDARD.md").write_text(PAGE, encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_ledger_row_resolves_a_citation(arm, tmp_path):
    assert arm(_root(tmp_path)) == []


def test_a_gate_bundle_resolves_a_citation_without_a_row(arm, tmp_path):
    assert arm(_root(tmp_path, ledger=("062415",), gates=("004831",))) == []


def test_an_unfiled_run_is_reported(arm, tmp_path):
    root = _root(tmp_path, ledger=(), gates=())
    bad = arm(root)
    assert len(bad) == 2
    assert any("cites run 062415, but neither benchmarks/ledger/062415.json nor "
               "benchmarks/results/gates/062415/ is filed" in one for one in bad)
    assert any("cites run 004831" in one for one in bad)


def test_the_findings_are_sorted_by_run_id(arm, tmp_path):
    root = _root(tmp_path, ledger=(), gates=())
    assert [one.split("cites run ")[1][:6] for one in arm(root)] == ["004831", "062415"]


def test_a_fraction_is_not_a_run_id(arm, tmp_path):
    root = _root(tmp_path, ledger=(), gates=())
    bad = arm(root)
    assert not any("017459" in one or "016332" in one for one in bad)


def test_a_date_stamped_id_is_not_a_run_id(arm, tmp_path):
    root = _root(tmp_path, ledger=(), gates=())
    assert not any("20261130" in one for one in arm(root))


def test_a_branch_stamped_id_is_not_a_run_id(arm, tmp_path):
    page = "# 发布标准\n\n- `attn-kv-20261130-113000` 是目录名。\n"
    assert arm(_root(tmp_path, page=page, ledger=(), gates=())) == []


def test_a_row_named_without_the_json_suffix_does_not_resolve(arm, tmp_path):
    root = _root(tmp_path, ledger=("062415",), gates=())
    (root / "benchmarks" / "ledger" / "004831.txt").write_text("{}", encoding="utf-8")
    bad = arm(root)
    assert len(bad) == 1
    assert "cites run 004831" in bad[0]


def test_a_gate_entry_that_is_a_file_does_not_resolve(arm, tmp_path):
    root = _root(tmp_path, ledger=("062415",), gates=())
    (root / "benchmarks" / "results" / "gates" / "004831").write_text("{}", encoding="utf-8")
    assert any("cites run 004831" in one for one in arm(root))


def test_a_repeated_citation_is_reported_once(arm, tmp_path):
    page = PAGE + "\n- 同一条再次引用 `062415`。\n"
    root = _root(tmp_path, page=page, ledger=(), gates=())
    assert len([one for one in arm(root) if "062415" in one]) == 1


def test_a_page_without_citations_is_not_judged(arm, tmp_path):
    assert arm(_root(tmp_path, page="# 发布标准\n\n没有 run id。\n", ledger=(), gates=())) == []


def test_the_real_page_cites_many_runs(arm):
    import re

    text = (ROOT / "docs" / "RELEASE_STANDARD.md").read_text(encoding="utf-8")
    cited = set(re.findall(r"(?<![\d.\-])(\d{6})(?![\d.\-])", text))
    assert len(cited) >= 40


def test_the_arm_is_wired_into_the_run(arm):
    text = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "bad_standard_runs = %s(root)" % ARM in text
    assert "the standard cites a run the archive never filed: " in text


def test_the_docstring_states_what_it_measured(arm):
    doc = arm.__doc__ or ""
    assert "Measured: the page cites 43 distinct runs" in doc
    assert "Not judged:" in doc
