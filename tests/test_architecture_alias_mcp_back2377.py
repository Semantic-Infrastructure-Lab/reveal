"""Ordinary architecture alias qualification through the real SDK stdio tool.

The ``architecture://`` alias (``reveal_query``) is refused. The answers it protected are checked on the current
spelling, ``reveal_run(['overview', PATH, ...])``: a bounded map, and partial and failed outcomes that survive a
field projection.
"""

import json

import pytest

from conftest import is_request_note, is_tool_note

pytest.importorskip('mcp')

from test_mcp_expected_errors_back1992 import _run, _text  # noqa: E402

pytestmark = [pytest.mark.mcp, pytest.mark.component]


def make_project(root):
    for number in range(7):
        folder = root / f'pkg{number}'
        folder.mkdir(parents=True)
        (folder / 'module.py').write_text('VALUE = 1\n', encoding='utf-8')
    return root


def retirement_notes(body):
    """The answer's own retirement notes: the canonical URI's request note (BACK-2716) is not the alias's."""
    return [warning for warning in body.get('meta', {}).get('warnings', [])
            if warning.get('code') == 'retired_spelling' and not (is_request_note(warning) or is_tool_note(warning))]


def _overview_words(root, *flags):
    return ['overview', root.as_posix(), *flags, '--format', 'json', '--provenance']


def test_overview_through_reveal_run_returns_a_bounded_map_and_no_note(tmp_path):
    root = make_project(tmp_path / 'project space & percent%')

    async def scenario(session):
        # No flag: the default cap of 5; --limit 0 is no cap (top=0 showed no rows); --limit N returns N.
        for flags, returned in (((), 5), (('--limit', '0'), 7), (('--limit', '1'), 1), (('--limit', '2'), 2)):
            response = await session.call_tool('reveal_run', {'args': _overview_words(root, *flags)})
            assert not response.is_error, _text(response)
            body = json.loads(_text(response))
            assert body['type'] == 'overview' and body['map_status'] == 'complete'
            assert body['scope']['total_code_files'] == 7
            components = body['map']['components']
            assert components['total'] == 7 and components['returned'] == returned
            assert components['omitted'] == 7 - returned
            assert [row['component'] for row in components['rows']] == [f'pkg{n}' for n in range(returned)]
            assert all(body['map'][name]['returned'] <= returned
                       for name in ('fan_in', 'entrypoints', 'components', 'cycles'))
            assert retirement_notes(body) == [] and 'facts' not in body and 'risks' not in body

    _run(tmp_path, scenario)


_RUN_LOSS_SERVER = '''
from pathlib import Path
from reveal import mcp_server
from reveal.analyzers.imports import service

original_scope = service.path_scope
original_analyze = service.analyze

def scoped(root, **kwargs):
    if Path(root).name.startswith('capped'):
        kwargs['cap'] = 2
    return original_scope(root, **kwargs)

def analyze(scope, **kwargs):
    if Path(scope.root).name.startswith('failed'):
        raise OSError('required graph service unavailable')
    return original_analyze(scope, **kwargs)

service.path_scope = scoped
service.analyze = analyze
mcp_server.main()
'''


def test_overview_through_reveal_run_preserves_partial_and_failed_outcomes_after_projection(tmp_path):
    roots = {name: make_project(tmp_path / name)
             for name in ('healthy-fields', 'capped', 'capped-fields', 'failed', 'failed-fields')}

    async def scenario(session):
        async def run(name, *flags):
            fields = ('--fields', 'path') if name.endswith('-fields') else ()
            return await session.call_tool('reveal_run', {'args': _overview_words(roots[name], *flags, *fields)})

        healthy = await run('healthy-fields', '--limit', '1')
        assert not healthy.is_error, _text(healthy)
        selected = json.loads(_text(healthy))
        assert selected['type'] == 'overview' and selected['path'] == roots['healthy-fields'].as_posix()
        assert 'map' not in selected and retirement_notes(selected) == []

        capped = await run('capped', '--limit', '1')
        # Useful partial orientation exits incomplete but is not an MCP failure.
        assert not capped.is_error, _text(capped)
        partial = json.loads(_text(capped))
        assert partial['type'] == 'overview' and partial['map_status'] == 'incomplete'
        assert partial['scope']['total_code_files'] == 7
        assert partial['map']['metadata']['scan_budget'] == {
            'scope': 'scan', 'limit': 2, 'total': 3, 'returned': 2, 'exact': False, 'capped': True}
        # top=0 showed no rows; --limit 1 shows the one component the capped scan's two files support.
        counts = {name: {key: partial['map'][name][key] for key in ('total', 'returned', 'omitted')}
                  for name in ('fan_in', 'entrypoints', 'components', 'cycles')}
        assert counts == {'fan_in': {'total': 0, 'returned': 0, 'omitted': 0},
                          'entrypoints': {'total': 0, 'returned': 0, 'omitted': 0},
                          'components': {'total': 2, 'returned': 1, 'omitted': 1},
                          'cycles': {'total': 0, 'returned': 0, 'omitted': 0}}
        assert len(partial['map']['components']['rows']) == 1
        assert any(warning['type'] == 'scan_capped' for warning in partial['meta']['warnings'])
        assert retirement_notes(partial) == []

        projected = await run('capped-fields', '--limit', '1')
        assert not projected.is_error, _text(projected)
        selected = json.loads(_text(projected))
        assert selected['type'] == 'overview' and 'map' not in selected
        assert selected['path'] == roots['capped-fields'].as_posix()
        assert any(warning['type'] == 'scan_capped' for warning in selected['meta']['warnings'])
        assert retirement_notes(selected) == []

        for name in ('failed', 'failed-fields'):
            failure = await run(name, '--limit', '1')
            assert failure.is_error, (name, _text(failure))
            assert _text(failure).strip()
            assert '"map_status": "complete"' not in _text(failure)
            # Scope-only operation never requested the broken required graph.
            scope_only = await run(name, '--imports', 'off')
            assert not scope_only.is_error, _text(scope_only)
            body = json.loads(_text(scope_only))
            assert body['type'] == 'overview' and retirement_notes(body) == []
            if not name.endswith('-fields'):
                assert body['map_status'] == 'not_requested' and body['map'] is None

    _run(tmp_path, scenario, code=_RUN_LOSS_SERVER)
