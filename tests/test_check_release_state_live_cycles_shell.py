"""A static cycles page must ship a shell, not a frozen board."""

from pathlib import Path

from scripts import check_release_state as crs

ROOT = Path(__file__).resolve().parents[1]

SHELL = """<header>
  <span><b id="source">未加载</b></span>
  <span>轮次 <b id="count">—</b></span>
  <span>读取于 <b id="loaded">—</b></span>
  <span>数据 build <b id="built">—</b></span>
</header>
<div id="kpis" class="grid kpi"></div>
<div id="perf"></div>
<div id="cum"></div>
<div id="abs" class="grid"></div>
<div id="decisions"></div>
<div id="cycles"></div>
<script>
const DATA_FILE = "live-cycles-data.js";
</script>
"""


def build(tmp_path, page=SHELL, payload='{"cycles": [{"cycle": "000001"}]}'):
    board = tmp_path / "benchmarks" / "results" / "dashboard"
    board.mkdir(parents=True)
    if page is not None:
        (board / "live-cycles.html").write_text(page, encoding="utf-8")
    if payload is not None:
        (board / "live-cycles-data.js").write_text(
            "window.BOARD = " + payload + ";\n", encoding="utf-8")
    return tmp_path


def arm(root):
    return crs._live_cycles_page_carries_no_numbers_of_its_own_unbound(root)


def test_a_missing_page_is_not_judged(tmp_path):
    assert arm(build(tmp_path, page=None)) == []


def test_a_plain_shell_is_silent(tmp_path):
    assert arm(build(tmp_path)) == []


def test_a_filled_cycles_table_breaks(tmp_path):
    page = SHELL.replace('<div id="cycles"></div>',
                         '<div id="cycles"><table><tr><td>1807</td></tr></table></div>')
    assert "already filled" in " ".join(arm(build(tmp_path, page=page)))


def test_a_filled_kpi_strip_breaks(tmp_path):
    page = SHELL.replace('<div id="kpis" class="grid kpi"></div>',
                         '<div id="kpis" class="grid kpi"><b>78.76</b></div>')
    assert "already filled" in " ".join(arm(build(tmp_path, page=page)))


def test_a_filled_cumulative_panel_breaks(tmp_path):
    page = SHELL.replace('<div id="cum"></div>',
                         '<div id="cum"><svg><text>2.837×</text></svg></div>')
    assert "#cum" in " ".join(arm(build(tmp_path, page=page)))


def test_a_number_in_the_count_pill_breaks(tmp_path):
    page = SHELL.replace('<b id="count">—</b>', '<b id="count">1807</b>')
    assert "count" in " ".join(arm(build(tmp_path, page=page)))


def test_a_loaded_source_reads_as_current(tmp_path):
    page = SHELL.replace('<b id="source">未加载</b>', '<b id="source">ledger/</b>')
    assert "source" in " ".join(arm(build(tmp_path, page=page)))


def test_a_stamped_build_time_breaks(tmp_path):
    page = SHELL.replace('<b id="built">—</b>', '<b id="built">12-25 08:12</b>')
    assert "built" in " ".join(arm(build(tmp_path, page=page)))


def test_a_page_without_a_data_file_breaks(tmp_path):
    page = SHELL.replace('const DATA_FILE = "live-cycles-data.js";', "")
    assert "names no data file" in " ".join(arm(build(tmp_path, page=page)))


def test_a_data_file_that_is_not_beside_it_breaks(tmp_path):
    page = SHELL.replace("live-cycles-data.js", "cycles.js")
    assert "not" in " ".join(arm(build(tmp_path, page=page)))


def test_a_data_file_without_cycles_breaks(tmp_path):
    assert "no cycles" in " ".join(
        arm(build(tmp_path, payload='{"board": []}')))


def test_unparsable_data_breaks(tmp_path):
    assert "no cycles" in " ".join(
        arm(build(tmp_path, payload='not json at all')))


def test_a_container_the_template_drops_is_not_judged(tmp_path):
    page = SHELL.replace('<div id="decisions"></div>', "")
    assert arm(build(tmp_path, page=page)) == []


def test_whitespace_inside_a_container_is_still_empty(tmp_path):
    page = SHELL.replace('<div id="perf"></div>', '<div id="perf">\n  \n</div>')
    assert arm(build(tmp_path, page=page)) == []


def test_the_published_board_is_a_shell():
    assert arm(ROOT) == []
