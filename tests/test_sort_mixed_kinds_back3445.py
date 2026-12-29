"""BACK-3445: a sort field that holds several kinds of value has one order, and a JSON key that holds a dot is a field.

markdown sorted 10, 9, 2 and ``high`` as text (high, 9, 2, 10) and said nothing; json left the array in source order. Both
now sort numbers as numbers, text after them and nulls last, in either direction, and one ``sort_mixed`` warning says that
the field mixes kinds; ``sort_failed`` says that the rows are in source order (BACK-3517). ``--where a.b=2`` and ``--sort a.b`` found no field in ``{"a.b": 2}``, and the message then offered
``a.b`` as a field to sort by.
"""
import json
from pathlib import PureWindowsPath

import pytest

from conftest import _run_reveal_direct as run
from reveal.adapters.registry import BUILTIN_SCHEMES, get_adapter_class

ABSENT = object()
SORT_CODES = ('sort_failed', 'sort_mixed', 'unknown_sort_field')


def _json(root, values):
    (root / 'rows.json').write_text(json.dumps([{'id': name, **({} if value is ABSENT else {'p': value})}
                                                for name, value in values.items()]), encoding='utf-8')
    return ['json', (root / 'rows.json').as_posix()], lambda doc: [row['id'] for row in doc['value']]


def _markdown(root, values):
    for name, value in values.items():
        front = '' if value is ABSENT else f'---\np: {json.dumps(value)}\n---\n'
        (root / f'{name}.md').write_text(front + '# T\n', encoding='utf-8')
    return ['markdown', root.as_posix()], lambda doc: [PureWindowsPath(row['path']).stem for row in doc['results']]


NOUNS = {'json': _json, 'markdown': _markdown}  # the nouns whose sort fields come from the data
DECLARED = {'ast'}  # its where fields are open, its sort fields hold one kind each


@pytest.fixture
def ordered(tmp_path):
    """``ordered(noun, values, sort)``: the rows' names in the order of the answer, and its sort warnings."""
    def ask(noun, values, sort):
        root = tmp_path / str(len(list(tmp_path.iterdir())))
        root.mkdir()
        argv, names = NOUNS[noun](root, values)
        result = run(*argv, f'--sort={sort}', '--format', 'json')
        assert result.returncode == 0, result.stderr
        doc = json.loads(result.stdout)
        return names(doc), [w['message'] for w in doc['meta']['warnings'] if w['type'] in SORT_CODES]
    return ask


def test_every_noun_with_open_fields_is_here():
    assert {scheme for scheme in BUILTIN_SCHEMES for spec in getattr(get_adapter_class(scheme), 'PARAM_SPECS', ())
            if spec.role == 'filter-expression' and spec.open_fields} == set(NOUNS) | DECLARED


MIXED = {'a': 'high', 'b': 10, 'c': None, 'd': 9, 'e': 'extra', 'f': 2, 'g': ABSENT, 'h': 2.5}


@pytest.mark.parametrize('noun', NOUNS)
@pytest.mark.parametrize('sort, names', [('p', 'fhdbea'), ('-p', 'bdhfae')])
def test_numbers_then_text_then_nulls_in_either_direction(ordered, noun, sort, names):
    order, warnings = ordered(noun, MIXED, sort)
    assert ''.join(order[:6]) == names and set(order[6:]) == {'c', 'g'}
    message, = warnings
    assert "'p'" in message and 'numbers' in message and 'text' in message


@pytest.mark.parametrize('noun', NOUNS)
@pytest.mark.parametrize('sort', ['p', '-p'])
@pytest.mark.parametrize('values, codes', [
    (MIXED, ['sort_mixed']), ({'a': 'x', 'b': 1}, ['sort_mixed']), ({'a': {'z': 1}, 'b': 2}, ['sort_mixed']),
    ({'a': {'z': 1}, 'b': 'x', 'c': None}, ['sort_mixed']), ({'a': {'z': 1}, 'b': {'y': 1}}, ['sort_failed']),
    ({'a': {'z': 1}, 'b': None, 'c': {'y': 1}}, ['sort_failed']), ({'a': 2, 'b': '1', 'c': None}, []), ({'a': 'x', 'b': 'y'}, [])])
def test_the_code_tells_a_sorted_list_from_one_in_source_order(tmp_path, noun, values, sort, codes):
    """One code named both, so a script could not tell whether the rows were sorted (ruled 2026-12-28, BACK-3517)."""
    argv, names = NOUNS[noun](tmp_path, values)
    doc = json.loads(run(*argv, f'--sort={sort}', '--format', 'json').stdout)
    assert [w['type'] for w in doc['meta']['warnings']] == codes
    if codes == ['sort_failed']:
        assert names(doc) == list(values)


@pytest.mark.parametrize('noun', NOUNS)
def test_a_quoted_number_beside_numbers_is_a_number(ordered, noun):
    """As ``p>=9`` reads it, so nothing is mixed. An integer above 2**53 keeps its place."""
    assert ordered(noun, {'a': 10, 'b': '9', 'c': 2, 'd': '1.5'}, 'p') == (['d', 'c', 'b', 'a'], [])
    big = 2 ** 53
    assert ordered(noun, {'a': big + 1, 'b': str(big), 'c': big + 2, 'd': 1}, 'p') == (['d', 'b', 'a', 'c'], [])


@pytest.mark.parametrize('noun', NOUNS)
def test_the_word_nan_is_text(ordered, noun):
    order, warnings = ordered(noun, {'a': 3, 'b': 'nan', 'c': 1, 'd': 2}, 'p')
    assert order == ['c', 'd', 'a', 'b'] and len(warnings) == 1


@pytest.mark.parametrize('noun', NOUNS)
@pytest.mark.parametrize('values, up, down', [
    ({'a': 10, 'b': None, 'c': 9, 'd': 2}, 'dcab', 'acdb'), ({'a': 'x', 'b': 'Y', 'c': '10', 'd': '9'}, 'cdba', 'abdc'),
    ({'a': True, 'b': False, 'c': None}, 'bac', 'abc')])
def test_a_field_of_one_kind_is_sorted_as_before(ordered, noun, values, up, down):
    assert ordered(noun, values, 'p') == (list(up), []) and ordered(noun, values, '-p') == (list(down), [])


def test_a_quoted_date_beside_a_yaml_date_is_a_date(tmp_path):
    for name, text in (('a', '2026-03-01'), ('b', '"2026-01-01"'), ('c', '2026-02-01 10:00:00')):
        (tmp_path / f'{name}.md').write_text(f'---\np: {text}\n---\n', encoding='utf-8')
    result = run('markdown', tmp_path.as_posix(), '--sort', 'p', '--format', 'json')
    doc = json.loads(result.stdout)
    assert [PureWindowsPath(row['path']).stem for row in doc['results']] == ['b', 'c', 'a'] and doc['meta']['warnings'] == []


@pytest.mark.parametrize('noun', NOUNS)
def test_values_with_no_order_stay_in_source_order_and_are_named(ordered, noun):
    """A mapping has no order: markdown sorted the text of it and said nothing."""
    order, (message,) = ordered(noun, {'a': {'z': 1}, 'b': {'y': 1}}, 'p')
    assert order == ['a', 'b'] and "Not sorted by 'p'" in message
    order, (message,) = ordered(noun, {'a': {'z': 1}, 'b': 'x', 'c': {'y': 1}, 'd': 3, 'e': None}, '-p')
    assert order == ['d', 'b', 'a', 'c', 'e'] and 'no order' in message


@pytest.mark.parametrize('noun', NOUNS)
def test_the_text_answer_says_it_once(tmp_path, noun):
    argv, _ = NOUNS[noun](tmp_path, {'a': 1, 'b': 'x'})
    result = run(*argv, '--sort', 'p')
    assert result.returncode == 0 and (result.stdout + result.stderr).count("'p' holds") == 1


@pytest.mark.parametrize('transport', ['api', 'mcp'])
def test_api_and_mcp_sort_as_the_cli_does(tmp_path, transport):
    argv, names = _json(tmp_path, MIXED)
    if transport == 'api':
        from reveal import api
        doc = api.query(f'json://{argv[1]}', sort='-p')
    else:
        pytest.importorskip('mcp')
        from reveal.mcp_server import reveal_run
        doc = json.loads(reveal_run([*argv, '--sort=-p', '--format', 'json']))
    assert ''.join(names(doc)) == 'bdhfaecg' and [w['type'] for w in doc['meta']['warnings']] == ['sort_mixed']


# --- a JSON key that holds a dot ------------------------------------------------------------------------------------

@pytest.fixture
def dotted(tmp_path):
    def ask(rows, *flags):
        (tmp_path / 'dot.json').write_text(json.dumps(rows), encoding='utf-8')
        result = run('json', (tmp_path / 'dot.json').as_posix(), *flags, '--format', 'json')
        assert result.returncode == 0, result.stderr
        doc = json.loads(result.stdout)
        return [rows.index(row) for row in doc['value']], [w['type'] for w in doc['meta']['warnings']]
    return ask


@pytest.mark.parametrize('field, rows', [
    ('a.b', [{'a.b': 1}, {'a.b': 2}, {'a.b': 3}]),
    ('u.a.b', [{'u': {'a.b': 1}}, {'u': {'a.b': 2}}, {'u': {'a.b': 3}}]),
    ('a.b.c', [{'a.b': {'c': 1}}, {'a.b': {'c': 2}}, {'a.b': {'c': 3}, 'a': {}}]),
    ('a.b', [{'a': {'b': 1}}, {'a': {'b': 2}}, {'a': {'b': 3}}]),  # a path, as before
    ('a.b', [{'a': {'b': 1}}, {'a.b': 2, 'a': {'b': 9}}, {'a.b': 3}])])  # both: the key itself
def test_a_key_that_holds_a_dot_is_filtered_and_sorted(dotted, field, rows):
    assert dotted(rows, '--where', f'{field}=2') == ([1], [])
    assert dotted(rows, '--where', f'{field}!=2') == ([0, 2], [])
    assert dotted(rows, f'--sort=-{field}') == ([2, 1, 0], [])


def test_a_dotted_field_that_nothing_has_is_still_named(dotted):
    rows = [{'a.b': 1}, {'a': {'c': None}}]
    assert dotted(rows, '--where', 'a.d=2') == ([], ['unknown_filter_field'])
    assert dotted(rows, '--sort', 'a.b.c') == ([0, 1], ['unknown_sort_field'])
    assert dotted(rows, '--where', 'a.c=null') == ([0, 1], [])
