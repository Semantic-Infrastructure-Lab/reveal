"""Declared noun modifiers must reach their documented population, or reject."""
import json

import pytest

from conftest import _run_reveal_in
from reveal import query
from reveal.errors import RequestValidationError
from test_claude_source_evidence_back2617 import transcript


@pytest.mark.parametrize('resource,match,control,value,named', [
    ('session/my-session', None, 'key', 'model', 'key'),
    ('settings', None, 'project', 'proj', 'project'),
    ('session/my-session/messages', None, 'patches', True, 'patches'),
    ('sessions', None, 'word', True, 'word'),
    ('session/my-session', None, 'snippet', 80, 'snippet'),
    ('session/my-session/messages', None, 'since', '2026-01-01', 'since'),
    ('history', None, 'until', '2026-01-01', 'until'),
    ('sessions', 'token', 'where', 'session~=my-session', 'where'),
])
def test_misplaced_modifier_rejects_in_api_and_cli_forms(transcript, resource, match, control, value, named):
    search = {'match': match} if match else {}
    with pytest.raises(RequestValidationError, match=named):
        query('claude://' + resource, **search, **{control: value})
    encoded = str(value).lower() if isinstance(value, bool) else str(value)
    flags = ['--' + control] + ([] if control == 'word' else [encoded])
    if match:
        flags += ['--match', match]
    command = _run_reveal_in(transcript.parent, 'claude', resource, *flags, '--format', 'json')
    assert command.returncode == 2
    assert json.loads(command.stdout)['meta']['errors'][0]['code'] == 'invalid_request'


@pytest.mark.until_cut
@pytest.mark.parametrize('resource,control,value,named', [
    ('session/my-session', 'key', 'model', 'key'),
    ('settings', 'project', 'proj', 'project'),
    ('session/my-session/messages', 'patches', True, 'patches'),
    ('sessions', 'word', True, 'word'),
    ('session/my-session', 'snippet', 80, 'snippet'),
    ('session/my-session/messages', 'since', '2026-01-01', 'since'),
    ('history', 'until', '2026-01-01', 'until'),
    # legacy filter is where=session~=TEXT (BACK-2654 note #9): the rejection names where, its note names filter
    ('sessions?match=token', 'filter', 'my-session', 'where'),
])
def test_misplaced_modifier_rejects_in_the_query_string_form(transcript, resource, control, value, named):
    uri = 'claude://' + resource
    with pytest.raises(RequestValidationError, match=named):
        query(uri, **{control: value})
    separator = '&' if '?' in resource else '?'
    encoded = str(value).lower() if isinstance(value, bool) else str(value)
    result = _run_reveal_in(transcript.parent, uri + separator + control + '=' + encoded, '--format', 'json')
    assert result.returncode == 2
    assert json.loads(result.stdout)['meta']['errors'][0]['code'] == 'invalid_request'


def test_original_modifier_scope_validates_before_api_overlays(transcript):
    with pytest.raises(RequestValidationError, match='key'):
        query('claude://session/my-session?key=model', key=None)


def test_none_omits_a_misplaced_api_modifier(transcript):
    assert query('claude://session/my-session', key=None)['type'] == 'claude_session_overview'


def test_invalid_scope_precedes_transcript_lookup(monkeypatch):
    from reveal.adapters.claude.adapter import ClaudeAdapter
    def unexpected_lookup(self):
        pytest.fail('invalid request reached transcript lookup')
    monkeypatch.setattr(ClaudeAdapter, '_refresh_conversation', unexpected_lookup)
    with pytest.raises(RequestValidationError, match='key'):
        query('claude://session/my-session', key='model')


@pytest.mark.parametrize('resource,params,kind', [
    ('sessions', {'where': 'session~=my', 'since': 'today', 'until': 'today'}, 'claude_session_list'),
    ('sessions', {'match': 'token', 'word': True, 'snippet': 80}, 'claude_cross_session_search'),
    ('session/my-session', {'view': 'files', 'patches': True}, 'claude_files'),
])
def test_supported_modifiers_still_reach_existing_readers(transcript, resource, params, kind):
    assert query('claude://' + resource, **params)['type'] == kind


@pytest.mark.until_cut
def test_the_legacy_filter_still_reaches_the_session_list(transcript):
    params = {'filter': 'my', 'since': 'today', 'until': 'today'}
    assert query('claude://sessions', **params)['type'] == 'claude_session_list'


def test_schema_publishes_the_enforced_modifier_scopes():
    """Each control's declared answers (BACK-2656) are the scopes the shared check enforces."""
    from reveal.adapters.claude.adapter import ClaudeAdapter
    controls = ClaudeAdapter.get_schema()['query_params']
    assert 'modifier_scopes' not in ClaudeAdapter.get_schema()
    assert controls['key']['answers'] == ['claude_settings', 'claude_config']
    assert controls['until']['answers'] == ['claude_session_list', 'claude_cross_session_search']
    assert controls['patches']['answers'] == ['claude_files']
