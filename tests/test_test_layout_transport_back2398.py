"""Selected policy failures keep their typed transport outcome.

Each noun is asked on its current spelling (``api.query(NOUN, PATH, **flags)``, ``reveal NOUN PATH --flags``,
``reveal_run([...])``); the retired URI of the same request answers the same until the cut (BACK-2938).
"""
import pytest

from conftest import _run_reveal_direct, without_request_notes
from reveal.api import query
from reveal.errors import RequestValidationError


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv('REVEAL_DISK_CACHE', '0')
    monkeypatch.delenv('REVEAL_NO_CONFIG', raising=False)
    monkeypatch.delenv('REVEAL_CONFIG', raising=False)
    (tmp_path / 'pyproject.toml').write_text('[project]\nname="transport"\n', encoding='utf-8')
    (tmp_path / 'app.py').write_text('import os\n', encoding='utf-8')
    return tmp_path


# The retired URI (scheme, query string) -> its current request (noun, CLI flags, api.query keywords).
REQUESTS = {
    ('imports', ''): ('imports', [], {}),
    ('overview', ''): ('overview', [], {}),
    ('surface', 'source_only=true'): ('surface', ['--tests', 'exclude'], {'tests': 'exclude'}),
    ('patches', ''): ('patches', [], {}),
    ('testability', ''): ('patches', ['--view', 'pressure'], {'view': 'pressure'}),
    ('stats', 'hotspots=true&tests=exclude'): ('metrics', ['--view', 'hotspots', '--tests', 'exclude'],
                                               {'view': 'hotspots', 'tests': 'exclude'}),
}
SPELLINGS = ['current', pytest.param('uri', marks=pytest.mark.until_cut)]


def _asked(project, request, spelling):
    """The request on *spelling*: an api.query thunk and the CLI words."""
    if spelling == 'uri':
        uri = f'{request[0]}://{project}?{request[1]}'
        return (lambda: query(uri)), [uri]
    noun, flags, keywords = REQUESTS[request]
    return (lambda: query(noun, str(project), **keywords)), [noun, str(project), *flags]


def _cases(schemes):
    return [request for request in REQUESTS if request[0] in schemes]


@pytest.mark.parametrize('spelling', SPELLINGS)
@pytest.mark.parametrize('request_', _cases(('imports', 'overview', 'surface', 'patches', 'testability', 'stats')),
                         ids=lambda request: request[0])
def test_malformed_selected_policy_is_invalid_request(project, request_, spelling):
    (project / '.reveal.yaml').write_text('test_layout:\n  additional_paths: [../escape]\n', encoding='utf-8')
    api_call, words = _asked(project, request_, spelling)
    with pytest.raises(RequestValidationError, match='test_layout'):
        api_call()
    result = _run_reveal_direct(*words, '--format', 'json')
    assert result.returncode == 2, result.stderr
    assert 'test_layout' in result.stderr


@pytest.mark.parametrize('spelling', SPELLINGS)
@pytest.mark.parametrize('request_', _cases(('imports', 'overview', 'stats')), ids=lambda request: request[0])
def test_required_config_syntax_failure_remains_operational(project, request_, spelling):
    from reveal.errors import ConfigLoadError as ConfigFailure  # test_layout's own failure included
    (project / '.reveal.yaml').write_text('test_layout: [\n', encoding='utf-8')
    api_call, words = _asked(project, request_, spelling)
    with pytest.raises(ConfigFailure, match='ParserError'):
        api_call()
    result = _run_reveal_direct(*words, '--format', 'json')
    assert result.returncode == 3, result.stderr
    assert 'ParserError' in result.stderr


# The MCP scenario's requests: (reveal_run args after the path, the retired reveal_query URI's scheme and query string).
_MCP_REQUESTS = [(['patches'], 'patches', ''), (['patches', '--view', 'pressure'], 'testability', ''),
                 (['surface', '--tests', 'exclude'], 'surface', 'source_only=true'),
                 (['metrics', '--view', 'hotspots', '--tests', 'exclude', '--churn', 'off'], 'metrics',
                  'hotspots=true&tests=exclude&churn=false')]


@pytest.mark.parametrize('spelling', SPELLINGS)
def test_registered_mcp_keeps_selected_policy_and_failure_diagnostics(project, spelling):
    import json
    pytest.importorskip('mcp')
    from test_mcp_expected_errors_back1992 import _run, _text
    (project / '.reveal.yaml').write_text('test_layout:\n  additional_paths: [helpers]\n', encoding='utf-8')

    (project / 'helpers').mkdir()
    (project / 'helpers' / 'probe.py').write_text(
        'from unittest.mock import patch\npatch("app.target")\n', encoding='utf-8')

    async def ask(session, args, scheme, params):
        if spelling == 'uri':
            return await session.call_tool('reveal_query', {'uri': f'{scheme}://{project}?{params}', 'provenance': True})
        noun, *flags = args
        return await session.call_tool('reveal_run', {'args': [noun, str(project), *flags, '--format', 'json',
                                                               '--provenance']})

    async def scenario(session):
        for args, scheme, params in _MCP_REQUESTS:
            supported = await ask(session, args, scheme, params)
            assert not supported.is_error, _text(supported)
            payload = json.loads(_text(supported))
            assert payload['test_scope']['additional_paths'] == ['helpers']
            if scheme == 'patches':
                assert payload['total_uses'] == payload['test_scope']['files_scanned'] == 1
            elif scheme == 'testability':
                assert payload['summary']['total_patch_uses'] == payload['test_scope']['files_scanned'] == 1
        (project / '.reveal.yaml').write_text('test_layout:\n  additional_paths: [../escape]\n', encoding='utf-8')
        invalid = await ask(session, ['imports'], 'imports', '')
        assert invalid.is_error and 'test_layout' in _text(invalid)
        (project / '.reveal.yaml').write_text('test_layout: [\n', encoding='utf-8')
        failed = await ask(session, ['imports'], 'imports', '')
        assert failed.is_error and 'ParserError' in _text(failed)

    _run(project, scenario)


@pytest.mark.parametrize('spelling', SPELLINGS)
def test_configured_overview_map_counts_and_diagnostics_match_cli_api_mcp(project, spelling):
    import json
    pytest.importorskip('mcp')
    from test_mcp_expected_errors_back1992 import _run, _text
    (project / '.reveal.yaml').write_text('test_layout:\n  additional_paths: [helpers]\n', encoding='utf-8')
    (project / 'helpers').mkdir()
    (project / 'helpers' / 'worker.py').write_text('import core\n', encoding='utf-8')
    (project / 'core.py').write_text('VALUE=1\n', encoding='utf-8')
    (project / 'app.py').write_text('import core\n', encoding='utf-8')
    api_call, words = _asked(project, ('overview', ''), spelling)
    expected = api_call()
    assert expected['map_status'] == 'complete'
    assert expected['map']['entrypoints']['rows'] == [{'file': 'app.py', 'fan_out': 1, 'is_test': False, 'test_only_importers': 0}]
    assert expected['map']['fan_in']['rows'] == [{'file': 'core.py', 'fan_in': 2, 'fan_out': 0}]
    scope = expected['map']['rules']['edge_rule']['test_scope']
    assert scope['observed']['scanned_files'] == 3
    assert scope['observed']['test_support_matches'] == 1
    cli = _run_reveal_direct(*words, '--format', 'json')
    assert cli.returncode == 0, cli.stderr
    assert json.loads(cli.stdout)['map'] == expected['map']

    async def scenario(session):
        if spelling == 'uri':
            result = await session.call_tool('reveal_query', {'uri': words[0], 'provenance': True})
        else:
            result = await session.call_tool('reveal_run', {'args': [*words, '--format', 'json', '--provenance']})
        assert not result.is_error, _text(result)
        payload = json.loads(_text(result))
        assert payload['map'] == expected['map']
        # each transport says its request note in its own form (BACK-2716)
        payload, expected_meta = without_request_notes(payload), without_request_notes(expected)
        assert payload.get('meta', {}).get('warnings', []) == expected_meta.get('meta', {}).get('warnings', [])
        assert payload.get('meta', {}).get('errors', []) == expected_meta.get('meta', {}).get('errors', [])

    _run(project, scenario)
