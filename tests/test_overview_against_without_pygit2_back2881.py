"""BACK-2881: ``overview --against`` without the git extra says how to install it, as ``git`` and ``diff`` do."""
import sys

import pytest

from conftest import _run_reveal_direct

HINT = 'pip install "reveal-cli[git]"'


@pytest.fixture
def no_pygit2(tmp_path, monkeypatch):
    (tmp_path / 'a.py').write_text('x = 1\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(sys.modules, 'pygit2', None)  # "import pygit2" raises ImportError


def test_cli_names_the_extra(no_pygit2):
    run = _run_reveal_direct('overview', '.', '--against', 'main')
    assert run.returncode == 3
    assert HINT in run.stderr and 'requires pygit2' in run.stderr, run.stderr
    assert 'No module named' not in run.stderr


@pytest.mark.mcp
def test_mcp_names_the_extra(no_pygit2):
    from mcp.server.mcpserver.exceptions import ToolError
    from reveal import mcp_server
    with pytest.raises(ToolError) as raised:
        mcp_server.mcp._tool_manager._tools['reveal_run'].fn(args=['overview', '.', '--against', 'main'])
    assert HINT in str(raised.value), raised.value


@pytest.mark.parametrize('argv', [('git', '.'), ('git', 'a.py', '--view', 'blame')])
def test_git_names_the_extra_in_one_line(no_pygit2, monkeypatch, argv):
    """BACK-2320 (Scott 2026-12-17): pygit2 stays optional; reveal git says how to install it, in one line."""
    from reveal.adapters.git import adapter as git_adapter
    monkeypatch.setattr(git_adapter, 'PYGIT2_AVAILABLE', False)  # the module may have imported pygit2 already
    run = _run_reveal_direct(*argv)
    assert run.returncode == 3
    assert run.stderr == f'Error (reveal git): reveal git requires pygit2, the git extra: {HINT}\n', run.stderr
