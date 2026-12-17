"""Actual stdio and direct MCP requests observe included-directory loss."""
import json
import os
from pathlib import Path

import pytest

pytest.importorskip('mcp')
from test_mcp_expected_errors_back1992 import _run, _text

pytestmark = [pytest.mark.mcp, pytest.mark.component]

_SERVER = '''
import os
from pathlib import Path
from reveal import mcp_server
real = os.scandir

def scandir(path):
    target = Path(path)
    if target.name == 'included_child' and (target.parent / 'deny').exists():
        raise PermissionError(13, 'controlled included child enumeration failure', str(target))
    return real(path)

os.scandir = scandir
mcp_server.main()
'''


def project(tmp_path):
    root = tmp_path / 'project'
    child = root / 'included_child'
    child.mkdir(parents=True)
    (root / 'visible.py').write_text('def visible():\n    return 1\n', encoding='utf-8')
    (child / 'hidden.py').write_text('def hidden():\n    return 2\n', encoding='utf-8')
    return root, child


def arguments(tool, root, entry):
    assert tool == 'reveal_run'
    return {'args': ['calls', str(root), '--callees', entry, '--detail', 'full', '--format', 'json']}


def _check_stdio_loss_and_repair(tmp_path, tool):
    root, child = project(tmp_path)
    marker = root / 'deny'

    async def scenario(session):
        for entry in ('visible', 'hidden'):
            clean = await session.call_tool(tool, arguments(tool, root, entry))
            assert not clean.is_error
        sibling = await session.call_tool('reveal_element', {'path': str(root / 'visible.py'), 'element': 'visible'})
        marker.write_text('deny', encoding='utf-8')
        partial = await session.call_tool(tool, arguments(tool, root, 'visible'))
        assert not partial.is_error
        assert 'controlled included child enumeration failure' in _text(partial)
        assert 'incomplete' in _text(partial).lower()
        answer = json.loads(_text(partial))
        warning, = [w for w in answer['meta']['warnings'] if w.get('unit') == 'directories']
        # calls names the directory relative to its target
        assert warning['count'] == 1 and warning['directories'] == [child.name]
        # visible.py was read, so an entry only the lost directory defines is an incomplete answer, not a failure
        # and not a proof of absence (COMMAND_MODEL 'Total loss', BACK-3019).
        unestablished = await session.call_tool(tool, arguments(tool, root, 'hidden'))
        assert not unestablished.is_error and 'incomplete' in _text(unestablished).lower()
        assert 'controlled included child enumeration failure' in _text(unestablished)
        after = await session.call_tool('reveal_element', {'path': str(root / 'visible.py'), 'element': 'visible'})
        assert after.model_dump() == sibling.model_dump()
        marker.unlink()
        repaired = await session.call_tool(tool, arguments(tool, root, 'hidden'))
        assert not repaired.is_error
        assert 'controlled included child enumeration failure' not in _text(repaired)
        assert 'incomplete' not in _text(repaired).lower()

    _run(tmp_path, scenario, _SERVER)


def test_stdio_clean_loss_repair_and_unaffected_sibling(tmp_path):
    _check_stdio_loss_and_repair(tmp_path, 'reveal_run')


def _check_direct_partial_and_failed(tmp_path, monkeypatch, tool):
    from reveal import mcp_server
    root, child = project(tmp_path)
    real = os.scandir

    def denied(path):
        if Path(path) == child:
            raise PermissionError(13, 'controlled included child enumeration failure', str(child))
        return real(path)

    fn = getattr(mcp_server, tool)
    with monkeypatch.context() as context:
        context.setattr(os, 'scandir', denied)
        partial = fn(**arguments(tool, root, 'visible'))
        assert not isinstance(partial, mcp_server._ToolFailure)
        assert 'controlled included child enumeration failure' in partial
        # visible.py was read: the lost root's entry is unestablished, an incomplete answer (BACK-3019).
        unestablished = fn(**arguments(tool, root, 'hidden'))
        assert not isinstance(unestablished, mcp_server._ToolFailure) and 'incomplete' in unestablished.lower()
    with monkeypatch.context() as context:
        context.setattr(os, 'scandir', lambda path: denied(child) if Path(path) == root else real(path))
        # Nothing read at all is total loss: a public tool failure in reveal's words (BACK-3019, BACK-3020).
        failed = fn(**arguments(tool, root, 'hidden'))
        assert isinstance(failed, mcp_server._ToolFailure) and failed.public
        assert 'Required analysis failed' in failed and 'PermissionError' in failed
    repaired = fn(**arguments(tool, root, 'hidden'))
    assert not isinstance(repaired, mcp_server._ToolFailure)
    assert 'incomplete' not in repaired.lower()


def test_direct_mcp_partial_and_failed_call_walk_are_distinct(tmp_path, monkeypatch):
    _check_direct_partial_and_failed(tmp_path, monkeypatch, 'reveal_run')
