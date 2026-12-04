"""reveal-mcp names a missing 'mcp' package only when it is the thing missing (BACK-2868)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_HINT = 'pip install "reveal-cli[mcp]"'

# Makes ``import <name>`` fail as it does on an install without that package.
_ABSENT = '''
import sys
class _Absent:
    def find_spec(self, name, path=None, target=None):
        if name == {name!r}:
            raise ModuleNotFoundError("No module named {name!r}", name={name!r})
sys.meta_path.insert(0, _Absent())
import reveal.mcp_server
'''


def _run(code, *path_entries):
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([*map(str, path_entries), str(_ROOT)]))
    return subprocess.run([sys.executable, '-c', code], env=env, cwd=str(_ROOT), capture_output=True,
                          text=True, encoding='utf-8', timeout=120)


@pytest.mark.parametrize('name', ['mcp', 'pydantic'])
def test_an_absent_extra_gets_the_install_hint(name):
    done = _run(_ABSENT.format(name=name))
    assert done.returncode == 1
    assert _HINT in done.stderr
    assert name in done.stderr
    assert 'Traceback' not in done.stderr


def test_an_import_that_fails_inside_an_installed_package_shows_its_own_error(tmp_path):
    pytest.importorskip('mcp')
    # A package that shadows stdlib ``secrets``: mcp is installed, its dependency chain is what breaks.
    shadow = tmp_path / 'secrets'
    shadow.mkdir()
    (shadow / '__init__.py').write_text('', encoding='utf-8')
    done = _run('import reveal.mcp_server', tmp_path)
    assert done.returncode != 0
    assert 'token_' in done.stderr and 'ImportError' in done.stderr
    assert _HINT not in done.stderr


def test_a_missing_module_inside_an_installed_mcp_shows_its_own_error():
    pytest.importorskip('mcp')
    done = _run(_ABSENT.format(name='mcp.server.mcpserver.exceptions'))
    assert done.returncode != 0
    assert "No module named 'mcp.server.mcpserver.exceptions'" in done.stderr
    assert _HINT not in done.stderr
