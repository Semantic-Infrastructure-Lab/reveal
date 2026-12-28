"""A ``--where`` term splits at its first operator (BACK-3009).

The parser used to try the operators in a fixed order (``>=``, ``<=``, ``!=``, ``~=``, ``!~``, then ``>``, ``<``,
``=``) and split at whichever it found anywhere in the term, so ``n=a>b`` read field ``n=a``, operator ``>``, and json
answered ``[]`` with a "field never appears" warning. A field name holds no operator; since BACK-2945 the value is the
literal text after the operator, so the first operator in the text is the one the user meant. The reversed spellings
``=>``/``=<`` (and ``=>=``/``=<=``) still mean ``>=``/``<=``, and ``message!~=x`` is still refused (BACK-2746).
"""
import json

import pytest

from conftest import _run_reveal_direct as run
from reveal.utils.query_parser import ParamValueError, parse_where_filters


def parsed(term):
    [only] = parse_where_filters([term], record=False)
    return only.field, only.op, only.value


@pytest.mark.parametrize('term, expected', [
    ('n=a>b', ('n', '=', 'a>b')),
    ('title=A < B', ('title', '=', 'A < B')),
    ('expr=a<=b', ('expr', '=', 'a<=b')),
    ('n=x!~y', ('n', '=', 'x!~y')),
    ('url~=a>=b', ('url', '~=', 'a>=b')),
    ('a!=b=c', ('a', '!=', 'b=c')),
    ('name~=x=y', ('name', '~=', 'x=y')),
])
def test_the_first_operator_in_the_text_splits_the_term(term, expected):
    assert parsed(term) == expected


@pytest.mark.parametrize('term, expected', [
    ('size>=10', ('size', '>=', '10')),
    ('size<3', ('size', '<', '3')),
    ('size=>5', ('size', '>=', '5')),
    ('size=<5', ('size', '<=', '5')),
    ('size=>=5', ('size', '>=', '5')),
    ('size=<=5', ('size', '<=', '5')),
    ('name==x', ('name', '=', 'x')),
    ('name!==x', ('name', '!=', '=x')),
    ('message!~feature', ('message', '!~', 'feature')),
])
def test_controls_keep_their_reading(term, expected):
    assert parsed(term) == expected


@pytest.mark.parametrize('term', ['message!~=feature', 'n!>3'])
def test_a_field_ending_in_bang_is_still_refused(term):
    with pytest.raises(ParamValueError):
        parse_where_filters([term], record=False)


@pytest.mark.parametrize('term, rows', [
    ('n=a>b', [{'n': 'a>b', 't': 'A < B'}]),
    ('t=A < B', [{'n': 'a>b', 't': 'A < B'}]),
])
def test_json_answers_a_value_holding_an_operator(tmp_path, term, rows):
    target = tmp_path / 'rows.json'
    target.write_text(json.dumps([{'n': 'a>b', 't': 'A < B'}, {'n': 'x', 't': 'y'}]), encoding='utf-8')
    result = run('json', str(target), '--where', term, '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['value'] == rows
