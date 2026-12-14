"""Surface URI and output contracts survive API call admission adoption."""
import json

import pytest

from reveal import api
from test_mcp_declared_outcomes_back1994 import _SERVER
from test_mcp_expected_errors_back1992 import _run, _text

pytestmark = [pytest.mark.mcp, pytest.mark.component]


def _project(tmp_path):
    root = tmp_path / 'project'
    root.mkdir()
    source = root / 'app.py'
    source.write_text('import os\ndef first(cfg: dict):\n    return os.getenv("PRODUCTION_VAR")\n', encoding='utf-8')
    tests = root / 'tests'
    tests.mkdir()
    (tests / 'test_app.py').write_text('import os\nx=os.getenv("TEST_VAR")\n', encoding='utf-8')
    output_failure = tmp_path / 'render_permission'
    output_failure.mkdir()
    (output_failure / 'app.py').write_text('import os\nx=os.getenv("OUTPUT_VAR")\n', encoding='utf-8')

    return root, source, output_failure


@pytest.mark.parametrize('provenance', [False, True])
def test_surface_budget_partial_repair_and_ast_siblings_through_stdio(tmp_path, provenance):
    root, source, output_failure = _project(tmp_path)

    async def scenario(session):
        async def run(noun, path, *flags):
            extra = ['--format', 'json', '--provenance'] if provenance else []
            return await session.call_tool('reveal_run', {'args': [noun, path.as_posix(), *flags, *extra]})

        async def query(*flags, path=root):
            return await run('surface', path, *flags)

        filtered = await query('--kind', 'env', '--tests', 'exclude')
        assert not filtered.is_error and 'PRODUCTION_VAR' in _text(filtered)
        assert 'TEST_VAR' not in _text(filtered)
        if provenance:
            answer = json.loads(_text(filtered))
            expected = api.query('surface', root.as_posix(), kind='env', tests='exclude')
            assert answer['type'] == 'surface_scan'
            assert answer['surfaces'] == expected['surfaces']
            assert answer['total'] == expected['total'] == 1
        budget = await query('--kind', 'env', '--limit', '1')  # limit caps each category, in JSON and text
        assert not budget.is_error
        if provenance:
            answer = json.loads(_text(budget))
            assert answer['type'] == 'surface_scan' and answer['total'] == 2
            assert len(answer['surfaces']['env']) == 1
        else:
            assert 'showing 1 of 2' in _text(budget)
            assert ('PRODUCTION_VAR' in _text(budget)) != ('TEST_VAR' in _text(budget))
        for path, flags in ((root / 'absent', ['--kind', 'env']), (root, ['--view', 'dir', '--dir-depth=-1'])):
            failed = await query(*flags, path=path)
            assert failed.is_error and _text(failed).strip()
        broken = root / 'broken.py'
        broken.write_text('def broken(:\n', encoding='utf-8')
        partial = await query('--kind', 'env')
        assert not partial.is_error and 'PRODUCTION_VAR' in _text(partial)
        assert 'incomplete' in _text(partial).lower()
        if provenance:
            assert json.loads(_text(partial))['unparsed_files']
        broken.unlink()
        source.write_text(source.read_text(encoding='utf-8').replace('PRODUCTION_VAR', 'FRESH_VAR'), encoding='utf-8')
        fresh = await query('--kind', 'env', '--tests', 'exclude')
        assert not fresh.is_error and 'FRESH_VAR' in _text(fresh)
        assert 'PRODUCTION_VAR' not in _text(fresh) and 'incomplete' not in _text(fresh).lower()
        failed_output = await query('--kind', 'env', path=output_failure)
        assert failed_output.is_error and 'PUBLIC_RENDER_PERMISSION' in _text(failed_output)
        for flags in (['--where', 'name=absent'], ['--view', 'dict-heatmap'], ['--view', 'dict-schemas'],
                      ['--reveal-type', 'cfg']):
            sibling = await run('ast', root, *flags)
            assert not sibling.is_error and 'incomplete' not in _text(sibling).lower()

    _run(tmp_path, scenario, _SERVER)


@pytest.mark.until_cut
@pytest.mark.parametrize('provenance', [False, True])
def test_surface_uri_budget_partial_repair_and_ast_siblings_through_stdio(tmp_path, provenance):
    root, source, output_failure = _project(tmp_path)

    async def scenario(session):
        async def query(query_string, path=root):
            return await session.call_tool('reveal_query', {
                'uri': f'surface://{path.as_posix()}?{query_string}', 'provenance': provenance})

        filtered = await query('type=env&source_only=true')
        assert not filtered.is_error and 'PRODUCTION_VAR' in _text(filtered)
        assert 'TEST_VAR' not in _text(filtered)
        if provenance:
            answer = json.loads(_text(filtered))
            expected = api.query(f'surface://{root.as_posix()}?type=env&source_only=true')
            assert answer['type'] == 'surface_scan'
            assert answer['surfaces'] == expected['surfaces']
            assert answer['total'] == expected['total'] == 1
        budget = await query('type=env&top=1')  # a one-row text cap; top=0 is uncapped (BACK-2654 Caps row)
        assert not budget.is_error
        if provenance:
            answer = json.loads(_text(budget))
            assert answer['type'] == 'surface_scan' and answer['total'] == 2
            assert len(answer['surfaces']['env']) == 2
        else:
            assert 'Showing top 1' in _text(budget) and '1 more' in _text(budget)
            assert ('PRODUCTION_VAR' in _text(budget)) != ('TEST_VAR' in _text(budget))
        for path, query_string in ((root / 'absent', 'type=env'), (root, 'depth=-1')):
            failed = await query(query_string, path)
            assert failed.is_error and _text(failed).strip()
        broken = root / 'broken.py'
        broken.write_text('def broken(:\n', encoding='utf-8')
        partial = await query('type=env')
        assert not partial.is_error and 'PRODUCTION_VAR' in _text(partial)
        assert 'incomplete' in _text(partial).lower()
        if provenance:
            assert json.loads(_text(partial))['unparsed_files']
        broken.unlink()
        source.write_text(source.read_text(encoding='utf-8').replace('PRODUCTION_VAR', 'FRESH_VAR'), encoding='utf-8')
        fresh = await query('type=env&source_only=true')
        assert not fresh.is_error and 'FRESH_VAR' in _text(fresh)
        assert 'PRODUCTION_VAR' not in _text(fresh) and 'incomplete' not in _text(fresh).lower()
        failed_output = await query('type=env', output_failure)
        assert failed_output.is_error and 'PUBLIC_RENDER_PERMISSION' in _text(failed_output)
        for query_string in ('name=absent', 'show=dict-heatmap', 'show=dict-schemas', 'reveal_type=cfg'):
            sibling = await session.call_tool('reveal_query', {
                'uri': f'ast://{root.as_posix()}?{query_string}', 'provenance': provenance})
            assert not sibling.is_error and 'incomplete' not in _text(sibling).lower()

    _run(tmp_path, scenario, _SERVER)
