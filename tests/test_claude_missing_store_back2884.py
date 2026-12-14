"""A Claude session store that does not exist is a bad request naming the path (BACK-2884).

A raw ``[Errno 2]`` with exit 3 told a user without Claude Code nothing they could act on, and the
MCP route showed only "Internal error". A store that exists but cannot be read stays a failed
analysis (exit 3, ``test_claude_catalog_evidence_back2617``): only absence is the request's fault.
"""
import json

import pytest

from conftest import _run_reveal_direct
from failed_answers import refused_query
from reveal.adapters.claude.adapter import ClaudeAdapter
from reveal.api import query
from reveal.errors import RequestValidationError


@pytest.fixture
def missing_store(tmp_path, monkeypatch):
    store = tmp_path / 'no-claude' / 'projects'
    monkeypatch.setattr(ClaudeAdapter, 'CONVERSATION_BASE', store)
    return store


def _assert_refused_with_its_path(document, missing_store):
    assert str(missing_store).replace('\\', '/') in document['error']
    assert 'Errno' not in document['error']
    assert document['error'].startswith('No Claude Code session data')
    assert document['meta']['errors'][0]['code'] == 'invalid_request'


@pytest.mark.parametrize('resource', ['sessions', 'files//home/user/proj/auth.py'])
def test_missing_store_is_refused_with_its_path(missing_store, resource):
    _assert_refused_with_its_path(refused_query('claude://' + resource), missing_store)


def test_a_search_of_a_missing_store_is_refused_with_its_path(missing_store):
    with pytest.raises(RequestValidationError) as raised:
        query('claude://sessions', match='auth')
    run = _run_reveal_direct('claude', 'sessions', '--match', 'auth', '--format', 'json')
    assert run.returncode == 2, run.stderr
    document = json.loads(run.stdout)
    assert document['error'] == str(raised.value)
    _assert_refused_with_its_path(document, missing_store)


@pytest.mark.until_cut
def test_a_legacy_search_of_a_missing_store_is_refused_with_its_path(missing_store):
    _assert_refused_with_its_path(refused_query('claude://sessions?search=auth'), missing_store)


def test_empty_store_is_still_a_complete_empty_answer(tmp_path, monkeypatch):
    store = tmp_path / 'projects'
    store.mkdir()
    monkeypatch.setattr(ClaudeAdapter, 'CONVERSATION_BASE', store)
    answer = query('claude://sessions')
    assert answer['session_count'] == 0 and not answer.get('error')
