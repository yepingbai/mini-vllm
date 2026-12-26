"""A117: a default a document states must equal the default the code has."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

README = """### 采样参数

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `temperature` | 1.0 | 采样温度 |
| `max_tokens` | 64（API 默认 256） | 最多生成 |
| `top_k` | -1 | 只保留前 k 个 |
| `n`（仅 API） | 1 | 候选数 |

`--threads N` 覆盖线程数，`--reps N` 覆盖重复次数（默认 2，取中位数）。

CPU 压测 harness：10 个场景（S0–S9）。
"""

PARAMS = """@dataclass
class SamplingParams:
    temperature: float = 1.0
    max_tokens: int = 64
    top_k: int = -1
    stop_token_ids: list[int] = field(default_factory=list)
"""

PROTOCOL = """class Request(BaseModel):
    n: int = Field(default=1, ge=1)
"""

SERVER = """def api(default_max_tokens: int = 256):
    pass
"""

BENCH = """SCENARIOS = {
    "S0": a,
    "S1": b,
    "S2": c,
    "S3": d,
    "S4": e,
    "S5": f,
    "S6": g,
    "S7": h,
    "S8": i,
    "S9": j,
}
parser.add_argument("--reps", type=int, default=2, help="reps")
"""


def _repo(tmp_path, readme=None, params=None, protocol=None, server=None, bench=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "mini_vllm" / "server").mkdir(parents=True)
    (repo / "benchmarks").mkdir(exist_ok=True)
    (repo / "README.md").write_text(readme if readme is not None else README, encoding="utf-8")
    (repo / "mini_vllm" / "sampling_params.py").write_text(
        params if params is not None else PARAMS, encoding="utf-8")
    (repo / "mini_vllm" / "server" / "protocol.py").write_text(
        protocol if protocol is not None else PROTOCOL, encoding="utf-8")
    (repo / "mini_vllm" / "server" / "api_server.py").write_text(
        server if server is not None else SERVER, encoding="utf-8")
    (repo / "benchmarks" / "bench_cpu.py").write_text(
        bench if bench is not None else BENCH, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_documented_defaults(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_table_that_matches_the_code_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [7, 7, 0]


def test_a_stale_sampling_default_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, readme=README.replace(
        "| `max_tokens` | 64（API 默认 256） |", "| `max_tokens` | 128（API 默认 256） |")))
    assert len(rep) == 1
    assert "documents max_tokens as 128" in rep[0]["msg"]
    assert counts == [7, 6, 1]


def test_a_stale_api_default_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, server=SERVER.replace("= 256", "= 512")))
    assert len(rep) == 1
    assert "API default max_tokens is 256" in rep[0]["msg"]
    assert counts == [7, 6, 1]


def test_a_stale_candidate_count_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, protocol=PROTOCOL.replace("default=1", "default=2")))
    assert len(rep) == 1
    assert "documents n as 1" in rep[0]["msg"]
    assert counts == [7, 6, 1]


def test_a_stale_reps_default_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, bench=BENCH.replace("default=2", "default=3")))
    assert len(rep) == 1
    assert "documents --reps as defaulting to 2" in rep[0]["msg"]
    assert counts == [7, 6, 1]


def test_a_stale_scenario_count_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, readme=README.replace(
        "10 个场景（S0–S9）", "3 个场景（S0–S2）")))
    assert len(rep) == 1
    assert "states 3 scenarios (S0-S2)" in rep[0]["msg"]
    assert counts == [7, 6, 1]


def test_a_row_for_a_field_the_code_does_not_have_is_not_a_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, readme=README.replace(
        "| `top_k` | -1 |", "| `mystery` | 7 |")))
    assert rep == []
    assert counts == [6, 6, 0]


def test_without_the_dataclass_only_the_other_defaults_are_claims(tmp_path):
    repo = _repo(tmp_path, params="")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [4, 4, 0]


def test_a_scenario_span_that_stops_before_the_last_scenario_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, readme=README.replace(
        "10 个场景（S0–S9）", "10 个场景（S0–S5）")))
    assert len(rep) == 1
    assert "states 10 scenarios (S0-S5)" in rep[0]["msg"]
    assert "S9" in rep[0]["msg"]
    assert counts == [7, 6, 1]


def test_a_new_scenario_missing_from_the_span_is_flagged(tmp_path):
    bench = BENCH.replace('    "S9": j,\n}', '    "S9": j,\n    "S10": k,\n}')
    rep, counts = _scan(_repo(tmp_path, readme=README.replace(
        "10 个场景（S0–S9）", "11 个场景（S0–S9）"), bench=bench))
    assert len(rep) == 1
    assert "states 11 scenarios (S0-S9)" in rep[0]["msg"]
    assert "S10" in rep[0]["msg"]
    assert counts == [7, 6, 1]
