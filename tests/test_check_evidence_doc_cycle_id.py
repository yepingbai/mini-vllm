"""A310 -- a document that cites a cycle id must cite one the archive holds."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, docs, ids=(), branches=()):
    root = tmp_path / "repo"
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for run in ids:
        (ledger / (run + ".json")).write_text("{}", encoding="utf-8")
    for name, body in docs.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    return str(ledger / "x.json"), list(branches)


def _scan(tmp_path, docs, ids=(), branches=()):
    path, branch_names = _repo(tmp_path, docs, ids, branches)
    real = ce._known_cycle_ids
    ce._known_cycle_ids = lambda repo: (set(ids), list(branch_names))
    try:
        rep = []
        counts = []
        ce.check_doc_cycle_id(rep, [path], counts)
    finally:
        ce._known_cycle_ids = real
    return rep, counts


def test_a_citation_of_a_ledger_row_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/a.md": "the landed run `123456` was fine\n"}, ids=["123456"])
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_citation_nothing_holds_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/a.md": "see `654321` for that\n"}, ids=["123456"])
    assert counts == [1, 1, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A310-doc-cycle-id"
    assert rep[0]["level"] == "WARN"
    assert rep[0]["line"] == ":1"


def test_a_branch_holds_an_id_the_ledger_does_not(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/a.md": "the patch for `195706` no longer applies\n"},
                        ids=[], branches=["bench-dev-improved-195706-agent1"])
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_retry_suffix_is_the_ledger_id(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/a.md": "row `122004-r2` timed out\n"}, ids=["122004-r2"])
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_five_digit_token_is_not_a_cycle_id(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/a.md": "value `12345` and `1234567`\n"}, ids=[])
    assert counts == [1, 0, 0]
    assert rep == []


def test_an_unbackticked_number_is_not_a_citation(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/a.md": "see 654321 for that\n"}, ids=[])
    assert counts == [1, 0, 0]


def test_a_non_markdown_file_is_not_read(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/a.txt": "see `654321`\n"}, ids=[])
    assert counts == [0, 0, 0]


def test_two_citations_on_one_line_are_read_twice(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/a.md": "`123456` and `654321`\n"}, ids=["123456"])
    assert counts == [1, 2, 1]
    assert len(rep) == 1


def test_the_line_number_points_at_the_citation(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/a.md": "one\ntwo\nthree `654321`\n"}, ids=[])
    assert rep[0]["line"] == ":3"


def test_the_message_names_the_cited_id(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/a.md": "`654321`\n"}, ids=[])
    assert "654321" in rep[0]["msg"]


def test_a_document_without_citations_is_still_read(tmp_path):
    rep, counts = _scan(tmp_path, {"docs/a.md": "no ids here\n"}, ids=["123456"])
    assert counts == [1, 0, 0]


def test_the_counts_are_reset_between_runs(tmp_path):
    counts = [9, 9, 9]
    rep = []
    path, _branch_names = _repo(tmp_path, {"docs/a.md": "`654321`\n"}, ids=[])
    real = ce._known_cycle_ids
    ce._known_cycle_ids = lambda repo: (set(), [])
    try:
        ce.check_doc_cycle_id(rep, [path], counts)
        assert counts == [1, 1, 1]
        ce.check_doc_cycle_id(rep, [path], counts)
        assert counts == [1, 1, 1]
    finally:
        ce._known_cycle_ids = real


def test_no_ledger_root_reads_nothing(tmp_path):
    rep = []
    counts = []
    ce.check_doc_cycle_id(rep, [str(tmp_path / "nowhere" / "x.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_the_cited_ids_are_yielded_in_order():
    text = "a `111111`\nb `222222` and `333333`\n"
    assert list(ce._cited_cycle_ids(text)) == [(1, "111111"), (2, "222222"), (2, "333333")]
