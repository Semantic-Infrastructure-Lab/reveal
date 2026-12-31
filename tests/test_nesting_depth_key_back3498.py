"""BACK-3498: how deep a function nests is ``nesting_depth`` in every JSON answer, in ``--where`` and in ``--sort``.

The file outline, ``ast`` and ``metrics`` printed it as ``depth`` while ``ast --where depth`` exited 2 naming
``nesting_depth``, and ``ast --sort=-nesting_depth`` left the rows unsorted. ``depth`` stays what it is elsewhere: the
place of a row in the ``--typed`` tree, and the hops of a call walk.
"""

import json
from pathlib import Path

import pytest
import yaml

from conftest import _run_reveal_direct
from reveal import api

CONFORMANCE_DIR = Path(__file__).parent / 'fixtures' / 'conformance'
LANGUAGES = sorted(yaml.safe_load((CONFORMANCE_DIR / 'expected.yaml').read_text(encoding='utf-8')))

NESTED = ('def flat():\n    return 1\n\n\n'
          'def deep(x):\n    if x:\n        for i in x:\n            while i:\n                if i:\n'
          '                    with i:\n                        return i\n\n\n'
          'class Box:\n    def lid(self, x):\n        if x:\n            return x\n')
# The analyzer measures no nesting, so neither its outline row nor its ast row has the key (BACK-3554 point 47).
NOT_MEASURED = {'zig'}
# SQL, and a Kotlin function read out of a parse error, build their rows by hand.
BY_HAND = {
    'q.sql': 'CREATE FUNCTION f(a int) RETURNS int AS $$ SELECT a $$ LANGUAGE sql;\n',
    'r.kt': 'fun healthy(): Int { return 1 }\n\nfun damaged(\n',
}


@pytest.fixture
def nested(tmp_path, monkeypatch):
    (tmp_path / 'n.py').write_text(NESTED, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return 'n.py'


def _json(*argv):
    result = _run_reveal_direct(*argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _names_nesting(row, measured=True):
    return ('nesting_depth' in row) is measured and 'depth' not in row


@pytest.mark.parametrize('language', LANGUAGES)
def test_outline_and_ast_rows_agree_in_every_language(monkeypatch, language):
    [sample] = (CONFORMANCE_DIR / language).glob('sample.*')
    monkeypatch.chdir(sample.parent)
    outline = _json(sample.name)['structure']['functions']
    listed = [row for row in _json('ast', sample.name, '--limit', '0')['results'] if row['category'] == 'functions']
    assert outline and listed
    assert [row for row in outline if not _names_nesting(row, language not in NOT_MEASURED)] == []
    assert [row for row in listed if not _names_nesting(row, language not in NOT_MEASURED)] == []
    assert [row.get('nesting_depth') for row in outline] == [row.get('nesting_depth') for row in listed]


@pytest.mark.parametrize('name', sorted(BY_HAND))
def test_rows_an_analyzer_builds_by_hand(tmp_path, monkeypatch, name):
    (tmp_path / name).write_text(BY_HAND[name], encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    functions = api.analyze(name)['structure']['functions']
    assert functions and all(_names_nesting(row) for row in functions), functions


def test_metrics_names_it_too(nested):
    [row] = _json('metrics', nested)['files'][0]['issues']['deep_nesting']
    assert row['name'] == 'deep' and _names_nesting(row) and row['nesting_depth'] == 5


@pytest.mark.parametrize('field, order', [('nesting_depth', ['flat', 'Box.lid', 'deep']), ('-nesting_depth', ['deep', 'Box.lid', 'flat'])])
def test_ast_sorts_by_it(nested, field, order):
    answer = _json('ast', nested, '--kind', 'function', f'--sort={field}')
    assert [row.get('qualified_name', row['name']) for row in answer['results']] == order
    assert answer['meta']['warnings'] == []


@pytest.mark.expects_refusal
@pytest.mark.parametrize('retired, current', [('depth', 'nesting_depth'), ('type', 'kind')])
def test_a_retired_word_is_refused_in_sort_as_it_is_in_where(nested, retired, current):
    where = _run_reveal_direct('ast', nested, '--where', f'{retired}=1')
    assert where.returncode == 2 and current in where.stderr
    for sort in (retired, f'-{retired}'):
        refused = _run_reveal_direct('ast', nested, f'--sort={sort}')
        assert refused.returncode == 2 and f"--sort={sort.replace(retired, current)}" in refused.stderr, refused.stderr
        with pytest.raises(ValueError, match=current):
            api.query('ast', nested, sort=sort)


def test_control_the_other_depths_keep_their_name(nested):
    tree = _json(nested, '--typed')['tree']
    [box] = [row for row in tree if row['name'] == 'Box']
    assert box['depth'] == 0 and box['children'][0]['depth'] == 1  # its place in the tree; lid nests its code 1 deep too
    [deep] = [row for row in tree if row['name'] == 'deep']
    assert deep['depth'] == 0 and 'nesting_depth' not in deep


def test_control_the_text_outline_prints_the_same_words(nested):
    text = _run_reveal_direct(nested).stdout
    assert 'deep(x) [7 lines, depth:5]' in text and 'flat() [2 lines, depth:0]' in text
