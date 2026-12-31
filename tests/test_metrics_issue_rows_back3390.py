"""BACK-3390, rows L5 and L8, ruled 2026-12-30: one name for one thing in a ``metrics`` file row.

``issues.long_functions[]`` and ``issues.deep_nesting[]`` said ``start_line`` where other answers say ``line_start``, and
``quality`` held two numbers under the names of those two lists.
"""

import json

import pytest

from conftest import _run_reveal_direct
from reveal.adapters.stats.adapter import MetricsAdapter
from reveal.adapters.stats.renderer import StatsRenderer

LONG = 'def long():\n' + '    x = 1\n' * 130
DEEP = ('\n\ndef deep(x):\n    if x:\n        for i in x:\n            while i:\n                if i:\n'
        '                    with i:\n                        return i\n')
RENAMED = {'long_functions': 'long_functions_count', 'deep_nesting': 'deep_nesting_count'}


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / 'bad.py').write_text(LONG + DEEP, encoding='utf-8')
    (tmp_path / 'good.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _metrics(*argv):
    result = _run_reveal_direct('metrics', *argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize('target', ['.', 'bad.py'])
def test_an_issue_row_says_where_it_starts_as_line_start(project, target):
    [row] = [row for row in _metrics(target)['files'] if row['file'].endswith('bad.py')]
    found = {kind: [(item['name'], item.get('line_start')) for item in rows] for kind, rows in row['issues'].items()}
    assert found == {'long_functions': [('long', 1)], 'deep_nesting': [('deep', 134)]}
    assert not any('start_line' in item for rows in row['issues'].values() for item in rows)


def test_no_number_has_the_name_of_a_list_beside_it(project):
    for row in _metrics('.')['files']:
        assert not row['quality'].keys() & row['issues'].keys()
        assert {name: row['quality'][count] for name, count in RENAMED.items()} == \
            {name: len(rows) for name, rows in row['issues'].items()}


@pytest.mark.parametrize('old, new', sorted(RENAMED.items()))
def test_the_counts_filter_and_sort_and_the_old_name_says_it_was_renamed(project, old, new):
    current = _metrics('.', '--where', f'quality.{new}>0')
    assert [row['file'] for row in current['files']] == ['bad.py'] and current['meta']['warnings'] == []
    assert [row['file'] for row in _metrics('.', f'--sort=-quality.{new}')['files']] == ['bad.py', 'good.py']
    former = _metrics('.', '--where', f'quality.{old}>0')
    assert [row['file'] for row in former['files']] == ['bad.py']
    assert [w['type'] for w in former['meta']['warnings']] == ['deprecated_field']
    assert f'quality.{new}' in former['meta']['warnings'][0]['message']


def test_control_the_text_prints_the_same_counts(project, capsys):
    StatsRenderer.render_element(MetricsAdapter('.').get_element('bad.py'))
    element = capsys.readouterr().out
    assert 'Long funcs: 1' in element and 'Deep nest:  1' in element
    ranking = _run_reveal_direct('metrics', '.', '--view', 'hotspots').stdout
    assert '1 function(s) >100 lines' in ranking and '1 function(s) depth >4' in ranking
