"""Claude Code moved facts between record types during 2026; claude:// reads them where they are now.

Shapes checked against 1,450 local transcripts (BACK-3114 background agents, BACK-3115 thinking tokens,
BACK-3116 mid-turn prompts, BACK-3117 return-code sentences, BACK-3120 unknown record types). Content is replaced.
"""
import json

import pytest

from claude_transcript_builder import (SESSION, assistant, install, prompt, record, run_json, run_text, tool_result,
                                       tool_use)

pytestmark = pytest.mark.component

URI = f'claude://session/{SESSION}'


def _notification(call_id, status, usage=True, result='done'):
    tail = ('<usage><subagent_tokens>134644</subagent_tokens><tool_uses>9</tool_uses>'
            '<duration_ms>52375</duration_ms></usage>\n') if usage else ''
    return (f'<task-notification>\n<task-id>bbb222</task-id>\n<tool-use-id>{call_id}</tool-use-id>\n'
            f'<status>{status}</status>\n<summary>Agent "look" finished</summary>\n<result>{result}</result>\n'
            f'{tail}</task-notification>')


def _launch(index, call_id, agent_id='bbb222', name='Agent'):
    return [assistant(index, [tool_use(call_id, name, prompt='background job', subagent_type='Explore')], f'm{index}'),
            tool_result(index + 1, call_id, 'launched', toolUseResult={
                'status': 'async_launched', 'isAsync': True, 'agentId': agent_id, 'prompt': 'background job'})]


def _attachment(index, **fields):
    rec = record('attachment', index, {})
    del rec['message']
    return {**rec, 'attachment': fields}


def _queued(index, text, **fields):
    return _attachment(index, **{'type': 'queued_command', 'prompt': text, 'commandMode': 'prompt',
                                 'origin': {'kind': 'human'}, **fields})


# --- BACK-3114: background agents -------------------------------------------------------------------

@pytest.mark.parametrize('deliver', [
    lambda text: prompt(3, text),
    lambda text: _queued(3, text, commandMode='task-notification', origin={'kind': 'task-notification'}),
    lambda text: {'type': 'queue-operation', 'operation': 'enqueue', 'timestamp': '2026-10-01T10:03:00Z', 'content': text},
], ids=['user-record', 'queued-command', 'queue-operation'])
def test_a_finished_background_agent_reads_as_finished(monkeypatch, tmp_path, deliver):
    install(monkeypatch, tmp_path, [prompt(0, 'go'), *_launch(1, 'a1'), deliver(_notification('a1', 'completed'))])
    out = run_json(f'{URI}/agents')
    agent = out['agents'][0]
    assert (agent['status'], agent['token_count'], agent['tool_count'], agent['duration_ms']) == (
        'completed', 134644, 9, 52375)
    assert (out['total_agent_tokens'], out['total_agent_duration_ms']) == (134644, 52375)
    step = run_json(f'{URI}/workflow')['workflow'][0]
    assert (step['outcome'], step['backgrounded'], step['token_count']) == ('success', True, 134644)


@pytest.mark.parametrize('status', ['failed', 'killed'])
def test_a_background_agent_that_did_not_finish_is_an_error(monkeypatch, tmp_path, status):
    install(monkeypatch, tmp_path, [prompt(0, 'go'), *_launch(1, 'a1'), prompt(3, _notification('a1', status, usage=False))])
    agent = run_json(f'{URI}/agents')['agents'][0]
    assert agent['status'] == status and 'token_count' not in agent
    assert run_json(f'{URI}/workflow')['workflow'][0]['outcome'] == 'error'
    assert '✗ Explore' in run_text(f'{URI}/agents')


def test_an_agent_with_no_notification_is_still_running(monkeypatch, tmp_path):
    quoted = _notification('a1', 'completed')
    install(monkeypatch, tmp_path, [
        prompt(0, 'go'), *_launch(1, 'a1'),
        # another call's notification whose result quotes one for a1: neither is a1's
        prompt(3, _notification('zz', 'completed', result=quoted))])
    agent = run_json(f'{URI}/agents')['agents'][0]
    assert agent['status'] == 'async_launched' and 'token_count' not in agent
    assert run_json(f'{URI}/workflow')['workflow'][0]['outcome'] == 'pending'


def test_the_agent_transcript_is_found_in_the_subagents_directory(monkeypatch, tmp_path):
    transcript = install(monkeypatch, tmp_path, [prompt(0, 'go'), *_launch(1, 'a1')])
    nested = transcript.with_suffix('') / 'subagents' / 'agent-bbb222.jsonl'
    nested.parent.mkdir(parents=True)
    nested.write_text('{}\n', encoding='utf-8')
    assert run_json(f'{URI}/agents')['agents'][0]['sub_agent_path'].endswith('/subagents/agent-bbb222.jsonl')


def test_a_task_call_is_an_agent(monkeypatch, tmp_path):
    install(monkeypatch, tmp_path, [
        prompt(0, 'go'), assistant(1, [tool_use('a1', 'Task', prompt='look', description='Look', subagent_type='Explore')], 'm1'),
        tool_result(2, 'a1', 'done', toolUseResult={'status': 'completed', 'agentId': 'a3', 'totalTokens': 12})])
    out = run_json(f'{URI}/agents')
    assert (out['total_agents'], out['total_agent_tokens'], out['agents'][0]['agent_type']) == (1, 12, 'Explore')
    step = run_json(f'{URI}/workflow')['workflow'][0]
    assert (step['outcome'], step['detail'], step['agent_type']) == ('success', 'Look', 'Explore')


# --- BACK-3115: thinking tokens ---------------------------------------------------------------------

def _thinking(index, message_id, text, recorded=None):
    rec = assistant(index, [{'type': 'thinking', 'thinking': text, 'signature': 's'}], message_id)
    if recorded is not None:
        rec['message']['usage']['output_tokens_details'] = {'thinking_tokens': recorded}
    return rec


@pytest.mark.parametrize('records, tokens, basis, text', [
    # one message over two records: its count grows as it streams, and is counted once
    ([_thinking(1, 'm1', '', 40), _thinking(2, 'm1', '', 900), _thinking(3, 'm2', '', 100)], 1000, 'recorded', '(1,000 tokens)'),
    ([_thinking(1, 'm1', 'x' * 400)], 100, 'estimated', '(~100 tokens, estimated from the text)'),
    ([_thinking(1, 'm1', 'x' * 400), _thinking(2, 'm2', '', 7)], 107, 'mixed', '(~107 tokens, partly estimated)'),
    ([_thinking(1, 'm1', ''), _thinking(2, 'm2', '', 7)], 7, 'partial', '(at least 7 tokens; some blocks record neither text nor a count)'),
    ([_thinking(1, 'm1', '')], None, 'unavailable', '(tokens not recorded)'),
], ids=['recorded', 'estimated', 'mixed', 'partial', 'unavailable'])
def test_thinking_tokens_say_where_they_come_from(monkeypatch, tmp_path, records, tokens, basis, text):
    install(monkeypatch, tmp_path, [prompt(0, 'go'), *records])
    for view in ('', '/thinking'):
        out = run_json(f'{URI}{view}')
        assert (out['thinking_tokens'], out['thinking_tokens_basis']) == (tokens, basis)
        assert 'thinking_tokens_approx' not in out
    assert text in run_text(f'{URI}/summary')


def test_a_session_without_thinking_has_none(monkeypatch, tmp_path):
    install(monkeypatch, tmp_path, [prompt(0, 'go'), assistant(1, [{'type': 'text', 'text': 'ok'}], 'm1')])
    out = run_json(URI)
    assert (out['thinking_tokens'], out['thinking_tokens_basis']) == (0, 'none')


# --- BACK-3116: prompts -----------------------------------------------------------------------------

def _prompted():
    return [
        prompt(0, 'start the build'),
        assistant(1, [{'type': 'text', 'text': 'Starting.'}], 'm1'),
        _queued(2, 'use the zebra preset'),
        _queued(3, 'from a peer session', origin={'kind': 'peer'}, isMeta=True),
        _queued(4, 'older client', origin=None),
        assistant(5, [{'type': 'text', 'text': 'Built with zebra.'}], 'm2'),
        prompt(6, [{'type': 'text', 'text': '[Request interrupted by user for tool use]'}]),
        prompt(7, '[Request interrupted by user] is what it printed, why?'),
    ]


def test_a_prompt_typed_while_claude_works_is_a_prompt_in_every_view(monkeypatch, tmp_path):
    install(monkeypatch, tmp_path, _prompted())
    typed = ['start the build', 'use the zebra preset', 'older client', '[Request interrupted by user] is what it printed, why?']
    prompts = run_json(f'{URI}/prompts')['messages']
    assert [m['content'][0]['text'] for m in prompts] == typed
    assert [m['message_index'] for m in prompts] == [0, 2, 4, 7]  # still the record's own index
    assert run_json(URI)['user_messages'] == 4
    assert [e['prompt'] for e in run_json(f'{URI}/exchanges')['exchanges']] == typed
    assert run_json(f'{URI}/exchanges')['exchanges'][2]['answer'] == 'Built with zebra.'
    assert run_json(f'{URI}/digest')['prompt_count'] == 4
    events = run_json(f'{URI}/timeline')['timeline']
    assert [e['event_type'] for e in events].count('user_message') == 4
    assert [e['index'] for e in events if e['event_type'] == 'interrupted'] == [6]


def test_search_finds_a_prompt_typed_while_claude_works(monkeypatch, tmp_path):
    from reveal.adapters.claude.adapter import ClaudeAdapter
    install(monkeypatch, tmp_path, _prompted())
    one = ClaudeAdapter(f'session/{SESSION}', 'search=zebra preset').get_structure()
    assert [(m['message_index'], m['role']) for m in one['matches']] == [(2, 'user')]
    many = ClaudeAdapter('sessions', 'search=zebra preset').get_structure()
    assert [(m['message_index'], m['role']) for m in many['matches']] == [(2, 'user')]
    # a peer session's message is not something the human typed
    assert ClaudeAdapter(f'session/{SESSION}', 'search=peer session').get_structure()['match_count'] == 0


# --- BACK-3117: returnCodeInterpretation is a sentence ----------------------------------------------

@pytest.mark.parametrize('sentence', ['No matches found', 'Files differ', 'Some directories were inaccessible'])
def test_a_return_code_the_client_explains_is_not_an_error(monkeypatch, tmp_path, sentence):
    install(monkeypatch, tmp_path, [
        prompt(0, 'go'), assistant(1, [tool_use('b1', 'Bash', command='grep x y')], 'm1'),
        tool_result(2, 'b1', '', toolUseResult={'stdout': '', 'stderr': '', 'returnCodeInterpretation': sentence}),
        assistant(3, [tool_use('b2', 'Bash', command='false')], 'm2'),
        record('user', 4, {'role': 'user', 'content': [
            {'type': 'tool_result', 'tool_use_id': 'b2', 'content': 'Exit code 1', 'is_error': True}]})])
    assert [s['outcome'] for s in run_json(f'{URI}/workflow')['workflow']] == ['success', 'error']
    assert run_json(f'{URI}/errors')['error_count'] == 1


# --- BACK-3120: unknown record types ----------------------------------------------------------------

def test_an_unknown_content_block_is_a_warning_and_bookkeeping_is_only_counted(monkeypatch, tmp_path):
    install(monkeypatch, tmp_path, [
        prompt(0, 'go'), assistant(1, [{'type': 'hologram', 'data': 1}], 'm1'), assistant(2, [{'type': 'hologram'}], 'm2'),
        {'type': 'new-bookkeeping', 'sessionId': 's'}, {'type': 'ai-title', 'aiTitle': 't', 'sessionId': 's'}])
    meta = run_json(URI)['meta']
    assert meta['unrecognized_records'] == {'assistant block hologram': 2, 'record new-bookkeeping': 1}
    warning = [w for w in meta['warnings'] if w['type'] == 'unrecognized_records']
    assert len(warning) == 1 and 'assistant block hologram (2)' in warning[0]['message']
    assert 'new-bookkeeping' not in warning[0]['message']
    assert 'assistant block hologram (2)' in run_text(f'{URI}/messages')


def test_a_transcript_of_known_types_carries_no_drift_note(monkeypatch, tmp_path):
    install(monkeypatch, tmp_path, [*_prompted(), {'type': 'mode', 'mode': 'x', 'sessionId': 's'},
                                    {'type': 'novel-shape', 'message': {'role': 'user', 'content': 'said something'}}])
    meta = run_json(URI)['meta']
    # a new record type that carries a message is conversation reveal does not show, so it warns
    assert meta['unrecognized_records'] == {'record novel-shape': 1}
    assert any(w['type'] == 'unrecognized_records' for w in meta['warnings'])
    install(monkeypatch, tmp_path / 'clean', _prompted())
    assert 'unrecognized_records' not in json.dumps(run_json(URI)['meta'])
