"""A118: the commands and file paths README publishes must still resolve."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

README = """```bash
python benchmarks/bench_cpu.py --reps 1 --fresh
python -m mini_vllm.server.cli --port 8000
```

| 文件 | 说明 |
| --- | --- |
| `benchmarks/bench_cpu.py` | harness |
| `mini_vllm/server/cli.py` | cli |
"""

BENCH = """parser.add_argument("--reps", type=int, default=2)
parser.add_argument("--fresh", action="store_true")
"""

CLI = """parser.add_argument("--port", type=int, default=8000)
"""


def _repo(tmp_path, readme=None, bench=None, cli=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "mini_vllm" / "server").mkdir(parents=True)
    (repo / "README.md").write_text(readme if readme is not None else README, encoding="utf-8")
    if bench is not False:
        (repo / "benchmarks" / "bench_cpu.py").write_text(
            bench if bench is not None else BENCH, encoding="utf-8")
    if cli is not False:
        (repo / "mini_vllm" / "server" / "cli.py").write_text(
            cli if cli is not None else CLI, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_readme_references(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_readme_whose_references_resolve_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [7, 7, 0]


def test_a_script_that_left_the_tree_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, bench=False))
    assert len(rep) == 2
    assert "no such file is in the tree" in rep[0]["msg"]
    assert counts == [5, 3, 2]


def test_an_undefined_flag_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, readme=README.replace("--fresh", "--frozen")))
    assert len(rep) == 1
    assert "--frozen" in rep[0]["msg"]
    assert counts == [7, 6, 1]


def test_a_module_entry_point_is_resolved(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts[0] == 7


def test_a_missing_module_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cli=False))
    assert len(rep) == 2
    assert "mini_vllm/server/cli.py" in rep[0]["msg"]
    assert counts == [6, 4, 2]


def test_a_table_path_that_left_the_tree_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, readme=README.replace(
        "| `mini_vllm/server/cli.py` | cli |", "| `mini_vllm/server/gone.py` | cli |")))
    assert len(rep) == 1
    assert "file table" in rep[0]["msg"]
    assert counts == [7, 6, 1]


def test_a_script_without_options_makes_no_flag_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, bench="print('hi')\n"))
    assert rep == []
    assert counts == [5, 5, 0]


def test_a_tree_without_a_readme_makes_no_claim(tmp_path):
    repo = _repo(tmp_path)
    (repo / "README.md").unlink()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
