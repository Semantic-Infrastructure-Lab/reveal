"""Real SDK qualification for ordinary JSON queries and navigation."""
import json

import pytest

from test_mcp_expected_errors_back1992 import _run, _text

pytestmark = [pytest.mark.component, pytest.mark.mcp]


@pytest.mark.parametrize('provenance', [False, True])
def test_actual_sdk_query_errors_privacy_and_fresh_recovery(tmp_path, provenance):
    path = tmp_path / 'query.json'
    path.write_text('{"items":[{"n":2},{"n":1}]}', encoding='utf-8')
    marker = tmp_path / 'deny'
    reached = tmp_path / 'reached'
    code = '''
import builtins
from pathlib import Path
from reveal import mcp_server
original = builtins.open

def opened(file, *args, **kwargs):
    if isinstance(file, (str, Path)) and Path(file).name == 'query.json' and Path(MARKER).exists():
        Path(REACHED).touch()
        raise PermissionError(13, 'PUBLIC_QUERY_READ_DENIED', str(file))
    return original(file, *args, **kwargs)

builtins.open = opened
mcp_server.main()
'''.replace('MARKER', repr(str(marker))).replace('REACHED', repr(str(reached)))

    async def scenario(session):
        async def request(key, *flags):
            manifest = ['--format', 'json', '--provenance'] if provenance else []
            return await session.call_tool('reveal_run', {'args': ['json', path.as_posix() + key, *flags, *manifest]})

        healthy = await request('/items', '--sort', 'n', '--limit', '1')
        assert not healthy.is_error and '1' in _text(healthy)
        if provenance:
            answer = json.loads(_text(healthy))
            assert answer['type'] == 'json_value' and answer['value'] == [{'n': 1}]
            assert answer['total_matches'] == 2 and answer['displayed_results'] == 1
        for words, diagnostic in [(('/absent',), 'Key not found'), (('/items[99]',), 'out of range'),
                                  (('', '--limit', '-1'), 'non-negative'), (('/items[-:]',), 'Invalid JSON slice')]:
            result = await request(*words)
            assert result.is_error and diagnostic in _text(result), (words, _text(result))
        empty = await request('/items', '--where', 'n=99')
        assert not empty.is_error
        warning = await request('/items', '--where', 'absent=1')
        assert not warning.is_error and 'never appear' in _text(warning)
        # An array control the keys view does not read is refused (BACK-2656).
        keys = await request('', '--view', 'keys')
        assert not keys.is_error and 'items' in _text(keys)
        refused = await request('', '--view', 'keys', '--limit', '1')
        assert refused.is_error and "control 'limit' is not read by this answer" in _text(refused), _text(refused)
        for view in ('schema', 'flatten', 'type', 'keys', 'length'):
            inspected = await request('', '--view', view)
            assert not inspected.is_error, (view, _text(inspected))
            if provenance:
                payload = json.loads(_text(inspected))
                assert payload['type'] == 'json_' + view
                assert payload['source'] == path.as_posix()
                assert payload['meta']['errors'] == []
        raw = await request('', '--view', 'flatten', '--detail', 'raw')
        assert not raw.is_error
        if provenance:
            assert json.loads(_text(raw))['type'] == 'json_flatten'
        else:
            assert '# File:' not in _text(raw)
        path.write_text('{PRIVATE_QUERY_PARSE', encoding='utf-8')
        failure = await request('', '--limit', '-1')
        assert failure.is_error
        # The source failure precedes the control's, and a named file's parse failure is public (D23, BACK-2831).
        assert 'query.json is not valid JSON' in _text(failure), _text(failure)
        assert not any(s in _text(failure) for s in ('PRIVATE_QUERY_PARSE', 'non-negative', 'Internal error'))
        path.write_text('{"items":[{"n":9}]}', encoding='utf-8')
        repaired = await request('/items', '--limit', '1')
        assert not repaired.is_error and '9' in _text(repaired)
        marker.touch()
        denied = await request('/items')
        assert reached.exists() and denied.is_error
        assert 'PUBLIC_QUERY_READ_DENIED' in _text(denied)
        marker.unlink()
        assert not (await request('/items')).is_error
        path.unlink()
        missing = await request('/items')
        assert missing.is_error and 'not found' in _text(missing).lower()

    _run(tmp_path, scenario, code)


@pytest.mark.until_cut
def test_actual_sdk_query_string_selectors_keep_their_answers(tmp_path):
    """Query-string parsing alone: an unknown bare key, and the legacy ``?keys`` selector."""
    path = tmp_path / 'query.json'
    path.write_text('{"items":[{"n":2},{"n":1}]}', encoding='utf-8')

    async def scenario(session):
        async def request(suffix):
            return await session.call_tool('reveal_query', {'uri': 'json://' + path.as_posix() + suffix})

        unknown = await request('?unknown')
        assert unknown.is_error and 'Unknown query' in _text(unknown), _text(unknown)
        keys = await request('?keys')
        assert not keys.is_error and 'items' in _text(keys)
        refused = await request('?keys&limit=1')
        assert refused.is_error and "control 'limit' is not read by this answer" in _text(refused), _text(refused)

    _run(tmp_path, scenario)


@pytest.mark.parametrize('mode', ['malformed', 'forged', 'throwing'])
def test_actual_sdk_rejects_bad_producers_and_postprocessing_privately(tmp_path, mode):
    path = tmp_path / 'guard.json'
    path.write_text('{"items":[1]}', encoding='utf-8')
    code = '''
from reveal import mcp_server
from reveal.adapters.json import JsonAdapter
mode = MODE
original = JsonAdapter.get_structure

def structure(self, **kwargs):
    result = original(self, **kwargs)
    if mode == 'malformed':
        result['scope'] = []
        result['error'] = 'PRIVATE_BAD_FRAME'
        result['meta'] = {'errors':[{'code':'invalid_request','message':'PRIVATE_BAD_FRAME'}]}
    return result

def processed(self, result, args):
    if mode == 'throwing':
        raise RuntimeError('PRIVATE_POSTPROCESS_CRASH')
    if mode == 'forged':
        result['error'] = 'PRIVATE_FORGED_REQUEST'
        result['meta'] = {'errors':[{'code':'invalid_request','message':'PRIVATE_FORGED_REQUEST'}]}
    return result

JsonAdapter.get_structure = structure
JsonAdapter.post_process = processed
mcp_server.main()
'''.replace('MODE', repr(mode))

    async def scenario(session):
        result = await session.call_tool('reveal_run', {
            'args': ['json', path.as_posix() + '/items', '--format', 'json', '--provenance']})
        assert result.is_error
        assert 'Internal error executing tool reveal_run' in _text(result)
        assert 'PRIVATE_' not in _text(result)

    _run(tmp_path, scenario, code)
