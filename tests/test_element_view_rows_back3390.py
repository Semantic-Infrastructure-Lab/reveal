"""BACK-3390 rows L25 and L5 (Scott 2026-12-30): one fact has one name in an element view's JSON.

- A row's ``kind`` is lower case, whatever view lists it: ``--inputs`` said ``input`` where ``--view exits`` said
  ``RETURN`` and ``--varflow``, ``--keys`` and ``--narrow`` said ``WRITE``, ``READ`` and ``NARROW``. Text keeps its capitals.
- What limits the answer is in ``meta.warnings``, as on every answer; the top-level ``warnings`` list repeated its sentences.
- The lines an answer or a frame of ``--cross-calls`` covers are ``line_start`` and ``line_end``, as on every other row;
  they were ``from_line`` and ``to_line``.

Checked on every element answer (``ELEMENT_REQUESTS`` is held to the handler table), not on the four that were wrong.
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct
from test_element_view_words_back3501 import ELEMENT_REQUESTS, SAVE, SOURCE, request_words
from test_element_views_back2627 import LANGUAGES, target

REQUESTS = {**{name: (element, controls) for name, (element, controls, _) in ELEMENT_REQUESTS.items()},
            'cross-calls': (SAVE, {'varflow': 'total', 'cross_calls': True})}


def _dicts(value):
    if isinstance(value, dict):
        yield value
        value = list(value.values())
    for item in value if isinstance(value, list) else ():
        yield from _dicts(item)


def _answer(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


@pytest.fixture
def source(tmp_path, monkeypatch):
    (tmp_path / 'store.py').write_text(SOURCE, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return 'store.py'


@pytest.mark.parametrize('name', sorted(REQUESTS))
def test_every_kind_is_lower_case(source, name):
    element, controls = REQUESTS[name]
    answer = _answer(source, element, *request_words(controls))
    assert answer['findings']
    kinds = {row['kind'] for row in _dicts(answer) if isinstance(row.get('kind'), str)}
    assert kinds == {kind.lower() for kind in kinds}


@pytest.mark.parametrize('name', sorted(REQUESTS))
def test_the_lines_covered_are_line_start_and_line_end(source, name):
    element, controls = REQUESTS[name]
    answer = _answer(source, element, *request_words(controls))
    assert not [row for row in _dicts(answer) if 'from_line' in row or 'to_line' in row]
    assert 1 <= answer['meta']['line_start'] <= answer['meta']['line_end'] <= len(SOURCE.splitlines())


@pytest.mark.parametrize('name', sorted(REQUESTS))
def test_warnings_are_in_meta_alone(source, name):
    element, controls = REQUESTS[name]
    answer = _answer(source, element, *request_words(controls))
    assert isinstance(answer['meta']['warnings'], list)
    assert 'warnings' not in answer


def test_a_warning_the_top_level_list_held_is_still_in_meta(source):
    """``--narrow`` on a variable with no annotation declines; the sentence was in both lists."""
    answer = _answer(source, SAVE, '--narrow', 'total')
    assert [entry['message'] for entry in answer['meta']['warnings']] == [
        "No annotation for 'total' — cannot narrow"]
    assert set(answer) == {'contract_version', 'type', 'source', 'source_type', 'meta', 'findings'}


@pytest.mark.parametrize('language', LANGUAGES)
def test_exits_and_variable_events_are_lower_case_in_every_language(language):
    path, element, _, variable, _ = target(language)
    path = (Path(__file__).resolve().parent.parent / path).as_posix()
    found = set()
    for words in ([element, '--view', 'exits'], [element, '--varflow', variable],
                  [element, '--varflow', variable, '--cross-calls']):
        found |= {row['kind'] for row in _dicts(_answer(path, *words)) if isinstance(row.get('kind'), str)}
    assert found == {kind.lower() for kind in found}
    assert 'write' in found, 'the probe reads events'


def test_sibling_the_text_answers_keep_their_capitals(source):
    text = {name: _run_reveal_direct(source, *words).stdout for name, words in {
        'exits': (SAVE, '--view', 'exits'), 'varflow': (SAVE, '--varflow', 'total'),
        'keys': (SAVE, '--keys', 'items')}.items()}
    assert 'RETURN' in text['exits'] and 'WRITE' in text['varflow'] and 'READ' in text['keys']
