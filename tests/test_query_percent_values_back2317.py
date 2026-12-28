"""Filter values are never percent-decoded, and a where term is one predicate (BACK-2945).

BACK-2317 added opt-in decoding for git URI values. Query strings are retired, so the option is gone: every
value is the text the user typed. ``parse_where_filters`` reads one predicate per term; ``parse_query_filters``
still splits its one string on ``&`` for the remaining string callers.
"""
import pytest

from reveal.utils.query_parser import parse_query_filters, parse_where_filters


def triples(filters):
    return [(q.field, q.op, q.value) for q in filters]


def test_query_string_values_stay_raw():
    query = 'message=a%26b%20c&name=%2Aworker%2A'
    assert triples(parse_query_filters(query)) == [('message', '=', 'a%26b%20c'), ('name', '=', '%2Aworker%2A')]


@pytest.mark.parametrize('term,expected', [
    ('message=a&b=c', ('message', '=', 'a&b=c')),
    ('message=hello%20world', ('message', '=', 'hello%20world')),
    ('message~=a&b', ('message', '~=', 'a&b')),
    ('name=*&*', ('name', '*', '*&*')),
    ('lines=2..5', ('lines', '..', '2..5')),
    ('!email', ('email', '!', '')),
])
def test_one_term_is_one_literal_predicate(term, expected):
    assert triples(parse_where_filters([term])) == [expected]


def test_repeated_terms_are_separate_predicates():
    assert triples(parse_where_filters(['lines>3', 'name~=x&y'])) == [('lines', '>', '3'), ('name', '~=', 'x&y')]


def test_blank_terms_are_skipped():
    assert parse_where_filters(['', '  ']) == []
