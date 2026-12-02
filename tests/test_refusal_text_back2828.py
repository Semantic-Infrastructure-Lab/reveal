"""BACK-2828: refusals read as reveal's own words on every transport.

A control with choices refused as a Python tuple (``view must be one of ('boundary', 'effects', ...)``), and the main
parser took its name from ``sys.argv[0]``, so an argparse error through MCP ``reveal_run`` said ``usage: - [options]``
and ``Full flag reference: - --help`` (``reveal-mcp`` or ``__main__.py`` elsewhere).
"""
import inspect
import subprocess
import sys

import pytest


@pytest.fixture
def src(tmp_path):
    (tmp_path / 'app.py').write_text("def main():\n    return 1\n", encoding='utf-8')
    return tmp_path


def _cli(cwd, *args):
    return subprocess.run([sys.executable, '-m', 'reveal', *args], capture_output=True, text=True,
                          encoding='utf-8', cwd=cwd)


def test_choices_read_as_a_list_not_a_tuple(src):
    proc = _cli(src, 'app.py', 'main', '--view', 'nope')
    assert proc.returncode == 2
    assert 'view must be one of boundary, effects, flow, exits' in proc.stderr
    assert "('" not in proc.stderr


def test_parser_error_names_reveal_under_python_m(src):
    proc = _cli(src, 'app.py', '--frobnicate')
    assert proc.returncode == 2
    assert 'usage: reveal ' in proc.stderr and 'reveal --help' in proc.stderr
    assert '__main__' not in proc.stderr


def test_mcp_reveal_run_parser_error_names_reveal(src, monkeypatch):
    pytest.importorskip('mcp')
    from reveal import mcp_server
    monkeypatch.chdir(src)
    monkeypatch.setattr(sys, 'argv', ['-'])
    tool = getattr(mcp_server.reveal_run, 'fn', mcp_server.reveal_run)
    answer = tool(['app.py', '--frobnicate'])
    if inspect.iscoroutine(answer):
        import asyncio
        answer = asyncio.run(answer)
    assert 'usage: reveal ' in answer and 'reveal --help' in answer
    assert 'usage: - ' not in answer and ': - --help' not in answer
