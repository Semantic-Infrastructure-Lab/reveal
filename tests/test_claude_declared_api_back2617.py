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


@pytest.mark.until_cut
def test_typed_tool_override_reaches_existing_tool_reader(claude):
    result = query('claude://session/my-session?tools=Read', tools='Bash')
    assert result['type'] == 'claude_tool_calls'
    assert result['tool_name'] == 'Bash' and result['call_count'] == 1


@pytest.mark.until_cut
def test_search_override_is_literal_and_does_not_become_a_control(claude):
    path = next((claude / 'projects').rglob('my-session.jsonl'))
    needle = 'a&errors=%26+雪'
    with path.open('a', encoding='utf-8') as handle:
        handle.write(json.dumps({'type': 'assistant', 'message': {'role': 'assistant', 'content': needle}}) + '\n')
    result = query('claude://session/my-session?search=absent', search=needle)
    assert result['type'] == 'claude_search_results'
    assert result['match_count'] == 1


@pytest.mark.until_cut
def test_false_summary_override_restores_overview(claude):
    result = query('claude://session/my-session?summary', summary=False)
    assert result['type'] == 'claude_session_overview'
    assert 'tool_success_rates' not in result


@pytest.mark.until_cut
def test_none_tool_override_restores_omitted_default(claude):
    result = query('claude://session/my-session?tools=Read', tools=None)
    assert result['type'] == 'claude_session_overview'


@pytest.mark.until_cut
def test_tail_zero_is_not_an_omitted_override(claude):
    result = query('claude://session/my-session?tail=2', tail=0)
    assert result['type'] == 'claude_messages' and result['messages'] == []
    assert result['total_turns'] > 0


def test_unknown_typed_override_rejects(claude):
    with pytest.raises(TypeError, match="unsupported control 'invented_control'; supported controls: "):
        query('claude://session/my-session', invented_control=True)  # rule 7's one message (BACK-2654)


@pytest.mark.until_cut
def test_false_raw_override_restores_narrative_messages(claude):
    result = query('claude://session/my-session/messages?raw', raw=False)
    assert result['type'] == 'claude_messages'
    assert result['messages'] and all('text' in row for row in result['messages'])


@pytest.mark.until_cut
def test_legacy_presence_is_preserved_and_invalid_snippet_refused(claude):
    from reveal.errors import RequestValidationError
    assert query('claude://session/my-session?summary=false')['type'] == 'claude_analytics'
    with pytest.raises(RequestValidationError, match='snippet must be a whole number'):  # BACK-2594 mechanism 4
        query('claude://sessions?search=auth&snippet=not-a-number')


@pytest.mark.until_cut
def test_original_invalid_tail_is_not_hidden_by_override(claude):
    with pytest.raises(ValueError):
        query('claude://session/my-session?tail=invalid', tail=1)


@pytest.mark.until_cut
def test_empty_string_keeps_the_selected_legacy_reader(claude):
    original = query('claude://session/my-session?tools=')
    overridden = query('claude://session/my-session?tools=absent', tools='')
    assert original['type'] == overridden['type'] == 'claude_tool_calls'
    assert original['call_count'] == overridden['call_count'] == 0


@pytest.mark.until_cut
def test_an_empty_legacy_search_is_an_invalid_request_on_both_sources(claude):
    """An empty search term (Scott 2026-11-22, BACK-2736): it matched every message of the session; now exit 2 from the
    URI and from an override alike."""
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError, match='search needs a term'):
        query('claude://session/my-session?search=')
    with pytest.raises(RequestValidationError, match='search needs a term'):
        query('claude://session/my-session?search=absent', search='')


@pytest.mark.until_cut
def test_patches_retains_legacy_string_rule_and_typed_false(claude):
    resource = 'claude://session/my-session/files'
    legacy = query(resource + '?patches=1')
    assert legacy['operations'] and all('patch' not in row for row in legacy['operations'])
    enabled = query(resource, patches=True)
    assert all('patch' in row for row in enabled['operations'])
    disabled = query(resource + '?patches=true', patches=False)
    assert disabled['operations'] and all('patch' not in row for row in disabled['operations'])
