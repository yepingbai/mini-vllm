"""A90: the benchmark protocol page must describe the harness that exists."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

FLAGS = '''
import argparse
parser = argparse.ArgumentParser()
parser.add_argument("--reps", type=int, default=%(reps)s)
parser.add_argument("--threads", type=int, default=%(threads)s, help="0 = default")
parser.add_argument("--kvcache-block-size", type=int, default=%(bs)s)
parser.add_argument("--num-kvcache-blocks", type=int, default=%(nb)s)
'''

REPORT = '''
def render_report(
    rows,
    *,
    itl_slo_ms: float = %(slo)s,
):
    return []
'''


def _doc(reps=2, blocks=128, bsize=32, slo=50, drop=None, figs=True):
    lines = [
        "# benchmarks / BENCHMARK",
        "",
        "`--reps N` 控制重复次数（默认 %d），`--threads N` 控制 torch intra-op 线程数" % reps,
        "（默认跟随 torch，本机 16）。",
        "",
        "| **KV 预算固定值** | 定为 `num_kvcache_blocks = %d`、`block_size = %d`。" % (blocks, bsize),
        "| **SLO 门槛** | 用 `ITL p99 ≤ %d ms`。" % slo,
        "",
        "图固定三张（`figs/*.svg`，无 matplotlib）：`s1_threads`、`s2_batch`、`s3_prompt`。",
        "",
    ]
    if drop:
        lines = [l for l in lines if drop not in l]
    return "\n".join(lines)


def _repo(tmp_path, doc=None, flags=None, figs=True, svg_extra=""):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    (repo / "benchmarks" / "results" / "figs").mkdir(parents=True, exist_ok=True)
    (repo / ce.A90_DOC).write_text(_doc() if doc is None else doc, encoding="utf-8")
    (repo / ce.A90_BENCH).write_text(FLAGS % (flags or FLAG_OK), encoding="utf-8")
    (repo / ce.A90_REPORT).write_text(REPORT % {"slo": 50.0}, encoding="utf-8")
    if figs:
        for name in ce.A90_FIGURES:
            body = '<svg xmlns="http://www.w3.org/2000/svg">%s</svg>' % svg_extra
            (repo / "benchmarks" / "results" / "figs" / (name + ".svg")).write_text(
                body, encoding="utf-8")
    return repo


FLAG_OK = {"reps": 2, "threads": 0, "bs": 32, "nb": 128}
REPORT_OK = {"slo": 50.0}


def _write(repo, name, text):
    (repo / name).write_text(text, encoding="utf-8")


def _scan(repo):
    rep, counts = [], []
    ce.check_benchmark_doc(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_page_that_matches_the_code_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts[1] == 6 and counts[2] == 0


def test_a_stale_repetition_count_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=_doc(reps=3)))
    assert len(rep) == 1
    assert rep[0]["check"] == "A90-benchmark-doc-drift"
    assert "repetition" in rep[0]["msg"] and counts[2] == 1


def test_a_stale_kv_pool_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=_doc(blocks=256, bsize=16)))
    assert len(rep) == 2
    assert counts[2] == 2


def test_a_stale_itl_budget_is_flagged(tmp_path):
    repo = _repo(tmp_path, doc=_doc(slo=60))
    _write(repo, ce.A90_REPORT, REPORT % {"slo": 50.0})
    rep, counts = _scan(repo)
    assert len(rep) == 1 and counts[2] == 1


def test_a_pinned_thread_count_is_flagged(tmp_path):
    repo = _repo(tmp_path)
    _write(repo, ce.A90_BENCH, FLAGS % {"reps": 2, "threads": 8, "bs": 32, "nb": 128})
    rep, counts = _scan(repo)
    assert len(rep) == 1 and "follows torch" in rep[0]["msg"]


def test_a_missing_figure_is_flagged(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "figs" / "s2_batch.svg").unlink()
    rep, counts = _scan(repo)
    assert len(rep) == 1 and "s2_batch" in rep[0]["msg"]


def test_a_matplotlib_figure_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, svg_extra="<!-- matplotlib -->"))
    assert len(rep) == 3 and counts[2] == 3


def test_a_deleted_sentence_is_skipped_not_passed(tmp_path):
    rep, counts = _scan(_repo(tmp_path, doc=_doc(drop="SLO 门槛")))
    assert rep == []
    assert counts[1] == 5


def test_a_missing_page_is_unreadable_not_clean(tmp_path):
    repo = _repo(tmp_path)
    (repo / ce.A90_DOC).unlink()
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert rep[0]["check"] == "A90-benchmark-doc-unreadable"
    assert counts[:2] == [0, 0]
