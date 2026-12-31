"""BACK-3455: the view of a session address is its parsed sub-path, never a word found anywhere in the address.
``claude thinking-whale-0101 --view tokens`` answered the thinking blocks, exit 0 and no warning, because the view was
chosen by ``'/thinking' in 'session/thinking-whale-0101/tokens'``; a name starting ``chain`` exited 3.

Each expected ``type`` is written here. Comparing two addresses of one session cannot find this: both were wrong.
"""
import json

import pytest

from claude_session_fixture import build_claude_home
from conftest import _run_reveal_direct
from reveal.adapters.claude.resources import RESOURCE_VIEWS, SESSION_VIEW_NAMES
from reveal.api import query
from reveal.cli.routing.declared import declared_adapter_class

TYPES = {
    'overview': 'claude_session_overview', 'messages': 'claude_messages', 'prompts': 'claude_user_prompts',
    'thinking': 'claude_thinking', 'tools': 'claude_tool_summary', 'files': 'claude_files',
    'workflow': 'claude_workflow', 'agents': 'claude_session_agents', 'context': 'claude_context',
    'timeline': 'claude_timeline', 'errors': 'claude_errors', 'tokens': 'claude_token_breakdown',
    'digest': 'claude_digest', 'exchanges': 'claude_exchanges', 'message': 'claude_message_range',
    'search': 'claude_search_results', 'chain': 'claude_chain',
}
# Every word that is a view of a path or of --view, as the start of a session's name.
WORDS = sorted({*SESSION_VIEW_NAMES, *(word for word, _ in RESOURCE_VIEWS)})
PATH_VIEWS = {**{view: kind for view, kind in TYPES.items() if view not in ('overview', 'search')},
              'summary': 'claude_analytics', 'message/0': 'claude_message'}


def named(word):
    return f'{word}-whale-0101'


@pytest.fixture
def claude(tmp_path, monkeypatch):
    adapter = declared_adapter_class('claude')
    home = build_claude_home(tmp_path / 'claude-home', (*map(named, WORDS), *WORDS))
    monkeypatch.setattr(adapter, 'CLAUDE_HOME', home)
    monkeypatch.setattr(adapter, 'CONVERSATION_BASE', home / 'projects')
    monkeypatch.setattr(adapter, 'SESSIONS_DIR', None)
    monkeypatch.chdir(tmp_path)


def cli(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    assert run.returncode == 0, (argv, run.stderr)
    return json.loads(run.stdout)


def term(view):
    return {'match': 'validate_token'} if view == 'search' else {}


def flags(view):
    return [word for key, value in term(view).items() for word in (f'--{key}', value)]


def test_the_expected_types_cover_every_view():
    assert set(TYPES) == set(SESSION_VIEW_NAMES)


@pytest.mark.parametrize('word', WORDS)
def test_the_command_answers_the_view_asked_for(claude, word):
    asked = {view: cli('claude', named(word), '--view', view, *flags(view))['type'] for view in TYPES}
    assert asked == TYPES


@pytest.mark.parametrize('word', WORDS)
def test_the_api_answers_the_view_asked_for(claude, word):
    asked = {view: query(f'claude://session/{named(word)}', view=view, **term(view))['type'] for view in TYPES}
    assert asked == TYPES


@pytest.mark.parametrize('word', WORDS)
def test_the_path_answers_its_view_and_the_bare_address_the_overview(claude, word):
    for name in (named(word), word):  # a session may be called just `tokens`
        base = f'claude://session/{name}'
        assert cli(base)['type'] == 'claude_session_overview'
        assert {view: cli(f'{base}/{view}')['type'] for view in PATH_VIEWS} == PATH_VIEWS


@pytest.mark.parametrize('name', ['workflow', 'messages', 'errors'])
def test_match_on_a_session_called_as_a_view_searches_the_session(claude, name):
    assert cli(f'claude://session/{name}', '--match', 'validate_token')['type'] == 'claude_search_results'


def test_sibling_a_plain_name_answers_every_view(claude):
    base = 'claude://session/infernal-earth-0118'
    assert {view: cli(base, '--view', view, *flags(view))['type'] for view in TYPES} == TYPES
    assert {view: cli(f'{base}/{view}')['type'] for view in PATH_VIEWS} == PATH_VIEWS
