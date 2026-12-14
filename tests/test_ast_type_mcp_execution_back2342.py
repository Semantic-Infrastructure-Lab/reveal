"""Type source loss and recovery cross the actual SDK request boundary."""
import json

import pytest

from test_mcp_expected_errors_back1992 import _run, _text

pytestmark = [pytest.mark.mcp, pytest.mark.component]
SOURCE = 'def first(target: dict):\n    return target["key"]\n'


def _ast(session, path, flags, provenance):
    """``reveal ast PATH FLAGS`` through reveal_run; with provenance, its JSON answer and manifest."""
    extra = ['--format', 'json', '--provenance'] if provenance else []
    return session.call_tool('reveal_run', {'args': ['ast', path.as_posix(), *flags, *extra]})


@pytest.mark.parametrize('provenance', [False, True])
def test_real_recovered_tree_absence_and_repair_through_stdio(tmp_path, provenance):
    path = tmp_path / 'app.py'
    path.write_text(SOURCE + '\ndef broken(:\n', encoding='utf-8')

    async def scenario(session):
        async def query(variable='target'):
            return await _ast(session, tmp_path, ['--reveal-type', variable], provenance)

        for variable in ('target', 'absent'):
            recovered = await query(variable)
            assert not recovered.is_error
            assert 'incomplete' in _text(recovered).lower()
            if variable == 'target':
                assert 'first' in _text(recovered)
            if provenance:
                answer = json.loads(_text(recovered))
                assert answer['type'] == 'ast_reveal_type'
                assert 'confidence' not in answer['meta']
                assert bool(answer['results']) is (variable == 'target')
        path.write_text(SOURCE, encoding='utf-8')
        restored = await query()
        assert not restored.is_error and 'first' in _text(restored)
        assert 'incomplete' not in _text(restored).lower()
        path.write_text(SOURCE.replace('first', 'fresh'), encoding='utf-8')
        fresh = await query()
        assert not fresh.is_error and 'fresh' in _text(fresh)
        assert 'first' not in _text(fresh)
        absent = await query('absent')  # no occurrence on a complete search: rule 9's usage error (BACK-2613 Q6)
        assert absent.is_error and "'absent' has no occurrence" in _text(absent)
        assert 'incomplete' not in _text(absent).lower()
        for control in (['--where', 'name=absent'], ['--view', 'dict-heatmap'], ['--view', 'dict-schemas']):
            sibling = await _ast(session, tmp_path, control, provenance)
            assert not sibling.is_error and 'incomplete' not in _text(sibling).lower()
        foreign = tmp_path / 'foreign.js'
        foreign.write_text('function foreign(target) { return target; }\n', encoding='utf-8')
        advisory = await _ast(session, foreign, ['--reveal-type', 'target'], provenance)
        assert not advisory.is_error and 'incomplete' not in _text(advisory).lower()
        if provenance:
            assert json.loads(_text(advisory))['meta']['confidence'] == 1.0
        for target, flags in ((tmp_path / 'missing', []), (tmp_path, ['--where', 'name~=['])):
            invalid = await _ast(session, target, ['--reveal-type', 'target', *flags], provenance)
            assert invalid.is_error and _text(invalid).strip()

    _run(tmp_path, scenario)


@pytest.mark.parametrize('provenance', [False, True])
def test_actual_type_reader_loss_zero_survivor_and_restoration_through_stdio(tmp_path, provenance):
    path = tmp_path / 'blocked.py'
    path.write_text(SOURCE, encoding='utf-8')
    marker = tmp_path / 'deny-reader'
    marker.touch()
    code = '''
import builtins
from pathlib import Path
from reveal import mcp_server
original = builtins.open
def opened(file, *args, **kwargs):
    if isinstance(file, (str, Path)):
        path = Path(file)
        if path.name == 'blocked.py' and (path.parent / 'deny-reader').exists():
            (path.parent / 'reader-denied').touch()
            raise PermissionError('TYPE_READER_DENIED')
    return original(file, *args, **kwargs)
builtins.open = opened
mcp_server.main()
'''

    async def scenario(session):
        async def query():
            return await _ast(session, tmp_path, ['--reveal-type', 'target'], provenance)

        failed = await query()
        assert (tmp_path / 'reader-denied').exists()
        assert failed.is_error, _text(failed)
        (tmp_path / 'healthy.py').write_text('VALUE = 1\n', encoding='utf-8')
        partial = await query()
        assert not partial.is_error and 'incomplete' in _text(partial).lower()
        if provenance:
            assert json.loads(_text(partial))['results'] == []
        marker.unlink()
        restored = await query()
        assert not restored.is_error and 'first' in _text(restored)
        assert 'incomplete' not in _text(restored).lower()
        path.write_text(SOURCE.replace('first', 'fresh'), encoding='utf-8')
        fresh = await query()
        assert not fresh.is_error and 'fresh' in _text(fresh)
        assert 'first' not in _text(fresh)

    _run(tmp_path, scenario, code)
