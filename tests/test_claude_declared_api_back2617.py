"""Constructor-bound Claude controls must reach existing session readers literally."""
import json

import pytest

from claude_session_fixture import build_claude_home
from reveal.api import query
from reveal.adapters.claude.adapter import ClaudeAdapter


@pytest.fixture
def claude(tmp_path, monkeypatch):
    home = build_claude_home(tmp_path)
    monkeypatch.setattr(ClaudeAdapter, 'CONVERSATION_BASE', home / 'projects')
    monkeypatch.setattr(ClaudeAdapter, 'CLAUDE_HOME', home)
    monkeypatch.setattr(ClaudeAdapter, 'CLAUDE_JSON', tmp_path / '.claude.json')
    return home


def test_typed_tool_control_reaches_existing_tool_reader(claude):
    result = query('claude://session/my-session', tools='Bash')
    assert result['type'] == 'claude_tool_calls'
    assert result['tool_name'] == 'Bash' and result['call_count'] == 1


def test_match_control_is_literal_and_does_not_become_a_control(claude):
    path = next((claude / 'projects').rglob('my-session.jsonl'))
    needle = 'a&errors=%26+雪'
    with path.open('a', encoding='utf-8') as handle:
        handle.write(json.dumps({'type': 'assistant', 'message': {'role': 'assistant', 'content': needle}}) + '\n')
    result = query('claude://session/my-session', match=needle)
    assert result['type'] == 'claude_search_results'
    assert result['match_count'] == 1


def test_detail_summary_and_invalid_snippet_refused(claude):
    from reveal.errors import RequestValidationError
    assert query('claude://session/my-session', detail='summary')['type'] == 'claude_analytics'
    with pytest.raises(RequestValidationError, match='snippet must be a whole number'):
        query('claude://sessions', match='auth', snippet='not-a-number')


def test_an_empty_match_is_an_invalid_request(claude):
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError, match='match needs a term'):
        query('claude://session/my-session', match='')


def test_patches_typed_true_and_false(claude):
    resource = 'claude://session/my-session/files'
    enabled = query(resource, patches=True)
    assert enabled['operations'] and all('patch' in row for row in enabled['operations'])
    disabled = query(resource, patches=False)
    assert disabled['operations'] and all('patch' not in row for row in disabled['operations'])


def test_unknown_typed_override_rejects(claude):
    with pytest.raises(TypeError, match="unsupported control 'invented_control'; supported controls: "):
        query('claude://session/my-session', invented_control=True)  # rule 7's one message (BACK-2654)
