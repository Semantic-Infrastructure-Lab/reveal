"""A JSON value's type is one JSON Schema word in every json answer (BACK-3497, BACK-3543 point 9).

``value_type`` was a sentence (``Object[2 keys]``) and a scalar's was Python's name for it (``str``). The words are the
seven of JSON Schema; the sentence is ``value_summary``.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.adapters.json import JsonAdapter

WORDS = {'object', 'array', 'string', 'integer', 'number', 'boolean', 'null'}
# key: (the value as the file spells it, its word, its summary)
CASES = {
    'object': ('{"a": 1, "b": "x"}', 'object', 'Object[2 keys]'),
    'empty_object': ('{}', 'object', 'Object[0 keys]'),
    'array': ('["a", "b"]', 'array', 'Array[string]'),
    'mixed_array': ('[1, "a", {"k": 1}]', 'array', 'Array[mixed: Object[1 keys], integer, string]'),
    'nested_array': ('[[1], [2]]', 'array', 'Array[Array[integer]]'),
    'empty_array': ('[]', 'array', 'Array[empty]'),
    'text': ('"hi"', 'string', 'string'),
    'digits_in_text': ('"3"', 'string', 'string'),
    'integer': ('3', 'integer', 'integer'),
    'big_integer': ('1' + '0' * 30, 'integer', 'integer'),
    'fraction': ('1.5', 'number', 'number'),
    'whole_fraction': ('1.0', 'number', 'number'),    # written with a fraction: the word follows the file, not the value
    'exponent': ('1e3', 'number', 'number'),
    'true': ('true', 'boolean', 'boolean'),           # a Python bool is an int
    'false': ('false', 'boolean', 'boolean'),
    'nothing': ('null', 'null', 'null'),
}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    body = ', '.join(f'"{key}": {text}' for key, (text, _, _) in CASES.items())
    (tmp_path / 'v.json').write_text('{%s}' % body, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _answer(*argv):
    run = _run_reveal_direct('json', *argv, '--format', 'json')
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


@pytest.mark.parametrize('key', CASES)
def test_every_view_names_the_type_with_the_same_word(folder, key):
    _, word, summary = CASES[key]
    views = ['value', 'type'] + (['length'] if word in ('object', 'array', 'string') else [])
    answers = {view: _answer(f'v.json/{key}', '--view', view) for view in views}
    assert {view: doc['value_type'] for view, doc in answers.items()} == dict.fromkeys(views, word)
    assert {view: doc['value_summary'] for view, doc in answers.items()} == dict.fromkeys(views, summary)


@pytest.mark.parametrize('key', CASES)
def test_the_python_element_and_metadata_use_the_same_word(folder, key):
    text, word, _ = CASES[key]
    assert JsonAdapter('v.json').get_element(key)['type'] == word
    (folder / 'root.json').write_text(text, encoding='utf-8')
    assert JsonAdapter('root.json').get_metadata()['root_type'] == word


def _leaves(schema):
    if isinstance(schema, dict):
        for item in schema.values():
            yield from _leaves(item)
    elif isinstance(schema, list):
        for item in schema:
            yield from _leaves(item)
    else:
        yield schema


def test_the_schema_view_uses_the_same_words(folder):
    schema = _answer('v.json', '--view', 'schema')['schema']
    assert {key: schema[key] for key in CASES if CASES[key][1] not in ('object', 'array')} == {
        key: word for key, (_, word, _) in CASES.items() if word not in ('object', 'array')}
    assert schema['object'] == {'a': 'integer', 'b': 'string'}
    assert (schema['array'], schema['nested_array'], schema['empty_array']) == (
        'array[string]', 'array[array[integer]]', 'array[empty]')
    assert schema['mixed_array'] == ['integer']
    words = {word for leaf in _leaves(schema) for word in leaf.replace(']', '').split('[')}
    assert words <= WORDS | {'empty'}


def test_the_schema_page_lists_the_words():
    pages = {entry['type']: entry['schema']['properties'] for entry in JsonAdapter.get_schema()['output_types']}
    for kind in ('json_value', 'json_type', 'json_length'):
        assert set(pages[kind]['value_type'].get('enum', ())) == WORDS, kind
        assert pages[kind]['value_summary']['type'] == 'string', kind


def test_the_api_answers_the_same_words(folder):
    doc = api.query('json', 'v.json/object', view='type')
    assert (doc['value_type'], doc['value_summary']) == ('object', 'Object[2 keys]')


@pytest.mark.parametrize('key,line', [('object', 'Type: Object[2 keys]'), ('empty_array', 'Type: Array[empty]')])
def test_the_text_still_describes_a_container(folder, key, line):
    """Control: the text prints the sentence, as it did."""
    for view in ('value', 'type', 'length'):
        assert line in _run_reveal_direct('json', f'v.json/{key}', '--view', view).stdout.splitlines()


@pytest.mark.parametrize('key,container,length', [('object', True, 2), ('array', True, 2), ('text', False, 2), ('true', False, None)])
def test_the_other_facts_of_a_type_answer_do_not_move(folder, key, container, length):
    """Control: no word is involved in these."""
    doc = _answer(f'v.json/{key}', '--view', 'type')
    assert (doc['type'], doc['is_container'], doc['length']) == ('json_type', container, length)
