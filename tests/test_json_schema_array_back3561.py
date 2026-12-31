"""``json --view schema``: an array's schema is a JSON list, which no object's schema can equal (BACK-3561).

An array's schema was an object with the key ``array``, so ``{"array": 3}`` and ``[1, "a"]`` both answered
``{"array": "integer"}`` and a program could not tell which one it had. An array of one plain type stays ``array[integer]``.
"""
import json

import pytest

from conftest import _run_reveal_direct as run
from reveal import api

# What the file holds, and its schema.
CASES = {
    'mixed array': ([1, 'a'], ['integer']),
    'object with a key named array': ({'array': 3}, {'array': 'integer'}),
    'array of objects': ([{'q': 1}, {'q': 2}], [{'q': 'integer'}]),
    'object that holds an object under array': ({'array': {'q': 2}}, {'array': {'q': 'integer'}}),
    'array of unlike objects': ([{'q': 1}, {'r': 'x'}], [{'q': 'integer'}]),    # the first item's schema
    'array of arrays of objects': ([[{'q': 1}], [{'q': 2}]], [[{'q': 'integer'}]]),
    'array of objects that hold an array': ([{'q': [{'r': None}]}], [{'q': [{'r': 'null'}]}]),
    'array in an object': ({'rows': [{'q': 1.5}]}, {'rows': [{'q': 'number'}]}),
}
PLAIN = {
    'one plain type': ([1, 2], 'array[integer]'),
    'arrays of one plain type': ([[1], [2]], 'array[array[integer]]'),
    'empty array': ([], 'array[empty]'),
    'a type past the third item': ([1, 2, 3, 'x'], 'array[integer]'),    # three items are read
    'empty object': ({}, {}),
    'a plain value': (True, 'boolean'),
}


@pytest.fixture
def ask(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def asked(value, *options):
        (tmp_path / 'v.json').write_text(json.dumps(value), encoding='utf-8')
        return run('json', 'v.json', '--view', 'schema', *options)
    return asked


@pytest.mark.parametrize('case', CASES)
def test_the_schema_tells_an_array_from_an_object(ask, case):
    value, schema = CASES[case]
    result = ask(value, '--format', 'json')
    assert (result.returncode, json.loads(result.stdout)['schema']) == (0, schema)
    assert api.query('json', 'v.json', view='schema')['schema'] == schema


@pytest.mark.parametrize('case', CASES)
def test_the_text_prints_the_same_schema(ask, case):
    value, schema = CASES[case]
    assert json.loads(ask(value).stdout.split('Schema:\n', 1)[1]) == schema


@pytest.mark.parametrize('case', PLAIN)
def test_a_schema_that_was_plain_to_read_does_not_move(ask, case):
    """Control: a word says it is an array here, and no object's schema is a word."""
    value, schema = PLAIN[case]
    assert json.loads(ask(value, '--format', 'json').stdout)['schema'] == schema


@pytest.mark.parametrize('path,view,sentence', [
    ('v.json/n', 'length', 'Cannot get length of integer'), ('v.json/n', 'keys', 'Cannot get keys from integer'),
    ('v.json/x', 'length', 'Cannot get length of number'), ('v.json/s', 'keys', 'Cannot get keys from string'),
    ('v.json/b', 'length', 'Cannot get length of boolean'), ('v.json/z', 'length', 'Cannot get length of null'),
    ('v.json/n/x', 'value', 'Cannot navigate into integer'), ('v.json/z/0', 'value', 'Cannot navigate into null')])
def test_a_refusal_names_the_type_with_the_word_of_value_type(ask, path, view, sentence):
    ask({'n': 1, 'x': 1.5, 's': 'text', 'b': True, 'z': None})
    result = run('json', path, '--view', view, '--format', 'json')
    document = json.loads(result.stdout)
    assert (result.returncode, document['error']) == (2, sentence)
    assert [entry['code'] for entry in document['meta']['errors']] == ['invalid_request']


@pytest.mark.parametrize('view,answer', [('keys', ('count', 2)), ('length', ('length', 2)), ('type', ('value_type', 'array'))])
def test_the_views_of_an_array_still_answer(ask, view, answer):
    """Control beside the refusals."""
    ask([1, 'a'])
    result = run('json', 'v.json', '--view', view, '--format', 'json')
    assert (result.returncode, json.loads(result.stdout)[answer[0]]) == (0, answer[1])
