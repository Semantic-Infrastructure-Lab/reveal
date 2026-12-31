"""BACK-3554 point 47: ``ast`` leaves ``nesting_depth`` out of a row whose nesting was never measured.

The Zig analyzer measures none (BACK-3550), and ``ast`` printed 0 for a function nested three deep, so
``--where 'nesting_depth<1'`` listed it as flat. The row has no value now, and ``--where`` treats it as every noun treats a
field the row does not have: it equals only ``null``, meets no comparison, and is absent to ``!FIELD``.
"""

import json

import pytest

from conftest import _run_reveal_direct

ZIG = '''fn deep(x: u32) u32 {
    if (x > 1) {
        if (x > 2) {
            while (true) {
                return x;
            }
        }
    }
    return 0;
}

test "works" {
    _ = deep(1);
}
'''
PYTHON = 'def flat():\n    return 1\n\n\ndef nest(x):\n    if x:\n        return 2\n'
# The same three facts as rows of data: 0, 1 and no value.
ROWS = [{'name': 'flat', 'nesting_depth': 0}, {'name': 'nest', 'nesting_depth': 1}, {'name': 'deep'}]

TERMS = [
    ('nesting_depth<1', ['flat']),
    ('nesting_depth=0', ['flat']),
    ('nesting_depth>=0', ['flat', 'nest']),
    ('nesting_depth=0..3', ['flat', 'nest']),
    ('nesting_depth', ['flat', 'nest']),
    ('nesting_depth!=0', ['deep', 'nest']),
    ('nesting_depth=null', ['deep']),
    ('!nesting_depth', ['deep']),
]


@pytest.fixture
def code(tmp_path, monkeypatch):
    (tmp_path / 'a.py').write_text(PYTHON, encoding='utf-8')
    (tmp_path / 'z.zig').write_text(ZIG, encoding='utf-8')
    (tmp_path / 'rows.json').write_text(json.dumps(ROWS), encoding='utf-8')
    monkeypatch.chdir(tmp_path)


def _json(*argv):
    result = _run_reveal_direct(*argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_no_row_of_the_file_claims_a_depth(code):
    rows = _json('ast', 'z.zig')['results']
    assert sorted(row['name'] for row in rows) == ['deep', 'works']
    assert [row['name'] for row in rows if 'nesting_depth' in row] == []
    assert {row['name']: row['complexity'] for row in rows} == {'deep': 4, 'works': 1}  # what was measured stays


@pytest.mark.parametrize('term, names', TERMS)
def test_where_reads_the_row_as_one_without_the_field(code, term, names):
    rows = _json('ast', '.', '--kind', 'function', '--where', term)['results']
    assert sorted(row['name'] for row in rows) == names


@pytest.mark.parametrize('term, names', TERMS)
def test_control_the_json_noun_answers_a_missing_field_the_same(code, term, names):
    assert sorted(row['name'] for row in _json('json', 'rows.json', '--where', term)['value']) == names


@pytest.mark.parametrize('field, names', [('nesting_depth', ['flat', 'nest', 'deep']), ('-nesting_depth', ['nest', 'flat', 'deep'])])
def test_sort_puts_the_row_last_both_ways(code, field, names):
    assert [row['name'] for row in _json('ast', '.', '--kind', 'function', f'--sort={field}')['results']] == names


def test_sort_on_a_file_with_no_depth_says_it_did_not_sort(code):
    warnings = _json('ast', 'z.zig', '--sort=nesting_depth')['meta']['warnings']
    assert [w['field'] for w in warnings if w['type'] == 'unknown_sort_field'] == ['nesting_depth']
