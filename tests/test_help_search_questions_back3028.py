"""BACK-3028: ``reveal help://search --match TEXT`` finds the page for a question asked in the reader's own words.

It required every word, filler included, as a substring, and tested guides one line at a time, so 'find the direct
callers of load in src' found nothing. The questions below are a fixed set of outside-user tasks, written before any
of them was mapped to a reveal command (the first-call study's question set); each names the page that answers it.
Done when each finds its page in the top 3 and a nonsense query finds nothing. One question is a recorded miss."""

import json
import re

import pytest

from conftest import _run_reveal_direct
from reveal.adapters import help_search
from reveal.adapters.help import HelpAdapter

QUESTIONS = [
    ('Give a compact project map of src with drill-down suggestions.', {'overview'}),
    ('Find the direct callers of load in src.', {'calls'}),
    ('Show the direct callees of serve in src.', {'calls'}),
    ('Find which source files import src/storage.py.', {'imports'}),
    ('Find documents under docs that link to docs/guide.md.', {'markdown'}),
    ('Show the inputs, outputs and effects of serve in src/app.py.', {'nav'}),
    ('Show the classified external effects of load in src/storage.py.', {'nav'}),
    ('Show the explicit exits of serve in src/app.py.', {'nav'}),
    ('List functions under src ordered by descending complexity, with at most two results.', {'ast'}),
    ('Show per-file metrics for src.', {'metrics'}),
    ('Check src/duplicate.py for duplicate-function findings.', {'duplicates'}),
    ('Map environment-variable access in src.', {'surface'}),
    ('List abstract interfaces declared under src.', {'contracts'}),
    ('Compare the structural changes from before.py to after.py.', {'diff'}),
    ('Read the service.mode value from data/config.json.', {'json'}),
]
# "branch structure" is in the nav guide's long overview section only; a shorter page about structure wins.
MISSES = [('Show the branch structure of serve in src/app.py.', {'nav'})]


def _pages(question, top=3):
    hits = HelpAdapter('help://search')._search_help(question, top)['hits']
    return [hit.get('scheme') or hit.get('topic') or hit.get('task') for hit in hits]


@pytest.mark.parametrize('question, answers', QUESTIONS)
def test_a_plain_question_finds_its_page_in_the_top_three(question, answers):
    assert set(_pages(question)) & answers, _pages(question)


@pytest.mark.parametrize('question, answers', MISSES)
@pytest.mark.xfail(strict=True, reason='recorded miss: the answer sits in a long section a shorter page outranks')
def test_recorded_miss(question, answers):
    assert set(_pages(question)) & answers


@pytest.mark.parametrize('nonsense', ['zxqv blorf', 'purple elephant dance', 'the of and a'])
def test_a_query_with_no_meaningful_word_matches_nothing(nonsense):
    assert _pages(nonsense, 0) == []


@pytest.mark.parametrize('name', ['calls', 'imports', 'nav', 'json'])
def test_an_exact_page_name_still_ranks_first(name):
    assert _pages(name)[0] == name


def test_stems_drop_filler_and_endings():
    assert help_search.stems('Who calls a function? Find the callers and callees') == ['call', 'function']
    assert help_search.stems('the of and a') == []


@pytest.mark.parametrize('word, page', [('ci', 'ci'), ('go', None), ('db', None), ('js', None)])
def test_a_two_letter_word_is_searched(word, page):
    # BACK-3308: words under three letters were dropped, so 'ci' found nothing though help://ci exists and
    # 0.136.0 found it; short language and tool names (go, db, js) went the same way.
    pages = _pages(word, 0)
    assert pages, f'{word!r} found nothing'
    if page:
        assert pages[0] == page, pages


def test_a_two_letter_word_matches_whole_words_only():
    unit = help_search.Unit(hit={'command': 'x'}, name='x', body='a good gopher got going')
    assert help_search.rank([unit], 'go') == []
    assert help_search.stems('use go or a db') == ['go', 'db']


def test_the_option_text_states_the_rule_the_search_applies():
    # It said "a hit holds every word", which BACK-3028 replaced with half of the question's weight.
    from reveal.adapters import help as help_module
    assert 'holds every word' not in help_module._SEARCH_MATCH.description
    assert 'half' in help_module._SEARCH_MATCH.description


def test_a_path_extension_is_not_a_query_word():
    assert help_search.stems('effects of load in src/storage.py') == ['effect', 'load', 'src', 'storage']


@pytest.mark.parametrize('query, held', [('.js', 'js'), ('.go', 'go'), ('c', 'c'), ('R', 'r'), ('C++', 'c'), ('the .py', 'py'), ('.js .ts', 'js'),
                                         ('up', 'up'), ('ci', 'ci')])
def test_a_query_of_small_words_only_is_searched_as_typed(query, held):
    # BACK-3308: a single letter (the languages C and R) and a two-letter extension weigh nothing beside other words,
    # but as the whole query they were dropped too, and the answer was "No matches" with nothing said.
    run = _run_reveal_direct('help', '--match', query, '--limit', '0', '--format', 'json')
    answer = json.loads(run.stdout)
    assert run.returncode == 0 and answer['count'] > 0, f'{query!r} found nothing'
    assert any(re.search(rf'\b{held}\b', hit['snippet'].lower()) for hit in answer['hits'])


@pytest.mark.parametrize('question, without', [
    ('tell us which files changed', 'tell which files changed'),
    ('look up the callers', 'look the callers'),
    ('compare main vs feature', 'compare main feature'),
])
def test_a_two_letter_filler_word_weighs_nothing_in_a_question(question, without):
    # Kept as a name (BACK-3308), "us" is rare in the help and outweighed the words that say what is asked.
    assert _pages(question, 0) == _pages(without, 0) != []
