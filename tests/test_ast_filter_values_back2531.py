"""BACK-2531: an ast:// filter VALUE that cannot match is not a genuine zero.

A numeric field compared with a non-number (``complexity>abc``, a doubled operator such as
``complexity>>3``, a range with a non-numeric end), and an ordering comparison of any field with
a non-number (``name>a`` never matched: ordering compares numbers), is an invalid request: exit 2.
A ``type=`` that names no element category in the scan answers, but says so and lists the
categories present (types differ by language, so the set is open and this is a warning, like
a misspelled filter key, BACK-1111).
"""
import json

import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.component


@pytest.fixture
def tree(tmp_path):
    (tmp_path / 'a.py').write_text(
        'class C:\n    def m(self, x):\n        if x:\n            return 1\n        return 2\n\n'
        'def f(a):\n    for i in a:\n        if i:\n            print(i)\n',
        encoding='utf-8')
    return tmp_path


def _ast(tree, *wheres, kind=None, json_answer=False):
    args = ['ast', str(tree)]
    for where in wheres:
        args += ['--where', where]
    if kind:
        args += ['--kind', kind]
    return _run_reveal_direct(*args, *(['--format', 'json'] if json_answer else []))


@pytest.mark.parametrize('query, kind', [
    ('complexity>abc', None), ('complexity>>3', None), ('complexity=abc', None), ('nesting_depth<x', None),
    ('lines=10..abc', None), ('callers>many', None), ('lines>=ten', 'function'), ('name>a', None),
])
def test_numeric_field_with_a_non_number_exits_2(tree, query, kind):
    result = _ast(tree, query, kind=kind)
    assert result.returncode == 2, (result.returncode, result.stdout[-300:], result.stderr[-300:])
    # The message names the filtered field as the scan records it: ``nesting_depth`` filters ``depth``.
    field = query.split('>')[0].split('<')[0].split('=')[0].removeprefix('nesting_')
    assert field in result.stderr and 'number' in result.stderr
    assert 'No matches found' not in result.stdout


@pytest.mark.parametrize('query', [
    'complexity>1', 'complexity>1.5', 'complexity=>1', 'complexity!=99', 'lines=1..50', 'nesting_depth<9',
    'callers>=0', 'name=f', 'name~=^m',
])
def test_numeric_and_non_numeric_controls_still_answer(tree, query):
    result = _ast(tree, query, json_answer=True)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['results'], query


def test_type_that_names_no_category_warns_with_the_categories_present(tree):
    result = _ast(tree, kind='functoin', json_answer=True)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data['results'] == []
    warning = next(w for w in data['meta']['warnings'] if w['type'] == 'unknown_type_value')
    assert "'functoin'" in warning['message']
    assert 'functions' in warning['message'] and 'classes' in warning['message']
    text = _ast(tree, kind='functoin|clas')
    assert "'functoin'" in text.stdout + text.stderr and "'clas'" in text.stdout + text.stderr


@pytest.mark.parametrize('wheres, kind', [((), 'function'), ((), 'class|method'), (('kind!=class',), None)])
def test_matching_type_has_no_type_warning(tree, wheres, kind):
    data = json.loads(_ast(tree, *wheres, kind=kind, json_answer=True).stdout)
    assert data['results']
    assert not [w for w in data['meta']['warnings'] if w['type'] == 'unknown_type_value']


@pytest.mark.parametrize('doubled, single', [('complexity==2', 'complexity=2'), ('name==f', 'name=f'),
                                             ('kind==function', 'kind=function')])
def test_double_equals_is_equality(tree, doubled, single):
    # '==' left its second '=' in the value, so it matched nothing (exit 0, no warning).
    def names(query):
        result = _ast(tree, query, json_answer=True)
        assert result.returncode == 0, result.stderr
        return sorted(r['name'] for r in json.loads(result.stdout)['results'])
    assert names(single) and names(doubled) == names(single)
