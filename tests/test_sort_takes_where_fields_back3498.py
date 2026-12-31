"""BACK-3498: ``--sort`` takes every field ``--where`` takes, on every noun that has both.

``ast`` refused none and sorted by few: ``kind``, ``decorator``, ``param_type``, ``return_type``, ``has_annotations``,
``callers`` and ``method`` filtered, and as sort fields left the rows unsorted. Text sorts as text, a list by its first
item, no before yes, and a row without a value comes last in either direction.
"""

import json
import re
import subprocess

import pytest

from conftest import _run_reveal_direct
from reveal.adapters.registry import get_adapter_class, list_supported_schemes

SOURCE = '''import os


def plain(a, b):
    return helper(a)


@zeta
@alpha
def typed(x: int, y: str) -> str:
    return helper(x)


@beta
def helper(z: bytes) -> bool:
    return z


class Box:
    def lid(self, item: dict):
        def inner():
            return item
        return inner()
'''
# git reads content in the changed lines of a commit: a search, which leaves no value on the row to sort by.
NOT_ON_A_ROW = {('git', 'content')}
# claude's fields belong to one answer each, and need sessions to run: read from the tables that judge both controls.
CLAUDE = {'session': 'claude_session_list', 'tool': 'claude_workflow'}


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / 'a.py').write_text(SOURCE, encoding='utf-8')
    (tmp_path / 'b.py').write_text('def other():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'rows.json').write_text('[{"n": 2, "s": "b"}, {"n": 1, "s": "a"}]', encoding='utf-8')
    (tmp_path / 'docs').mkdir()
    for name in ('one', 'two'):
        (tmp_path / 'docs' / f'{name}.md').write_text(f'---\ntitle: {name}\nrank: 1\n---\n# {name}\n', encoding='utf-8')
    for argv in (['init', '-q'], ['add', '.'], ['commit', '-q', '-m', 'one']):
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false', *argv],
                       cwd=tmp_path, check=True, capture_output=True, timeout=60)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _controls(noun):
    return {spec.name: spec for spec in getattr(get_adapter_class(noun), 'PARAM_SPECS', ())}


def _declared_fields(noun):
    """What the noun says ``--where`` takes: its closed list, or for a noun whose fields are its data, the data's."""
    data = {'json': ('n', 's'), 'markdown': ('title', 'rank')}
    if noun == 'ast':
        return [*get_adapter_class('ast').get_schema()['filter_fields'], 'method', 'line', 'owner']
    return data.get(noun) or [field for field in _controls(noun)['where'].fields if not field.endswith('.*')]


REQUESTS = {'ast': ['ast', 'a.py'], 'git': ['git', '.', '--view', 'history'], 'json': ['json', 'rows.json'],
            'markdown': ['markdown', 'docs'], 'metrics': ['metrics', '.']}


def _answer(*argv):
    result = _run_reveal_direct(*argv, '--format', 'json')
    assert result.returncode == 0, (argv, result.stderr)
    return json.loads(result.stdout)


def _sorts(noun, field):
    warnings = _answer(*REQUESTS[noun], f'--sort={field}')['meta']['warnings']
    return 'unknown_sort_field' not in [warning['type'] for warning in warnings]


def test_every_noun_with_both_controls_is_here():
    both = {noun for noun in list_supported_schemes() if {'where', 'sort'} <= _controls(noun).keys()}
    assert both == {*REQUESTS, 'claude'}


@pytest.mark.parametrize('noun', sorted(REQUESTS))
def test_sort_takes_every_field_where_takes(project, noun):
    fields = _declared_fields(noun)
    assert len(fields) >= 2
    refused = {(noun, field) for field in fields if not _sorts(noun, field)}
    assert refused == {pair for pair in NOT_ON_A_ROW if pair[0] == noun}


def test_claude_sorts_each_answer_by_the_field_that_filters_it():
    from reveal.adapters.claude.pagination import PAGE_SPECS
    assert set(_controls('claude')['where'].fields) == set(CLAUDE)
    assert all(field in PAGE_SPECS[answer][1] for field, answer in CLAUDE.items())


def _order(*argv):
    return [row.get('qualified_name', row['name']) for row in _answer('ast', 'a.py', *argv)['results']]


@pytest.mark.parametrize('field, valued, last', [
    ('decorator', ['helper', 'typed'], ['plain', 'Box.lid', 'inner']),  # beta, zeta: the first one written
    ('param_type', ['helper', 'Box.lid', 'typed'], ['plain', 'inner']),  # bytes, dict, int
    ('return_type', ['helper', 'typed'], ['plain', 'Box.lid', 'inner']),  # bool, str
    ('has_annotations', ['plain', 'inner', 'typed', 'helper', 'Box.lid'], []),
    ('callers', ['plain', 'typed', 'Box.lid', 'inner', 'helper'], []),
    ('method', ['inner'], ['plain', 'typed', 'helper', 'Box.lid']),  # said only of an owned function that is none
])
def test_values_sort_and_a_missing_one_is_last_both_ways(project, field, valued, last):
    def label(name):
        return name.replace('Box.inner', 'inner')
    ascending = [label(name) for name in _order('--kind', 'function', f'--sort={field}')]
    descending = [label(name) for name in _order('--kind', 'function', f'--sort=-{field}')]
    assert ascending == valued + last
    assert descending[len(valued):] == last and set(descending[:len(valued)]) == set(valued)
    if field in ('decorator', 'param_type', 'return_type'):
        assert descending[:len(valued)] == valued[::-1]


def test_kind_sorts_by_the_category(project):
    categories = [row['category'] for row in _answer('ast', 'a.py', '--sort=kind')['results']]
    assert categories == sorted(categories) and len(set(categories)) == 3


def test_the_hint_lists_only_words_both_controls_take(project):
    text = _run_reveal_direct('ast', 'a.py', '--where', 'nosuch=1').stdout
    [line] = re.findall(r'Valid keys: (.*)', text)
    words = line.split(', ')
    assert {'kind', 'nesting_depth', 'owner', 'method'} <= set(words)
    assert not {'size', 'reveal_type', 'type', 'depth'} & set(words)
    for word in words:
        run = _run_reveal_direct('ast', 'a.py', '--where', word)
        assert run.returncode == 0 and 'recognized' not in run.stdout, (word, run.stderr)
        assert _run_reveal_direct('ast', 'a.py', f'--sort={word}').returncode == 0


def test_a_field_filled_in_after_the_sort_is_said_to_be_none(project):
    answer = _answer('ast', '.', '--sort=provenance')
    assert [w['field'] for w in answer['meta']['warnings'] if w['type'] == 'unknown_sort_field'] == ['provenance']


def test_control_the_fields_that_sorted_before(project):
    names = _order('--kind', 'function', '--sort=name')
    assert [name.rpartition('.')[2] for name in names] == ['helper', 'inner', 'lid', 'plain', 'typed']
    lines = [row['line_count'] for row in _answer('ast', 'a.py', '--sort=-lines')['results']]
    assert lines == sorted(lines, reverse=True)
