"""The named Claude command and URI share bound controls and one answer owner.

A claude:// query string retires at the cut and ``claude://PATH --flags`` stays: each URI case runs on flags, and the
query-string spelling of it carries ``until_cut``.
"""
import json

import pytest

from conftest import _run_reveal_in, without_covered_notes, without_request_notes
from reveal.adapters.claude.adapter import ClaudeAdapter
from test_claude_source_evidence_back2617 import transcript
from test_claude_workspace_lists_back2617 import workspace_home


@pytest.fixture
def command_home(transcript, workspace_home, monkeypatch):
    monkeypatch.setattr(ClaudeAdapter, 'CLAUDE_HOME', workspace_home)
    monkeypatch.setattr(ClaudeAdapter, 'CLAUDE_JSON', workspace_home.parent / '.claude.json')
    return workspace_home


# The URI forms: the URI with the command's own flags (it stays), and the retiring query string.
URI_FORMS = ['uri', pytest.param('uri-query', marks=pytest.mark.until_cut)]


def _uri_args(resource, options, query, form):
    if form == 'uri-query':
        return ['claude://' + resource + ('?' + query if query else '')]
    return ['claude://' + resource, *options]


@pytest.mark.parametrize('form', URI_FORMS)
@pytest.mark.parametrize('resource,options,query', [
    ('sessions', ['--where', 'session~=home', '--limit', '1'], 'where=session~=home&limit=1'),
    ('session/my-session', ['--view', 'messages', '--match', 'Fixed', '--limit', '1'], 'view=messages&match=Fixed&limit=1'),
    ('session/my-session', ['--view', 'errors', '--match', 'failed'], 'view=errors&match=failed'),
    ('session/my-session', ['--view', 'tools', '--tools', 'Bash', '--detail', 'full'], 'view=tools&tools=Bash&detail=full'),
    ('session/my-session', ['--view', 'messages', '--detail', 'raw', '--limit', '1'], 'view=messages&detail=raw&limit=1'),
    ('history', ['--match', 'auth', '--limit', '1'], 'match=auth&limit=1'),
    ('settings', ['--key', 'model'], 'key=model'),
    ('config', ['--key', 'missing'], 'key=missing'),
    ('plans', ['--match', 'signed', '--limit', '1'], 'match=signed&limit=1'),
    ('agents', ['--match', 'Review'], 'match=Review'),
    ('info', [], ''),
])
def test_command_and_uri_have_equal_json_and_exit(transcript, command_home, resource, options, query, form):
    command = _run_reveal_in(transcript.parent, 'claude', resource, *options, '--format', 'json')
    uri = _run_reveal_in(transcript.parent, *_uri_args(resource, options, query, form), '--format', 'json')
    assert command.returncode == uri.returncode == 0, (command.stderr, uri.stderr)
    answer = json.loads(command.stdout)
    assert answer['type'].startswith('claude') and not answer.get('error'), answer
    assert without_covered_notes(answer) == without_request_notes(json.loads(uri.stdout))  # BACK-2716


def _session_messages(form):
    if form == 'command':
        return ['claude', 'session/my-session', '--view', 'messages']
    return _uri_args('session/my-session', ['--view', 'messages'], 'view=messages', form)


@pytest.mark.parametrize('form', ['command', *URI_FORMS])
def test_base_path_override_reconfigures_the_same_store(transcript, command_home, tmp_path, form):
    from claude_session_fixture import build_claude_home
    other = build_claude_home(tmp_path / 'other')
    for path in (other / 'projects').rglob('*.jsonl'):
        path.write_text('', encoding='utf-8')
    args = _session_messages(form)
    result = _run_reveal_in(transcript.parent, *args, '--base-path', str(other / 'projects'), '--format', 'json')
    assert result.returncode == 0
    answer = json.loads(result.stdout)
    assert answer['messages'] == [] and answer['source'].startswith(other.as_posix())


def test_command_help_teaches_own_controls(transcript):
    result = _run_reveal_in(transcript.parent, 'claude', '--help')
    assert result.returncode == 0
    for option in ('--view', '--detail', '--where', '--match', '--sort', '--limit', '--offset'):
        assert option in result.stdout


@pytest.mark.parametrize('form', ['command', *URI_FORMS])
def test_declared_forms_keep_source_loss_and_output_failure(transcript, command_home, form):
    with transcript.open('a', encoding='utf-8') as handle:
        handle.write('{"broken\n')
    args = _session_messages(form)
    partial = _run_reveal_in(transcript.parent, *args, '--format', 'json')
    assert partial.returncode == 3
    assert json.loads(partial.stdout)['meta']['transcript_analysis']['failed_records'] == 1
    failed = _run_reveal_in(transcript.parent, *args, '--output', 'json=' + str(transcript.parent / 'missing' / 'answer.json'))
    assert failed.returncode == 3


@pytest.mark.parametrize('form', ['command', *URI_FORMS])
def test_displayed_session_stats_remain_available(transcript, command_home, form):
    args = (['claude', 'sessions', '--limit', '1'] if form == 'command' else
            _uri_args('sessions', ['--limit', '1'], 'limit=1', form))
    result = _run_reveal_in(transcript.parent, *args, '--with-stats', '--format', 'json')
    assert result.returncode == 0
    answer = json.loads(result.stdout)
    assert answer['with_stats'] is True
    assert answer['recent_sessions'][0]['message_count'] == 8


@pytest.mark.parametrize('form', ['command', 'uri'])
def test_stats_rejects_non_listing_scope(transcript, command_home, form):
    args = ['claude', 'session/my-session'] if form == 'command' else ['claude://session/my-session']
    result = _run_reveal_in(transcript.parent, *args, '--with-stats', '--format', 'json')
    assert result.returncode == 2
    assert 'session listing' in json.loads(result.stdout)['error']


def test_composite_receipt_reports_applied_api_keyword_values(transcript):
    from reveal.api import query
    result = query('claude://session/my-session', tools='Bash', match='failed')
    # The receipt names the match control by its internal key, as the retiring ?contains= request did.
    assert result['query'] == {'tools': 'Bash', 'contains': ['failed']}


@pytest.mark.until_cut
def test_composite_receipt_reports_applied_api_overlay_values(transcript):
    from reveal.api import query
    result = query('claude://session/my-session?tools=Read&contains=failed', tools='Bash')
    assert result['query'] == {'tools': 'Bash', 'contains': ['failed']}
