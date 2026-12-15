"""Canonical text matching keeps each resource's existing text population."""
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


# resource, term, its legacy spelling, the answer, and the population list it narrows with how many rows remain:
# counts established on the fixture, matching what the legacy spelling answers (the parity case below).
MATCH_CASES = [
    ('session/my-session', 'path traversal', 'search', 'claude_search_results', 'matches', 3),
    ('session/my-session/messages', 'Fixed', 'contains', 'claude_messages', 'messages', 1),
    ('session/my-session?tools=Bash', 'Error', 'contains', 'claude_filtered_results', 'results', 1),
    ('sessions', 'validate_token', 'search', 'claude_cross_session_search', 'matches', 3),
    ('plans', 'signed token', 'search', 'claude_plans', 'plans', 1),
    ('agents', 'Review', 'search', 'claude_agents', 'agents', 1),
    ('memory', 'feedback tests', 'search', 'claude_memory', 'memories', 1),
    ('history', 'auth', 'search', 'claude_history', 'entries', 1),
]


def _controls(resource):
    """*resource*'s path and its query-string selectors as keyword arguments and as CLI flags."""
    path, _, query_string = resource.partition('?')
    selectors = dict(pair.split('=') for pair in query_string.split('&')) if query_string else {}
    return path, selectors, [word for name, value in selectors.items() for word in ('--' + name, value)]


@pytest.mark.parametrize('resource,term,legacy,kind,rows,count', MATCH_CASES)
def test_match_reaches_existing_population(transcript, workspace_home, monkeypatch, resource, term, legacy, kind,
                                           rows, count):
    from reveal.adapters.claude.adapter import ClaudeAdapter
    monkeypatch.setattr(ClaudeAdapter, 'CLAUDE_HOME', workspace_home)
    path, selectors, flags = _controls(resource)
    canonical = query('claude://' + path, match=term, **selectors)
    assert canonical['type'] == kind
    assert len(canonical[rows]) == count
    result = _run_reveal_in(transcript.parent, 'claude://' + path, '--match', term, *flags, '--format', 'json')
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    assert answer['type'] == kind and len(answer[rows]) == count


@pytest.mark.until_cut
@pytest.mark.parametrize('resource,term,legacy,kind,rows,count', MATCH_CASES)
def test_match_answers_as_the_legacy_text_selector(transcript, workspace_home, monkeypatch, resource, term, legacy,
                                                   kind, rows, count):
    from reveal.adapters.claude.adapter import ClaudeAdapter
    monkeypatch.setattr(ClaudeAdapter, 'CLAUDE_HOME', workspace_home)
    canonical = query('claude://' + resource, match=term)
    original = query('claude://' + resource, **{legacy: term})
    assert canonical == original
    assert canonical['type'] == kind
    separator = '&' if '?' in resource else '?'
    result = _run_reveal_in(transcript.parent, 'claude://' + resource + separator + 'match=' + term,
                            '--format', 'json')
    assert result.returncode == 0
    assert json.loads(result.stdout)['type'] == kind


@pytest.mark.parametrize('resource', ['settings', 'config', 'info', 'hooks', 'plans/gentle',
                                     'session/my-session/thinking', 'session/my-session/chain'])
def test_match_rejects_resources_without_existing_text_matching(transcript, workspace_home, resource):
    with pytest.raises(RequestValidationError, match='match'):
        query('claude://' + resource, match='auth')


NEEDLE = 'a&errors=%26+雪'


def _append_needle(transcript):
    with transcript.open('a', encoding='utf-8') as handle:
        handle.write(json.dumps({'type': 'assistant', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': NEEDLE}]}}) + '\n')


def test_match_is_literal(transcript):
    _append_needle(transcript)
    answer = query('claude://session/my-session', match=NEEDLE)
    assert answer['match_count'] == 1
    result = _run_reveal_in(transcript.parent, 'claude://session/my-session', '--match', NEEDLE, '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['match_count'] == 1
    assert query('claude://session/my-session', match=None)['type'] == 'claude_session_overview'


@pytest.mark.until_cut
def test_quoted_uri_match_is_literal_and_none_clears_uri_match(transcript):
    from urllib.parse import quote
    _append_needle(transcript)
    result = _run_reveal_in(transcript.parent, 'claude://session/my-session?match=' + quote(NEEDLE, safe=''),
                            '--format', 'json')
    assert result.returncode == 0
    assert json.loads(result.stdout)['match_count'] == 1
    assert query('claude://session/my-session?match=absent', match=None)['type'] == 'claude_session_overview'


@pytest.mark.parametrize('resource,controls', [('session/my-session/messages', {'detail': 'raw'}),
                                               ('session/my-session', {'detail': 'summary'})])
def test_match_rejects_shadowed_or_raw_population(transcript, resource, controls):
    with pytest.raises(RequestValidationError, match='match'):
        query('claude://' + resource, match='auth', **controls)


@pytest.mark.until_cut
@pytest.mark.parametrize('resource', ['session/my-session/messages?raw', 'session/my-session?summary'])
def test_match_rejects_shadowed_or_raw_legacy_population(transcript, resource):
    with pytest.raises(RequestValidationError, match='match'):
        query('claude://' + resource, match='auth')


@pytest.mark.until_cut
def test_match_conflicts_validate_before_api_override(transcript):
    with pytest.raises(RequestValidationError, match='conflicts'):
        query('claude://session/my-session?match=first&search=second', match='second')
    assert query('claude://session/my-session?match=auth&search=auth')['type'] == 'claude_search_results'
    with pytest.raises(UnicodeDecodeError):
        query('claude://session/my-session?match=%FF', match='auth')


def test_match_on_errors_uses_existing_error_content_filter(transcript):
    canonical = query('claude://session/my-session/errors', match='failed')
    assert canonical['type'] == 'claude_filtered_results'
    assert canonical['filters_applied'] == ['errors', 'contains'] and canonical['result_count'] == 1
    assert len(canonical['results']) == 1


@pytest.mark.until_cut
def test_match_on_errors_answers_as_the_legacy_error_content_filter(transcript):
    canonical = query('claude://session/my-session/errors', match='failed')
    original = query('claude://session/my-session', errors=True, contains='failed')
    assert canonical == original


# The MCP request per tool: reveal_run with the current flags; reveal_query's URI query string until the cut.
SDK_REQUESTS = {
    'reveal_run': {'args': ['claude://session/my-session', '--match', 'auth', '--format', 'json', '--provenance']},
    'reveal_query': {'uri': 'claude://session/my-session?match=auth', 'provenance': True},
}


@pytest.mark.mcp
@pytest.mark.component
@pytest.mark.parametrize('tool', ['reveal_run', pytest.param('reveal_query', marks=pytest.mark.until_cut)])
def test_sdk_match_keeps_source_loss_and_fresh_followups(transcript, monkeypatch, tool):
    from test_mcp_expected_errors_back1992 import _run, _text
    monkeypatch.setenv('REVEAL_CLAUDE_DIR', str(transcript.parent.parent))
    original = transcript.read_bytes()
    transcript.write_bytes(original + b'{"broken\n')
    async def scenario(session):
        request = SDK_REQUESTS[tool]
        partial = await session.call_tool(tool, request)
        assert not partial.is_error, _text(partial)
        assert json.loads(_text(partial))['meta']['transcript_analysis']['failed_records'] == 1
        transcript.write_bytes(original)
        healthy = await session.call_tool(tool, request)
        assert not healthy.is_error, _text(healthy)
        assert json.loads(_text(healthy))['meta']['transcript_analysis']['failed_records'] == 0
    _run(transcript.parent, scenario)
