"""A row's metrics square must name the cases the gate measures, both sides."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_metrics_square_names_the_cases_it_measures_unbound


def _ledger(tmp_path):
    path = tmp_path / "benchmarks" / "ledger"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _block():
    return {
        "baseline": {"primary_tok_s": 1.0},
        "candidate": {"primary_tok_s": 1.1},
        "ratio_tok_s": 1.1,
    }


def _square():
    return {"decode_b1": _block(), "decode_b8": _block(), "prefill_512": _block()}


def _row(tmp_path, metrics, run="224500", body=None):
    path = _ledger(tmp_path) / f"{run}.json"
    doc = body if body is not None else {"run_id": run, "metrics": metrics}
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def test_no_ledger_directory_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_row_without_metrics_is_silent(tmp_path):
    _row(tmp_path, None, body={"run_id": "224500"})
    assert ARM(tmp_path) == []


def test_a_metrics_block_that_is_not_a_mapping_is_silent(tmp_path):
    _row(tmp_path, ["decode_b1"])
    assert ARM(tmp_path) == []


def test_an_empty_square_is_silent(tmp_path):
    _row(tmp_path, {})
    assert ARM(tmp_path) == []


def test_the_three_measured_cases_are_silent(tmp_path):
    _row(tmp_path, _square())
    assert ARM(tmp_path) == []


def test_a_fourth_case_is_a_break(tmp_path):
    square = _square()
    square["decode_b16"] = _block()
    _row(tmp_path, square)
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "a case no other row measures" in bad[0]


def test_one_missing_case_is_a_break(tmp_path):
    square = _square()
    del square["decode_b8"]
    _row(tmp_path, square)
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "decode_b8" in bad[0]


def test_two_missing_cases_are_named_together(tmp_path):
    _row(tmp_path, {"decode_b1": _block()})
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "decode_b8" in bad[0] and "prefill_512" in bad[0]


def test_a_missing_case_says_the_row_records_no_reading(tmp_path):
    square = _square()
    del square["prefill_512"]
    _row(tmp_path, square)
    assert "what those cases measured" in ARM(tmp_path)[0]


def test_the_extra_case_is_named_in_sorted_order(tmp_path):
    square = _square()
    square["zeta_case"] = _block()
    square["alpha_case"] = _block()
    _row(tmp_path, square)
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert bad[0].index("alpha_case") < bad[0].index("zeta_case")


def test_a_block_that_is_not_a_mapping_is_a_break(tmp_path):
    square = _square()
    square["decode_b1"] = 1.0
    _row(tmp_path, square)
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "is not a block of readings" in bad[0]


def test_a_block_without_a_baseline_is_a_break(tmp_path):
    square = _square()
    del square["decode_b1"]["baseline"]
    _row(tmp_path, square)
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "carries no baseline reading" in bad[0]


def test_a_block_without_a_candidate_is_a_break(tmp_path):
    square = _square()
    del square["prefill_512"]["candidate"]
    _row(tmp_path, square)
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "carries no candidate reading" in bad[0]


def test_a_baseline_written_as_a_number_is_a_break(tmp_path):
    square = _square()
    square["decode_b8"]["baseline"] = 1.0
    _row(tmp_path, square)
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "carries no baseline reading" in bad[0]


def test_a_candidate_written_as_null_is_a_break(tmp_path):
    square = _square()
    square["decode_b8"]["candidate"] = None
    _row(tmp_path, square)
    assert len(ARM(tmp_path)) == 1


def test_an_extra_side_is_not_judged(tmp_path):
    square = _square()
    square["decode_b1"]["replica"] = {"primary_tok_s": 1.0}
    _row(tmp_path, square)
    assert ARM(tmp_path) == []


def test_an_unreadable_row_is_silent(tmp_path):
    path = _ledger(tmp_path) / "224500.json"
    path.write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_the_message_names_the_run_id_it_reads(tmp_path):
    square = _square()
    del square["decode_b1"]
    _row(tmp_path, square, run="224500")
    assert ARM(tmp_path)[0].startswith("224500: ")


def test_the_message_falls_back_to_the_file_stem(tmp_path):
    square = _square()
    del square["decode_b1"]
    _row(tmp_path, square, run="224500", body={"metrics": square})
    assert ARM(tmp_path)[0].startswith("224500: ")
