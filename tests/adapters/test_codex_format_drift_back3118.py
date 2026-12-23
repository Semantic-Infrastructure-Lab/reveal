"""Codex moved failures, edits and web searches between record types during 2026; codex:// reads them where they are now.

Shapes checked against 404 local rollouts (BACK-3118 failed turns, BACK-3119 nested edits and searches, file URIs,
inherited fork records and continued rollouts, BACK-3120 unknown types). Content is replaced.
"""
import json
import tempfile
from pathlib import Path

import pytest

from test_codex_adapter import _SESSION_UUID, _make_adapter

pytestmark = pytest.mark.component

BASE = '01a18507-8e9a-77f0-8960-403e69961e96'


def _event(second, **payload):
    return {'timestamp': f'2026-10-30T20:08:{second:02d}Z', 'type': 'event_msg', 'payload': payload}


def _item(second, **item):
    return _event(second, type='item_completed', item=item)


def _response(second, **payload):
    return {'timestamp': f'2026-10-30T20:08:{second:02d}Z', 'type': 'response_item', 'payload': payload}


def _meta(**extra):
    return {'timestamp': '2026-10-30T20:08:00Z', 'type': 'session_meta', 'payload': {'id': _SESSION_UUID, **extra}}


def _read(tmp_path, lines, view=''):
    """One view of *lines* as a session's rollout; each call has its own install."""
    tmp_path = Path(tempfile.mkdtemp(dir=tmp_path))
    path = tmp_path / f'rollout-2026-10-30T20-08-00-{_SESSION_UUID}.jsonl'
    path.write_text('\n'.join(json.dumps(line) for line in lines) + '\n', encoding='utf-8')
    return _make_adapter(f'{_SESSION_UUID}/{view}'.rstrip('/'), tmp_path, path).get_structure()


# --- BACK-3118 --------------------------------------------------------------------------------------

def test_failed_and_interrupted_turns_are_errors(tmp_path):
    out = _read(tmp_path, [
        _meta(), _event(1, type='task_started'),
        _event(2, type='task_complete', last_agent_message=None,
               error={'message': "You've hit your usage limit.", 'codex_error_info': 'usage_limit_exceeded'}),
        _event(3, type='task_started'), _event(4, type='task_complete', error=None, duration_ms=5),
        _event(5, type='task_started'),
        _event(6, type='error', message='Bad gateway', codex_error_info='other'),
        _event(7, type='task_complete', error={'message': 'Bad gateway', 'codex_error_info': {'http': {'code': 502}}}),
        _event(8, type='turn_aborted', reason='interrupted')], 'errors')
    assert [(e['severity'], e['message'], e['code']) for e in out['errors']] == [
        ('error', "You've hit your usage limit.", 'usage_limit_exceeded'),
        ('error', 'Bad gateway', 'other'),  # the turn's own copy of the error before it is one failure, not two
        ('aborted', 'Turn aborted: interrupted', None)]
    assert out['total'] == 3


# --- BACK-3119 --------------------------------------------------------------------------------------

_CHANGES = {'/p/a.py': {'type': 'add', 'content': 'x'},
            '/p/b.py': {'type': 'update', 'unified_diff': '@@', 'move_path': None}}


def _exec_script():
    return [_meta(), _event(1, type='task_started'),
            _response(2, type='custom_tool_call', name='exec', call_id='call_1', input='await tools.apply_patch(p)')]


@pytest.mark.parametrize('edit, search', [
    (_item(3, type='FileChange', id='exec-1', changes=_CHANGES, status='completed', stdout='Success.', stderr=''),
     _item(4, type='Extension', kind='web.search', id='exec-2', query='reveal cli', action={'type': 'search'}, results=[])),
    (_event(3, type='patch_apply_end', call_id='exec-1', changes=_CHANGES, success=True, stdout='Success.', stderr=''),
     _event(4, type='web_search_end', call_id='exec-2', query='reveal cli', action={'type': 'search'}, results=[])),
], ids=['item-era', 'event-era'])
def test_edits_and_searches_inside_a_script_are_tool_calls(tmp_path, edit, search):
    lines = [*_exec_script(), edit, search,
             _response(5, type='custom_tool_call_output', call_id='call_1', output='Script completed')]
    tools = _read(tmp_path, lines, 'tools')['tools']
    assert [(t['call']['name'], t['call'].get('nested', False)) for t in tools] == [
        ('exec', False), ('apply_patch', True), ('web_search', True)]
    assert json.loads(tools[1]['call']['arguments']) == {'/p/a.py': 'add', '/p/b.py': 'update'}
    assert tools[1]['output']['output'] == 'Success.'
    assert json.loads(tools[2]['call']['arguments'])['query'] == 'reveal cli'
    assert _read(tmp_path, lines)['tool_calls'] == 3
    events = _read(tmp_path, lines, 'workflow')['events']
    assert [(e['name'], e['success']) for e in events] == [('exec', True), ('apply_patch', True), ('web_search', True)]
    timeline = [e['summary'] for e in _read(tmp_path, lines, 'timeline')['events']]
    assert 'edited 2 file(s): /p/a.py, /p/b.py' in timeline and 'web search: reveal cli' in timeline


def test_a_failed_edit_is_not_a_success(tmp_path):
    lines = [*_exec_script(), _item(3, type='FileChange', id='exec-1', changes=_CHANGES, status='failed', stdout='', stderr='no match')]
    event = _read(tmp_path, lines, 'workflow')['events'][1]
    assert (event['name'], event['success'], event['output']) == ('apply_patch', False, 'no match')


def test_an_edit_the_model_called_itself_is_listed_once(tmp_path):
    lines = [_meta(), _event(1, type='task_started'),
             _response(2, type='custom_tool_call', name='apply_patch', call_id='call_9', input='*** Begin Patch'),
             _item(3, type='FileChange', id='call_9', changes=_CHANGES, status='completed', stdout='Success.', stderr=''),
             _response(4, type='custom_tool_call_output', call_id='call_9', output='Success.'),
             _response(5, type='web_search_call', status='completed', action={'type': 'search', 'query': 'q'}),
             _item(6, type='WebSearch', id='ws_1', query='q', action={'type': 'search'})]
    assert [t['call']['name'] for t in _read(tmp_path, lines, 'tools')['tools']] == ['apply_patch', 'web_search']


@pytest.mark.parametrize('uri, path', [
    ('file:///home/me/my%20proj', '/home/me/my proj'), ('file:///C:/work', 'C:/work'), ('/plain/dir', '/plain/dir'),
    (None, None)])
def test_a_command_cwd_is_a_path(tmp_path, uri, path):
    out = _read(tmp_path, [_meta(), _item(1, type='CommandExecution', id='c1', command=['ls'], cwd=uri, exit_code=0,
                                          duration={'secs': 0, 'nanos': 1})], 'shell')
    assert out['shell_calls'][0]['cwd'] == path


FORKED_AT = 1793390880  # 2026-10-30T20:08:00Z


@pytest.mark.parametrize('parent_start, own_start', [(FORKED_AT - 900, FORKED_AT), (None, None)], ids=['timed', 'untimed'])
def test_a_fork_does_not_count_its_parents_turns(tmp_path, parent_start, own_start):
    copied_turn = [_event(0, type='task_started', started_at=parent_start)] if parent_start else []
    copied = [*copied_turn, _response(0, type='function_call', name='exec_command', call_id='p0', arguments='{"cmd":"make"}'),
              _response(0, type='reasoning'), _event(0, type='task_complete', duration_ms=60000)]
    own = [_event(2, type='task_started', **({'started_at': own_start} if own_start else {})),
           _response(3, type='function_call', name='exec_command', call_id='c1', arguments='{"cmd":"ls"}'),
           _response(4, type='function_call_output', call_id='c1', output='ok'), _response(5, type='reasoning'),
           _event(6, type='task_complete', duration_ms=4000)]
    parent = {'timestamp': '2026-10-30T20:08:00Z', 'type': 'session_meta', 'payload': {'id': BASE}}
    fork = _meta(forked_from_id=BASE, timestamp='2026-10-30T20:08:00.814Z')
    lines = [fork, parent, *copied, _event(1, type='turn_aborted', reason='interrupted'), *own]
    out = _read(tmp_path, lines)
    assert (out['tool_calls'], out['shell_calls'], out['reasoning_blocks'], out['duration_ms']) == (1, 1, 1, 4000)
    assert _read(tmp_path, lines, 'errors')['total'] == 0
    # negative control: the same records in a session that is no fork are its own
    assert _read(tmp_path, [_meta(), *lines[2:]])['tool_calls'] == 2


def test_a_continued_rollout_says_its_earlier_part_is_elsewhere(tmp_path):
    earlier = tmp_path / '2026' / '10' / '28' / f'rollout-2026-10-28T17-20-27-{BASE}.jsonl'
    earlier.parent.mkdir(parents=True)
    earlier.write_text('{}\n', encoding='utf-8')
    day = tmp_path / '2026' / '10'  # _read puts the rollout in a directory of its own here: the day
    out = _read(day, [_meta(history_base={'thread_id': BASE, 'end_ordinal_exclusive': 5497}), _event(1, type='task_started')])
    warning = [w for w in out['meta']['warnings'] if w['type'] == 'earlier_rollout']
    assert len(warning) == 1 and '5497' in warning[0]['message'] and warning[0]['path'].endswith(earlier.name)


# --- BACK-3120 --------------------------------------------------------------------------------------

def test_unknown_items_warn_and_unknown_events_are_counted(tmp_path):
    out = _read(tmp_path, [_meta(), _item(1, type='Hologram', id='h'), _response(2, type='telepathy'),
                           _event(3, type='new_event'), {'timestamp': None, 'type': 'new_top', 'payload': {}}])
    assert out['meta']['unrecognized_records'] == {
        'item Hologram': 1, 'response_item telepathy': 1, 'event_msg new_event': 1, 'record new_top': 1}
    message = next(w['message'] for w in out['meta']['warnings'] if w['type'] == 'unrecognized_records')
    assert 'item Hologram (1)' in message and 'response_item telepathy (1)' in message and 'new_event' not in message


def test_known_records_carry_no_drift_note(tmp_path):
    out = _read(tmp_path, [*_exec_script(), _item(3, type='Reasoning', id='r'), _event(4, type='token_count', info=None)])
    assert 'unrecognized_records' not in json.dumps(out['meta'])
