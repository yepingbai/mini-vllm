"""A88: the published report must be what its own writer renders."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

STUB = '''from pathlib import Path


def load_summary(path):
    if not path.exists():
        return []
    return [{"x": 1}]


def load_hw(path):
    return {"bw": 1.0} if path.exists() else {}


def load_env(path):
    return {}


def load_raw_dir(path):
    return []


def render_report(rows, **kw):
    return "\\n".join(["line1", "hw=" + ("yes" if kw.get("hw") else "no")])
'''

BROKEN = '''def load_summary(path):
    raise ValueError("boom")
'''


def _repo(tmp_path, report="line1\nhw=yes\n", stub=STUB, csv=True, hw=True,
          write_report=True):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    res = repo / "benchmarks" / "results"
    res.mkdir(parents=True, exist_ok=True)
    (res / "raw").mkdir(exist_ok=True)
    if stub is not None:
        (repo / "benchmarks" / "make_report.py").write_text(stub, encoding="utf-8")
    if csv:
        (res / "summary.csv").write_text("scenario,tier\nS1,core\n", encoding="utf-8")
    if hw:
        (res / "hw.json").write_text(json.dumps({"bw": 1.0}), encoding="utf-8")
    (res / "env.json").write_text("{}", encoding="utf-8")
    if write_report:
        (res / "RESULTS.md").write_text(report, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_results_report(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_report_the_writer_reproduces_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [2, 2, 0]


def test_a_hand_edited_line_is_flagged(tmp_path):
    rep, _ = _scan(_repo(tmp_path, report="line1\nhw=no\n"))
    assert len(rep) == 1
    assert rep[0]["check"] == "A88-results-report-drift"
    assert rep[0]["line"] == ":2"
    assert "line1" in rep[0]["msg"] or "hw=" in rep[0]["msg"]


def test_a_report_of_a_different_length_is_flagged(tmp_path):
    rep, _ = _scan(_repo(tmp_path, report="line1\nhw=yes\nextra\n"))
    assert rep
    assert any("line(s)" in f["msg"] for f in rep)
    assert all(f["check"] == "A88-results-report-drift" for f in rep)


def test_at_most_eight_divergent_lines_are_named(tmp_path):
    stub = STUB.replace('return "\\n".join(["line1", "hw=" + ("yes" if kw.get("hw") else "no")])',
                        'return "\\n".join("r%d" % n for n in range(12))')
    report = "\n".join("s%d" % n for n in range(10))
    rep, counts = _scan(_repo(tmp_path, report=report, stub=stub))
    # 10 divergent lines plus the length drift, but only 8 line findings named
    assert counts[2] == 11
    assert len(rep) == 9


def test_a_writer_that_cannot_render_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, stub=BROKEN))
    assert [f["check"] for f in rep] == ["A88-results-report-unreadable"]
    assert counts[2] == 1


def test_a_missing_writer_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, stub=None))
    assert [f["check"] for f in rep] == ["A88-results-report-unreadable"]


def test_a_missing_summary_is_skipped_not_passed(tmp_path):
    rep, counts = _scan(_repo(tmp_path, csv=False))
    assert [f["check"] for f in rep] == ["A88-results-report-unreadable"]
    assert counts[2] == 1


def test_a_missing_report_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, write_report=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_the_arm_forwards_the_probe_files(tmp_path):
    # the stub prints hw=yes only when hw.json was found and passed through
    rep, _ = _scan(_repo(tmp_path / "a", report="line1\nhw=no\n", hw=False))
    assert rep == []
    rep, _ = _scan(_repo(tmp_path / "b", report="line1\nhw=no\n", hw=True))
    assert len(rep) == 1


def test_the_real_archive_passes(tmp_path):
    root = Path(__file__).resolve().parents[1]
    rep, counts = [], []
    ce.check_results_report(rep, [str(root / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [168, 168, 0]
