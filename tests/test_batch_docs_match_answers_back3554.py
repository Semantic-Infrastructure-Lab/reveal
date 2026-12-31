"""Sentences of MIGRATING, ROADMAP, the metrics guide and the json schema page that a review of the 1.0 batch found missing or
false, each beside the answer it describes (BACK-3554)."""

import json
import re
from pathlib import Path

import pytest

import reveal
from conftest import _run_reveal_direct
from reveal.adapters.stats.aggregation import _churn_multiplier, identify_hotspots
from reveal.adapters.stats.renderer import _print_hotspots

ROOT = Path(reveal.__file__).resolve().parent.parent
MIGRATING = (ROOT / 'MIGRATING_TO_1.0.md').read_text(encoding='utf-8')
METRICS = (ROOT / 'reveal/docs/adapters/METRICS_ADAPTER_GUIDE.md').read_text(encoding='utf-8')


@pytest.fixture
def here(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _answer(*argv):
    return json.loads(_run_reveal_direct(*argv, '--format', 'json').stdout)


def _bullet(opening):
    """The MIGRATING bullet that starts with *opening*."""
    bullets = [' '.join(part.split()) for part in re.split(r'^- ', MIGRATING, flags=re.M)]
    found = [bullet for bullet in bullets if bullet.startswith(opening)]
    assert len(found) == 1, (opening, len(found))
    return found[0]


def test_grep_rows_are_in_line_order_and_migrating_says_they_moved(here):
    (here / 'g.py').write_text('class A:\n    def b(self):\n        return needle\n    needle = 1\n\nneedle = 2\n', encoding='utf-8')
    rows = _run_reveal_direct('g.py', '--grep', 'needle', '--format', 'grep').stdout.splitlines()
    assert [int(row.split(':')[1]) for row in rows] == [3, 4, 6]
    assert 'line order' in _bullet('`--grep PATTERN --format json`')


def test_a_link_of_another_scheme_has_no_target_and_migrating_says_so(here):
    (here / 'l.md').write_text('# T\n[a](tel:1) [c](nofile.md)\n', encoding='utf-8')
    other, internal = _answer('l.md', '--links')['structure']['links']
    assert other['type'] == 'other' and 'target' not in other and internal['target'] == 'nofile.md'
    assert 'no `broken` and no `target`' in _bullet('`reveal FILE.md --links --format json`')


def test_ast_names_a_sheet_by_its_name_and_migrating_says_so(here):
    openpyxl = pytest.importorskip('openpyxl')
    book = openpyxl.Workbook()
    book.active.title = 'Data'
    book.active.append([1, 2])
    book.save('t.xlsx')
    assert [row['name'] for row in _answer('ast', 't.xlsx')['results']] == ['Data']
    assert '`reveal ast FILE.xlsx`' in _bullet('A sheet of an `.xlsx`')


def test_an_empty_mapping_is_empty_frontmatter_and_migrating_names_both_old_words(here):
    (here / 'e.md').write_text('---\n{}\n---\n# T\n', encoding='utf-8')
    [issue] = _answer('markdown', '.', '--view', 'lint', '--lint-fields', 'title')['issues']
    assert issue['issue'] == 'empty_frontmatter'
    assert '`missing_fields` with `--lint-fields`' in _bullet('`reveal markdown DIR --view lint`')


def test_the_sides_of_a_diffed_function_say_nesting_depth_and_migrating_names_the_place(here):
    (here / 'a.py').write_text('def f(a):\n    if a:\n        return 1\n', encoding='utf-8')
    (here / 'b.py').write_text('def f(a):\n    if a:\n        if a:\n            return 1\n', encoding='utf-8')
    [row] = _answer('diff', 'a.py', 'b.py')['diff']['functions']
    assert (row['left']['nesting_depth'], row['right']['nesting_depth']) == (1, 2)
    assert '`diff.functions[].left`' in _bullet("How deep a function's code nests")


def test_the_word_for_a_whole_float_is_where_a_caller_reads_it(here):
    (here / 'n.json').write_text('{"a": 1.0, "b": 1}', encoding='utf-8')
    assert (_answer('json', 'n.json/a')['value_type'], _answer('json', 'n.json/b')['value_type']) == ('number', 'integer')
    assert '`1.0` is `number`' in _bullet('In `reveal json FILE --format json`')
    page = _run_reveal_direct('help://schemas/json/json_value', '--format', 'json').stdout
    assert 'fraction or an exponent (1.5, 1.0, 1e3) is number' in page
    assert '1.0 is a number' in _run_reveal_direct('help://schemas/json').stdout


def test_the_one_answer_without_meta_is_named_where_every_answer_is_promised_it():
    """When the self-check gains ``meta``, this fails: take the exception out of both documents."""
    assert 'meta' not in _answer('reveal://', '--check', '--select', 'V001')
    assert 'but `reveal reveal:// --check`' in _bullet('So do the last answers that lacked it')
    contract = (ROOT / 'reveal/docs/development/OUTPUT_CONTRACT.md').read_text(encoding='utf-8')
    assert 'all but `reveal reveal:// --check`' in contract


def test_the_roadmap_names_the_module_that_holds_the_retired_names():
    text = ' '.join((ROOT / 'ROADMAP.md').read_text(encoding='utf-8').split())
    module = re.search(r'retired-names table in `(reveal/[\w/]+\.py)`', text).group(1)
    assert re.search(r'^RETIREMENTS\b.*=', (ROOT / module).read_text(encoding='utf-8'), re.M)


def test_the_metrics_guide_gives_the_churn_factor_the_score_uses():
    section = METRICS.partition('**Factor 5: Churn')[2].partition('**Total hotspot score**')[0]
    commits, factor = re.search(r'Example: touched (\d+) times → .*= ([\d.]+)', section).groups()
    assert round(_churn_multiplier(int(commits)), 2) == float(factor)
    most, cap = re.search(r'at most ([\d.]+)×, from (\d+) commits', section).groups()
    assert _churn_multiplier(int(cap) - 1) < _churn_multiplier(int(cap)) == _churn_multiplier(10 ** 6) == float(most)
    assert '0.2' not in section and '0.2 per extra commit' not in METRICS


def _row(file, quality, long_functions, deep, commits):
    return {'file': file, 'lines': {'total': 1}, 'elements': {'functions': 9}, 'complexity': {'average': 1.0},
            'quality': {'score': quality, 'long_functions_count': long_functions, 'deep_nesting_count': deep}}, commits


def test_the_ranking_the_metrics_guide_shows_is_what_those_files_print(capsys):
    """Scores and phrases, both times the guide shows them."""
    rows = [_row('core.py', 45.2, 3, 2, 4), _row('legacy/parser.py', 52.1, 1, 0, 51)]
    hotspots = identify_hotspots([stats for stats, _ in rows], {stats['file']: commits for stats, commits in rows})
    _print_hotspots({'hotspots': hotspots})
    printed = capsys.readouterr().out.strip()
    shown = re.findall(r'^```\n(Top Hotspots.*?)\n```', METRICS, re.S | re.M)
    assert len(shown) == 2 and set(shown) == {printed}
