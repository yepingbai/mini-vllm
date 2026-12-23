"""Tests for the arm that a closed-door row's citations resolve in the archive.

``docs/CLOSED_DOORS.md`` vetoes routes; each numbered row names the artifact that
shut it.  The arm under test resolves those names the way the page's own legend
reads them.
"""

import importlib.util
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py"
ARM = "_closed_door_evidence_resolves_as_its_legend_reads_unbound"

LEGEND = "`115006` 指 `benchmarks/results/gates/115006/no_gate.json`，其余 `NNNNNN` 指 `benchmarks/ledger/NNNNNN.json`。\n"


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state_closed_doors", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def arm(root) -> list[str]:
    return getattr(_module(), ARM)(Path(root))


def _page(root, *rows, legend=LEGEND):
    path = Path(root) / "docs" / "CLOSED_DOORS.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    header = "| # | 门 | 实测 | ceiling | 证据 |\n| --- | --- | --- | --- | --- |\n"
    body = "".join("| %s | d%s | m | c | %s |\n" % (index, index, evidence) for index, evidence in rows)
    path.write_text("# t\n\n" + legend + "\n" + header + body, encoding="utf-8")
    return path


def _ledger(root, ident):
    path = Path(root) / "benchmarks" / "ledger" / (ident + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}", encoding="utf-8")
    return path


def _gate(root, ident):
    path = Path(root) / "benchmarks" / "results" / "gates" / ident
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_an_archive_with_no_page_is_left_alone(tmp_path):
    assert arm(tmp_path) == []


def test_a_resolving_ledger_citation_is_not_reported(tmp_path):
    _ledger(tmp_path, "123456")
    _page(tmp_path, (1, "`123456.json`"))
    assert arm(tmp_path) == []


def test_a_bare_id_reads_as_a_ledger_row(tmp_path):
    _ledger(tmp_path, "123456")
    _page(tmp_path, (1, "`123456` 实测"))
    assert arm(tmp_path) == []


def test_a_missing_ledger_row_is_reported(tmp_path):
    _page(tmp_path, (1, "`123456.json`"))
    findings = arm(tmp_path)
    assert len(findings) == 1
    assert "row 1 cites 123456.json" in findings[0]
    assert "no ledger/123456.json" in findings[0]


def test_a_resolving_gate_citation_is_not_reported(tmp_path):
    _gate(tmp_path, "123456")
    _page(tmp_path, (1, "`gates/123456`"))
    assert arm(tmp_path) == []


def test_a_missing_gate_run_is_reported(tmp_path):
    _page(tmp_path, (1, "`gates/123456`"))
    findings = arm(tmp_path)
    assert len(findings) == 1
    assert "that gate run is not in the archive" in findings[0]


def test_the_legend_override_is_read_as_the_legend_files_it(tmp_path):
    _gate(tmp_path, "115006")
    (Path(tmp_path) / "benchmarks" / "results" / "gates" / "115006" / "no_gate.json").write_text(
        "{}", encoding="utf-8"
    )
    _page(tmp_path, (1, "115006 attention_kv"))
    assert arm(tmp_path) == []


def test_a_legend_run_filed_elsewhere_is_not_reported(tmp_path):
    (Path(tmp_path) / "probe" / "gates").mkdir(parents=True)
    _page(
        tmp_path,
        (1, "`123456`"),
        legend="`123456` 指 `probe/gates/123456/no_gate.json`，其余 `NNNNNN` 指 `benchmarks/ledger/NNNNNN.json`。",
    )
    findings = arm(tmp_path)
    assert len(findings) == 1
    assert "probe/gates/123456/no_gate.json, which is absent" in findings[0]


def test_the_legend_override_wins_over_the_ledger_rule(tmp_path):
    _ledger(tmp_path, "123456")
    _page(
        tmp_path,
        (1, "`123456.json`"),
        legend="`123456` 指 `probe/gates/123456/no_gate.json`，其余 `NNNNNN` 指 `benchmarks/ledger/NNNNNN.json`。",
    )
    assert len(arm(tmp_path)) == 1


def test_a_row_without_a_number_is_not_read(tmp_path):
    _page(tmp_path, ("#", "`999999.json`"), ("1", "`123456.json`"))
    _ledger(tmp_path, "123456")
    assert arm(tmp_path) == []


def test_a_row_without_backticks_is_not_read(tmp_path):
    _ledger(tmp_path, "123456")
    _page(tmp_path, (1, "115006 attention_kv 无引号"))
    assert arm(tmp_path) == []


def test_the_prose_sections_are_not_read(tmp_path):
    path = _page(tmp_path, (1, "`123456.json`"))
    path.write_text(path.read_text(encoding="utf-8") + "\n正文里提到 `888888.json` 但不在表内。\n", encoding="utf-8")
    _ledger(tmp_path, "123456")
    assert arm(tmp_path) == []


def test_every_row_of_the_table_is_read(tmp_path):
    _page(tmp_path, (1, "`111111`"), (2, "`222222`"), (3, "`333333`"))
    findings = arm(tmp_path)
    assert len(findings) == 3


def test_several_citations_in_one_row_are_each_read(tmp_path):
    _ledger(tmp_path, "111111")
    _page(tmp_path, (1, "`111111`、`222222.json`、`gates/333333`"))
    findings = arm(tmp_path)
    assert len(findings) == 2


def test_a_run_named_inside_a_file_path_still_reads_as_its_ledger_row(tmp_path):
    _gate(tmp_path, "123456")
    (Path(tmp_path) / "benchmarks" / "results" / "gates" / "123456" / "probe.json").write_text("{}", encoding="utf-8")
    _page(tmp_path, (1, "`benchmarks/results/gates/123456/probe.json`"))
    findings = arm(tmp_path)
    assert len(findings) == 1
    assert "no ledger/123456.json" in findings[0]


def test_the_real_page_cites_only_evidence_the_archive_holds():
    root = Path(__file__).resolve().parents[1]
    assert arm(root) == []


def test_the_arm_is_wired_into_the_problem_list():
    source = (Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py").read_text(
        encoding="utf-8"
    )
    assert (
        "bad_closed_door_evidence = _closed_door_evidence_resolves_as_its_legend_reads_unbound(root)"
        in source
    )
    assert "a closed-door row cites evidence the archive does not hold: " in source
