"""A120: what the CI harness job asserts must be what the tree emits."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

WF = """name: CI
jobs:
  harness:
    steps:
      - name: Build a tiny checkpoint
        run: python tests/tiny_model.py /tmp/tiny
      - name: CLI smoke
        run: |
          mini-vllm generate \\
            --model /tmp/tiny --max-tokens 8 --temperature 0 | tee /tmp/cli.out
      - uses: actions/upload-artifact@v4
"""

PYPROJECT = """[project]
name = "mini-vllm"

[project.scripts]
mini-vllm = "mini_vllm.server.cli:main"
"""

CLI = '''def main(argv=None):
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd")
    gen = sub.add_parser("generate", help="offline")
    gen.add_argument("--model", required=True)
    gen.add_argument("--max-tokens", type=int, default=128)
    gen.add_argument("--temperature", type=float, default=0.6)
    return 0
'''

REPORT = '''def render():
    section("结论摘要")
    section("硬件探针与 roofline")
    section("瓶颈定位与优化建议")
'''


def _repo(tmp_path, wf=None, pyproject=None, cli=None, report=None,
          tiny=True, report_file=True):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / ".github" / "workflows").mkdir(parents=True)
    (repo / "mini_vllm" / "server").mkdir(parents=True)
    (repo / ".github" / "workflows" / "ci.yml").write_text(
        wf if wf is not None else WF, encoding="utf-8")
    (repo / "pyproject.toml").write_text(
        pyproject if pyproject is not None else PYPROJECT, encoding="utf-8")
    (repo / "mini_vllm" / "server" / "cli.py").write_text(
        cli if cli is not None else CLI, encoding="utf-8")
    if tiny:
        (repo / "tests").mkdir(exist_ok=True)
        (repo / "tests" / "tiny_model.py").write_text("print('ok')\n", encoding="utf-8")
    if report_file:
        (repo / "benchmarks" / "make_report.py").write_text(
            report if report is not None else REPORT, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_ci_harness_claims(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_workflow_the_tree_satisfies_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [9, 9, 0]


def test_a_script_the_workflow_runs_that_left_the_tree_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, tiny=False))
    assert len(rep) == 1
    assert "no such file is in the tree" in rep[0]["msg"]
    assert counts == [9, 8, 1]


def test_a_renamed_cli_flag_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cli=CLI.replace("--max-tokens", "--max-new-tokens")))
    assert len(rep) == 1
    assert "--max-tokens" in rep[0]["msg"]
    assert counts == [9, 8, 1]


def test_a_dropped_subcommand_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cli=CLI.replace('add_parser("generate"', 'add_parser("gen"')))
    assert len(rep) == 1
    assert "defines no such subcommand" in rep[0]["msg"]


def test_a_console_script_that_maps_to_nothing_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, pyproject=PYPROJECT.replace(
        "mini_vllm.server.cli:main", "mini_vllm.server.gone:main")))
    assert len(rep) == 1
    assert "which is not a callable in the tree" in rep[0]["msg"]


def test_a_report_heading_the_renderer_stopped_emitting_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, report=REPORT.replace("瓶颈定位", "瓶颈")))
    assert len(rep) == 1
    assert "never emits that heading" in rep[0]["msg"]
    assert counts == [9, 8, 1]


def test_a_repo_without_the_workflow_makes_no_claim(tmp_path):
    repo = _repo(tmp_path)
    (repo / ".github" / "workflows" / "ci.yml").unlink()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_the_report_is_not_required_when_the_workflow_does_not_assert_it(tmp_path):
    repo = _repo(tmp_path, report_file=False)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [6, 6, 0]
