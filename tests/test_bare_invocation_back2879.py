"""BACK-2879: bare ``reveal`` prints the ``--agent-help`` screen, on the CLI and over MCP ``reveal_run([])``.

It printed the whole ``--discover`` JSON (about 67 KB), which taught the query-string spellings D20 retires.
"""
import pytest

from conftest import _run_reveal_direct


def test_bare_reveal_is_the_agent_help_screen():
    bare = _run_reveal_direct()
    screen = _run_reveal_direct('--agent-help')
    assert bare.returncode == 0
    assert bare.stdout == screen.stdout
    assert len(bare.stdout.splitlines()) <= 150
    assert 'help://' in bare.stdout and '://<path>?' not in bare.stdout


@pytest.mark.mcp
def test_mcp_run_with_no_arguments_is_the_same_screen():
    from reveal import mcp_server
    text = mcp_server.mcp._tool_manager._tools['reveal_run'].fn(args=[])
    assert text.strip() == _run_reveal_direct('--agent-help').stdout.strip()
