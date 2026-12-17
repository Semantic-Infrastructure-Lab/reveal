"""BACK-2878: an answer reveal fails only because its evidence is incomplete keeps reveal's own words on MCP and in
the Python API.

``calls`` that found nothing while a file did not fully parse: MCP answered "Internal error executing tool" and api.query
"Required analysis or output failed". Since the total-loss rule (COMMAND_MODEL 'Total loss', Scott 2026-12-16,
BACK-3019) the files were read, so it is an incomplete zero on every transport: the answer, with its warning naming
the file, never a masked failure.
``overview --against`` did the same on MCP for a ref that names nothing (CLI exit 2) and for an unavailable comparison
(exit 3).
"""
import json
import os
import subprocess
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from conftest import _run_reveal_direct
from reveal import api, mcp_server
from reveal.errors import AnalysisFailedError, RequestValidationError

pytestmark = pytest.mark.mcp

PREFIX = 'reveal error: '


def _git(root, *args):
    subprocess.run(['git', '-c', 'user.email=t@example.com', '-c', 'user.name=t', '-c', 'commit.gpgsign=false', *args],
                   cwd=root, check=True, capture_output=True)


@pytest.fixture
def broken(tmp_path, monkeypatch):
    (tmp_path / 'src').mkdir()
    (tmp_path / 'src' / 'a.py').write_text('def x():\n    pass\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    _git(tmp_path, 'init', '-q', '-b', 'main')
    _git(tmp_path, 'add', '-A')
    _git(tmp_path, 'commit', '-qm', 'init')
    (tmp_path / 'src' / 'broken.py').write_text('def broken(:\n', encoding='utf-8')
    return tmp_path


def _tool_error(tool, **arguments):
    with pytest.raises(ToolError) as raised:
        mcp_server.mcp._tool_manager._tools[tool].fn(**arguments)
    text = str(raised.value)
    assert 'Internal error' not in text and 'Traceback' not in text, text
    return text


def _run(**arguments):
    return mcp_server.mcp._tool_manager._tools['reveal_run'].fn(**arguments)


@pytest.mark.parametrize('tool, arguments', [
    ('reveal_run', {'args': ['calls', 'src', '--callers', 'x']}),
], ids=['run'])
def test_calls_with_nothing_found_and_a_parse_gap_says_so(broken, tool, arguments):
    assert _run_reveal_direct('calls', 'src', '--callers', 'x').returncode == 3
    text = mcp_server.mcp._tool_manager._tools[tool].fn(**arguments)
    assert not text.startswith('[reveal error'), text
    assert 'incomplete' in text.lower() and 'broken.py' in text, text


def test_calls_in_json_mode_is_the_clis_document(broken):
    run = _run_reveal_direct('calls', 'src', '--callers', 'x', '--format', 'json')
    assert run.returncode == 3
    document = json.loads(_run(args=['calls', 'src', '--callers', 'x', '--format', 'json']))
    assert document == json.loads(run.stdout)
    assert 'error' not in document and document['total_callers'] == 0


def test_api_calls_incomplete_zero_is_marked_not_raised(broken):
    result = api.query('calls', 'src', callers='x')
    warnings = result['meta']['warnings']
    assert result['total_callers'] == 0
    assert any(w['type'] == 'analysis_incomplete' for w in warnings)
    assert any('broken.py' in w.get('message', '') for w in warnings)


def test_total_loss_is_a_public_tool_error_in_reveals_words(tmp_path, monkeypatch):
    """Nothing read at all is total loss: a tool error whose text is reveal's, naming the lost directory (BACK-3020)."""
    (tmp_path / 'src' / 'lost').mkdir(parents=True)
    (tmp_path / 'src' / 'lost' / 'a.py').write_text('def x():\n    pass\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    real_scandir = os.scandir

    def scandir(path):
        if Path(path).name == 'lost':
            raise PermissionError(13, 'controlled calls total loss', str(path))
        return real_scandir(path)

    monkeypatch.setattr(os, 'scandir', scandir)
    assert _run_reveal_direct('calls', 'src', '--callers', 'x').returncode == 3
    text = _tool_error('reveal_run', args=['calls', 'src', '--callers', 'x'])
    assert text.startswith(PREFIX + 'Required analysis failed: no required input could be analyzed'), text
    assert 'lost' in text and 'PermissionError' in text, text
    with pytest.raises(AnalysisFailedError) as raised:
        api.query('calls', 'src', callers='x')
    assert str(raised.value) == text.removeprefix(PREFIX)


def test_calls_with_a_caller_found_still_answers(broken):
    (broken / 'src' / 'a.py').write_text('def x():\n    pass\n\ndef y():\n    x()\n', encoding='utf-8')
    text = mcp_server.mcp._tool_manager._tools['reveal_run'].fn(args=['calls', 'src', '--callers', 'x'])
    assert 'Total:      1' in text and 'broken.py' in text


def test_overview_against_a_missing_ref_names_it(broken):
    assert _run_reveal_direct('overview', '.', '--against', 'nosuchref').returncode == 2
    assert 'Cannot resolve ref: nosuchref' in _tool_error('reveal_run', args=['overview', '.', '--against', 'nosuchref'])
    with pytest.raises(RequestValidationError, match='Cannot resolve ref: nosuchref'):
        api.query('overview', '.', against='nosuchref')


def test_overview_against_unavailable_says_why(broken):
    assert _run_reveal_direct('overview', '.', '--against', 'main').returncode == 3
    text = _tool_error('reveal_run', args=['overview', '.', '--against', 'main'])
    assert 'Architecture comparison unavailable' in text and 'broken.py' in text, text


def test_control_an_unexpected_crash_stays_masked(broken, monkeypatch):
    from reveal.adapters.calls.adapter import CallsAdapter

    def crash(self, *args, **kwargs):
        raise ValueError('secret internal detail')

    monkeypatch.setattr(CallsAdapter, 'get_structure', crash)
    with pytest.raises(ToolError) as raised:
        mcp_server.mcp._tool_manager._tools['reveal_run'].fn(args=['calls', 'src', '--callers', 'x'])
    assert 'secret internal detail' not in str(raised.value)
