"""A noun whose text groups one JSON list says how (``text_layout``); the router cuts the groups, not the answer (BACK-3496)."""
from argparse import Namespace

import pytest

from reveal.adapters.base import ResourceAdapter
from reveal.cli.routing.uri import _bound_text_view


class Grouped(ResourceAdapter):
    def get_structure(self, **kwargs):
        return {}

    @staticmethod
    def get_help():
        return {}

    @staticmethod
    def get_schema():
        return {}

    def text_layout(self, result):
        return {**result, 'odd': {'rows': [n for n in result['rows'] if n % 2]},
                'even': {'rows': [n for n in result['rows'] if not n % 2]}}

    def text_row_caps(self, result):
        return {'odd.rows': 3, 'even.rows': 3}


class Plain(Grouped):
    text_layout = ResourceAdapter.text_layout

    def text_row_caps(self, result):
        return {'rows': 3}


def view_of(adapter, max_items=None):
    answer = {'rows': list(range(10)), 'meta': {'warnings': []}}
    view = _bound_text_view(print, adapter, Namespace(max_items=max_items, all=False)).text_view(answer)
    assert answer == {'rows': list(range(10)), 'meta': {'warnings': []}}  # what JSON prints
    return view


@pytest.mark.parametrize('max_items, shown', [(None, 3), (2, 2)])
def test_each_group_is_cut_and_named(max_items, shown):
    view = view_of(Grouped(), max_items)
    assert view['odd']['rows'] == [1, 3, 5][:shown] and view['even']['rows'] == [0, 2, 4][:shown]
    assert [(w['field'], w['shown'], w['total']) for w in view['meta']['warnings']] == [('odd.rows', shown, 5), ('even.rows', shown, 5)]


def test_a_noun_with_no_layout_is_cut_as_it_is():
    view = view_of(Plain())
    assert view['rows'] == [0, 1, 2] and [w['field'] for w in view['meta']['warnings']] == ['rows']
