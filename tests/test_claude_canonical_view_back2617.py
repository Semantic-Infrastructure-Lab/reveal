"""Canonical view selects existing session readers without changing populations."""
import json

import pytest

from conftest import _run_reveal_in
from conftest import without_retirement_notes
from reveal.api import query as _api_query


def query(*args, **kwargs):
    """api.query without its retirement notes: legacy and canonical spellings answer alike (BACK-2654)."""
    return without_retirement_notes(_api_query(*args, **kwargs))
from reveal.errors import RequestValidationError
from test_claude_source_evidence_back2617 import transcript
from test_claude_workspace_lists_back2617 import workspace_home


@pytest.mark.parametrize('view', ['overview', 'messages', 'prompts', 'thinking', 'tools', 'files',
                                 'workflow', 'agents', 'context', 'timeline', 'errors', 'tokens',
                                 'digest', 'exchanges', 'message', 'chain'])
def test_view_matches_existing_resource_reader(transcript, workspace_home, view):
    suffix = '' if view == 'overview' else '/' + view
    canonical = query('claude://session/my-session', view=view)
    original = query('claude://session/my-session' + suffix)
    assert canonical == original
    result = _run_reveal_in(transcript.parent, 'claude', 'session/my-session', '--view', view, '--format', 'json')
    assert result.returncode == 0
    assert json.loads(result.stdout)['type'] == canonical['type']


def test_search_view_uses_existing_content_search_and_match(transcript):
    answer = query('claude://session/my-session', view='search', match='auth')
    # The answer, established by running it (the legacy comparison below was the only check on it): the session-wide
    # content search, which --match on the session overview also answers.
    assert answer['type'] == 'claude_search_results' and answer['term'] == ['auth']
    assert answer['match_count'] == 5
    assert [match['message_index'] for match in answer['matches']] == [0, 1, 3, 5, 5]
    assert answer == query('claude://session/my-session', match='auth')
    with pytest.raises(RequestValidationError, match='view=search needs a term'):  # no term: BACK-2736
        query('claude://session/my-session', view='search')


@pytest.mark.until_cut
def test_legacy_search_word_is_the_search_view(transcript):
    assert query('claude://session/my-session', view='search', match='auth') == query(
        'claude://session/my-session', search='auth')


@pytest.mark.parametrize('resource,kwargs', [
    ('info', {'view': 'messages'}),
    ('session/my-session', {'view': 'invented'}),
    ('session/my-session/messages', {'view': 'tools'}),
    ('session/my-session/unknown', {'view': 'messages'}),
    pytest.param('session/my-session?tokens', {'view': 'messages'}, marks=pytest.mark.until_cut),
])
def test_view_rejects_conflicting_or_unsupported_scope(transcript, resource, kwargs):
    with pytest.raises(RequestValidationError):
        query('claude://' + resource, **kwargs)


def test_view_naming_the_sub_resource_is_that_resource(transcript):
    assert query('claude://session/my-session/messages', view='messages')['type'] == 'claude_messages'


@pytest.mark.until_cut
def test_view_presence_overrides_and_original_validation(transcript):
    assert query('claude://session/my-session?view=messages', view=None)['type'] == 'claude_session_overview'
    with pytest.raises(RequestValidationError):
        query('claude://session/my-session?view=invented', view='messages')


@pytest.mark.parametrize('view,term', [('messages', 'Fixed'), ('errors', 'failed')])
def test_view_and_match_compose_at_existing_population(transcript, view, term):
    canonical = query('claude://session/my-session', view=view, match=term)
    original = query('claude://session/my-session/' + view, match=term)
    assert canonical == original


@pytest.mark.mcp
@pytest.mark.component
@pytest.mark.parametrize('tool,request_args', [
    ('reveal_run', {'args': ['claude', 'session/my-session', '--view', 'messages', '--format', 'json',
                             '--provenance']}),
    pytest.param('reveal_query', {'uri': 'claude://session/my-session?view=messages', 'provenance': True},
                 marks=pytest.mark.until_cut),
], ids=['reveal_run', 'reveal_query'])
def test_sdk_view_preserves_partial_failed_and_fresh_sources(transcript, monkeypatch, tool, request_args):
    from test_mcp_expected_errors_back1992 import _run, _text
    monkeypatch.setenv('REVEAL_CLAUDE_DIR', str(transcript.parent.parent))
    original = transcript.read_bytes()
    transcript.write_bytes(original + b'{"broken\n')
    async def scenario(session):
        partial = await session.call_tool(tool, request_args)
        assert not partial.is_error, _text(partial)
        answer = json.loads(_text(partial))
        assert answer['type'] == 'claude_messages' and answer['messages']
        assert answer['meta']['transcript_analysis']['failed_records'] == 1
        transcript.write_bytes(b'{"broken\n')
        failed = await session.call_tool(tool, request_args)
        assert failed.is_error
        transcript.write_bytes(original)
        healthy = await session.call_tool(tool, request_args)
        assert not healthy.is_error, _text(healthy)
        assert json.loads(_text(healthy))['meta']['transcript_analysis']['failed_records'] == 0
    _run(transcript.parent, scenario)
