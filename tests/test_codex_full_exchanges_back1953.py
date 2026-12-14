"""Codex paired exchanges expose an explicit full-text display control."""
import json

import pytest

from codex_session_fixture import SESSION_UUID, make_sqlite_db
from conftest import _run_reveal_direct as run
from reveal import api
from reveal.adapters.codex.adapter import CodexAdapter
from reveal.utils.results import truncations_of

PROMPT = 'question ' + 'q' * 320 + ' PROMPT_END'
ANSWER = 'answer ' + 'a' * 640 + ' ANSWER_END'


@pytest.fixture
def session(tmp_path, monkeypatch):
    records = [
        {'type': 'event_msg', 'payload': {'type': 'user_message', 'message': PROMPT}},
        {'type': 'event_msg', 'payload': {'type': 'agent_message', 'message': 'Working...'}},
        {'type': 'event_msg', 'payload': {'type': 'agent_message', 'message': ANSWER, 'phase': 'final'}},
        {'type': 'event_msg', 'payload': {'type': 'user_message', 'message': 'second question'}},
        {'type': 'event_msg', 'payload': {'type': 'agent_message', 'message': 'second answer'}},
        {'type': 'event_msg', 'payload': {'type': 'user_message', 'message': 'unanswered'}},
    ]
    rollout = tmp_path / 'rollout.jsonl'
    rollout.write_text(''.join(json.dumps(record) + '\n' for record in records), encoding='utf-8')
    database = make_sqlite_db(tmp_path, rollout)
    monkeypatch.setattr(CodexAdapter, 'CODEX_HOME', tmp_path)
    monkeypatch.setattr(CodexAdapter, 'CODEX_DB', database)
    monkeypatch.setenv('REVEAL_CODEX_HOME', str(tmp_path))
    monkeypatch.setenv('REVEAL_CODEX_DB', str(database))
    return f'codex://{SESSION_UUID}/exchanges'


FULL = ('--detail', 'full')
NORMAL = ('--detail', 'normal')


def test_full_text_cli_displays_complete_paired_prompt_and_answer(session):
    _assert_full_text(run(session, *FULL))


@pytest.mark.until_cut
@pytest.mark.parametrize('query', ['full', 'full=1', 'full=true'])
def test_full_text_query_strings_display_complete_paired_text(session, query):
    _assert_full_text(run(f'{session}?{query}'))


def _assert_full_text(result):
    assert result.returncode == 0, result.stderr
    assert PROMPT in result.stdout
    assert ANSWER in result.stdout
    assert 'more chars' not in result.stdout
    assert 'Unknown query param' not in result.stderr
    assert 'has no effect' not in result.stderr


@pytest.mark.parametrize('flags', [(), NORMAL], ids=['default', 'detail-normal'])
def test_default_and_explicit_normal_keep_bounded_actionable_previews(session, flags):
    _assert_bounded_previews(run(session, *flags))


@pytest.mark.until_cut
@pytest.mark.parametrize('query', ['full=false', 'full=0'])
def test_false_query_strings_keep_bounded_actionable_previews(session, query):
    _assert_bounded_previews(run(session + '?' + query))


def _assert_bounded_previews(result):
    assert result.returncode == 0, result.stderr
    assert 'PROMPT_END' not in result.stdout and 'ANSWER_END' not in result.stdout
    assert 'more chars' in result.stdout and '--detail full' in result.stdout
    lines = result.stdout.splitlines()
    assert f'Q: {PROMPT[:300]}' in lines
    assert f'A: {ANSWER[:600]}' in lines
    assert f'... ({len(PROMPT) - 300} more chars, use --detail full for complete text)' in result.stdout
    assert f'... ({len(ANSWER) - 600} more chars, use --detail full for complete text)' in result.stdout
    assert 'second question' in result.stdout and 'second answer' in result.stdout
    assert '[no agent reply found before the next prompt]' in result.stdout


@pytest.mark.parametrize('detail,expected', [('full', True), ('normal', False)])
def test_api_detail_preserves_complete_json_pairing(session, detail, expected):
    _assert_complete_pairing(api.query(session, detail=detail), expected)


@pytest.mark.until_cut
@pytest.mark.parametrize('query, expected', [('full', True), ('full=1', True),
                                             ('full=true', True), ('full=false', False), ('full=0', False)])
def test_api_control_preserves_complete_json_pairing(session, query, expected):
    _assert_complete_pairing(api.query(f'{session}?{query}'), expected)


def _assert_complete_pairing(answer, expected):
    assert answer['full'] is expected
    assert answer['exchange_count'] == 3
    assert [(row['prompt'], row['answer']) for row in answer['exchanges']] == [
        (PROMPT, ANSWER), ('second question', 'second answer'), ('unanswered', None)]


def test_default_json_already_contains_full_strings_and_messages_are_unchanged(session):
    result = run(session, '--format', 'json')
    answer = json.loads(result.stdout)
    assert answer['exchanges'][0]['prompt'] == PROMPT
    assert answer['exchanges'][0]['answer'] == ANSWER
    baseline = api.query(session.replace('/exchanges', '/messages'))
    api.query(session, detail='full')
    assert api.query(session.replace('/exchanges', '/messages')) == baseline


def test_repeated_full_and_false_requests_do_not_leak_display_state(session):
    full = run(session, *FULL)
    brief = run(session, *NORMAL)
    clean = run(session)
    assert ANSWER in full.stdout
    assert 'ANSWER_END' not in brief.stdout and 'ANSWER_END' not in clean.stdout
    assert brief.stdout == clean.stdout


def test_invalid_detail_value_is_rejected(session):
    with pytest.raises(ValueError, match='detail'):
        api.query(session, detail='invalid')


@pytest.mark.until_cut
@pytest.mark.parametrize('query', ['full=invalid', 'full=2'])
def test_invalid_full_boolean_is_rejected(session, query):
    with pytest.raises(ValueError, match='full'):
        api.query(session + '?' + query)


def test_limit_zero_keeps_every_exchange(session):
    """Ruling Q6 (BACK-2598): list answers take the shared --limit, whose zero is uncapped."""
    result = run(session, '--limit', '0')
    plain = run(session)
    assert result.returncode == plain.returncode == 0, result.stderr
    assert result.stdout == plain.stdout


@pytest.mark.until_cut
def test_limit_zero_query_string_keeps_every_exchange(session):
    """Ruling Q6 (BACK-2598): list answers take the shared --limit, whose zero is uncapped, so ?limit=0 answers every
    exchange as without it (BACK-2654 rule 3 refused it while codex declared no limit). It pages rows; it never
    expands text."""
    result = run(session + '?limit=0')
    plain = run(session)
    assert result.returncode == plain.returncode == 0, result.stderr
    assert result.stdout == plain.stdout


def test_full_preserves_existing_count_budget(session):
    result = run(session, *FULL, '--limit', '1', '--format', 'json')
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    assert len(answer['exchanges']) == 1
    assert answer['exchanges'][0]['answer'] == ANSWER
    cut = truncations_of(answer)
    assert [(row['field'], row['shown'], row['total']) for row in cut] == [('exchanges', 1, 3)]


def test_normalized_item_records_keep_the_same_pairs(session, tmp_path):
    items = [('UserMessage', PROMPT), ('AgentMessage', 'Working...'), ('AgentMessage', ANSWER)]
    records = [{'type': 'event_msg', 'payload': {'type': 'item_completed', 'item': {
        'type': kind, 'content': [{'type': 'Text', 'text': text}]}}} for kind, text in items]
    records.insert(2, {'type': 'response_item', 'payload': {
        'type': 'function_call', 'name': 'read_file', 'arguments': '{}', 'call_id': 'tool1'}})
    (tmp_path / 'rollout.jsonl').write_text(
        ''.join(json.dumps(record) + '\n' for record in records), encoding='utf-8')
    full = api.query(session, detail='full')
    brief = api.query(session, detail='normal')
    assert full['exchanges'] == brief['exchanges']
    assert [(row['prompt'], row['answer']) for row in full['exchanges']] == [(PROMPT, ANSWER)]


@pytest.mark.mcp
def test_registered_sdk_preserves_full_text_and_json_pairing(session, tmp_path):
    from test_mcp_expected_errors_back1992 import _run, _text

    async def scenario(client):
        result = await client.call_tool('reveal_run', {'args': [session, '--detail', 'full']})
        assert not result.is_error, _text(result)
        assert PROMPT in _text(result) and ANSWER in _text(result)
        result = await client.call_tool('reveal_run', {'args': [session, '--detail', 'normal']})
        assert not result.is_error, _text(result)
        assert 'ANSWER_END' not in _text(result) and '--detail full' in _text(result)
        result = await client.call_tool('reveal_run', {
            'args': [session, '--detail', 'normal', '--format', 'json', '--provenance']})
        assert not result.is_error, _text(result)
        answer = json.loads(_text(result))
        assert answer['exchanges'][0]['answer'] == ANSWER
        assert answer['full'] is False

    _run(tmp_path, scenario)


@pytest.mark.parametrize('view', ['messages', 'digest', 'sessions'])
@pytest.mark.parametrize('entry', ['api', 'cli'])
def test_detail_is_refused_when_selected_mode_does_not_use_it(session, view, entry):
    """BACK-2656: detail is the paired exchanges' control (COMMAND_MODEL "Applicability"); on another answer the request
    is refused before the adapter is built, on every transport, no longer answered with Codex's own warning."""
    from reveal.errors import RequestValidationError
    resource = 'sessions' if view == 'sessions' else f'{SESSION_UUID}/{view}'
    if entry == 'cli':
        result = run(f'codex://{resource}', '--detail', 'full')
        assert result.returncode == 2, result.stderr
        assert "control 'detail' is not read by this answer" in result.stderr
    else:
        with pytest.raises(RequestValidationError, match="control 'detail' is not read by this answer"):
            api.query(f'codex://{resource}', detail='full')


@pytest.mark.until_cut
@pytest.mark.parametrize('view', ['messages', 'digest', 'sessions'])
@pytest.mark.parametrize('entry', ['api', 'cli'])
def test_full_is_refused_when_selected_mode_does_not_use_it(session, view, entry):
    """BACK-2656: full is the paired exchanges' control (COMMAND_MODEL "Applicability"); on another answer the request
    is refused before the adapter is built, on every transport, no longer answered with Codex's own warning. Since
    BACK-2618 full is detail's legacy word, so the refusal names detail (full's note names the old spelling)."""
    from reveal.errors import RequestValidationError
    resource = 'sessions' if view == 'sessions' else f'{SESSION_UUID}/{view}'
    uri = f'codex://{resource}?full'
    if entry == 'cli':
        result = run(uri)
        assert result.returncode == 2, result.stderr
        assert "control 'detail' is not read by this answer" in result.stderr
    else:
        with pytest.raises(RequestValidationError, match="control 'detail' is not read by this answer"):
            api.query(uri)


@pytest.mark.parametrize('view', ['last', 'tokens', 'goal'])
def test_view_selection_refuses_detail(session, view):
    """last, tokens and goal select another answer than the exchanges, which detail is read by; beside the exchanges
    path itself they are a second answer (ruling Q3, BACK-2618)."""
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError, match="control 'detail' is not read by this answer"):
        api.query(session.replace('/exchanges', ''), view=view, detail='full')
    with pytest.raises(RequestValidationError, match=f"view={view} and the resource's view exchanges"):
        api.query(session, view=view, detail='full')


@pytest.mark.until_cut
@pytest.mark.parametrize('override', ['last', 'tokens', 'goal'])
def test_query_route_override_refuses_full(session, override):
    """last, tokens and goal select another answer than the exchanges, which full is read by; beside the exchanges
    path itself they are a second answer (ruling Q3, BACK-2618)."""
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError, match="control 'detail' is not read by this answer"):
        api.query(f"{session.replace('/exchanges', '')}?full&{override}")
    with pytest.raises(RequestValidationError, match=f"{override} and the resource's view exchanges"):
        api.query(f'{session}?full&{override}')


def test_non_exchange_json_refuses_full_once(session):
    result = run(session.replace('/exchanges', '/messages'), *FULL, '--format', 'json')
    assert result.returncode == 2, result.stderr
    assert result.stderr.count("control 'detail' is not read by this answer") == 1


@pytest.fixture
def whitespace_prompt(session, tmp_path):
    prompt = '\n    def example():\n        return 1\n\n'
    records = [
        {'type': 'event_msg', 'payload': {'type': 'user_message', 'message': prompt}},
        {'type': 'event_msg', 'payload': {'type': 'agent_message', 'message': 'answer'}},
    ]
    (tmp_path / 'rollout.jsonl').write_text(
        ''.join(json.dumps(record) + '\n' for record in records), encoding='utf-8')
    return session, prompt


def test_full_text_preserves_prompt_code_indentation_and_blank_lines(whitespace_prompt):
    uri, prompt = whitespace_prompt
    result = run(uri, *FULL)
    assert result.returncode == 0, result.stderr
    assert f'Q: {prompt}\n' in result.stdout
    assert api.query(uri, detail='full')['exchanges'][0]['prompt'] == prompt


@pytest.mark.until_cut
@pytest.mark.parametrize('query', ['full', 'full=true'])
def test_full_query_strings_preserve_prompt_whitespace(whitespace_prompt, query):
    uri, prompt = whitespace_prompt
    result = run(uri + '?' + query)
    assert result.returncode == 0, result.stderr
    assert f'Q: {prompt}\n' in result.stdout
    assert api.query(uri + '?' + query)['exchanges'][0]['prompt'] == prompt


@pytest.mark.parametrize('flags', [(), NORMAL], ids=['default', 'detail-normal'])
def test_compact_text_keeps_existing_prompt_whitespace_normalization(whitespace_prompt, flags):
    uri, prompt = whitespace_prompt
    _assert_normalized(run(uri, *flags), prompt)


@pytest.mark.until_cut
def test_false_query_string_keeps_prompt_whitespace_normalization(whitespace_prompt):
    uri, prompt = whitespace_prompt
    _assert_normalized(run(uri + '?full=false'), prompt)


def _assert_normalized(result, prompt):
    assert result.returncode == 0, result.stderr
    assert f'Q: {prompt.strip()}\n' in result.stdout
    assert f'Q: {prompt}\n' not in result.stdout
