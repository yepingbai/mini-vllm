"""A102: every remaining docs/*.md command must still be runnable."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, docs=None, scripts=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "docs").mkdir()
    for name, body in (docs or {}).items():
        (repo / "docs" / name).write_text(body, encoding="utf-8")
    for name, body in (scripts or {}).items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_docs_commands(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


CPU = '"""bench."""\nimport argparse\np = argparse.ArgumentParser()\np.add_argument("--threads", type=int)\np.add_argument("--reps", type=int)\n'


def test_a_documented_command_that_exists_is_clean(tmp_path):
    repo = _repo(tmp_path, {"RELEASE_STANDARD.md": "```bash\npython benchmarks/bench_cpu.py --threads 8\n```\n"},
                 {"benchmarks/bench_cpu.py": CPU})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_flag_the_script_rejects_is_flagged(tmp_path):
    repo = _repo(tmp_path, {"RELEASE_STANDARD.md": "run `python benchmarks/bench_cpu.py --gpu`\n"},
                 {"benchmarks/bench_cpu.py": CPU})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "--gpu" in rep[0]["msg"]
    assert "no such argument" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_documented_script_that_is_gone_is_flagged(tmp_path):
    repo = _repo(tmp_path, {"NOTES.md": "```bash\npython benchmarks/gone.py --x\n```\n"})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "no such script" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_the_documents_other_arms_read_are_left_alone(tmp_path):
    repo = _repo(tmp_path, {
        "CYCLE_RUNBOOK.md": "```bash\npython benchmarks/gone.py --x\n```\n",
        "SCHEDULED_CYCLE_PROMPT.md": "`python benchmarks/gone.py --x`\n",
        "TEAM_PROTOCOL.md": "`python benchmarks/gone.py --x`\n",
    })
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_both_fences_and_inline_spans_are_read(tmp_path):
    repo = _repo(tmp_path, {"A.md": "`python benchmarks/bench_cpu.py --threads 8`\n",
                            "B.md": "```bash\npython benchmarks/bench_cpu.py --reps 1 \\\n  --threads 8\n```\n"},
                 {"benchmarks/bench_cpu.py": CPU})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [2, 3, 0]


def test_every_document_is_read_even_when_the_first_is_broken(tmp_path):
    repo = _repo(tmp_path, {"A.md": "`python benchmarks/gone.py --x`\n",
                            "B.md": "`python benchmarks/bench_cpu.py --threads 8`\n"},
                 {"benchmarks/bench_cpu.py": CPU})
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "gone.py" in rep[0]["msg"]
    assert counts == [2, 1, 1]


def test_a_docs_tree_with_no_documents_is_not_an_error(tmp_path):
    repo = _repo(tmp_path, {})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_non_markdown_file_is_not_read(tmp_path):
    repo = _repo(tmp_path, {"runbook.txt": "`python benchmarks/gone.py --x`\n"})
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
