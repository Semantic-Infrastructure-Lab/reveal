"""What a pool worker writes to stderr quotes a hostile file name however the worker was started (BACK-3315).

The run wraps its own stderr (``request_masking``). A forked worker inherits that; one started by ``forkserver`` (Linux from
Python 3.14) or ``spawn`` (macOS, Windows) has a stderr of its own, and wrote ``Error: forged`` on a line by itself.
"""
import multiprocessing
import os
import re
import subprocess
import sys
import textwrap

import pytest

pytestmark = [pytest.mark.cli, pytest.mark.integration,
              pytest.mark.skipif(sys.platform == 'win32', reason='Windows refuses a control character in a file name')]

_DRIVER = textwrap.dedent('''
    import multiprocessing, sys

    if __name__ == '__main__':
        multiprocessing.set_start_method(sys.argv[1], force=True)
        from reveal.main import main
        main(['reveal'] + sys.argv[2:])
''')
METHODS = ['fork', 'forkserver', 'spawn']
NAMES = ('a\nError: forged\n.py', 'esc\x1b[31mred.py')


@pytest.fixture
def work(tmp_path):
    """A folder of 40 files, two of which Python cannot parse, and the program that runs reveal under a start method."""
    (tmp_path / 'driver.py').write_text(_DRIVER, encoding='utf-8')
    (tmp_path / 'tree').mkdir()
    for number in range(38):
        (tmp_path / 'tree' / f'ok{number}.py').write_text('x = 1\n', encoding='utf-8')
    for name in (*NAMES, 'plain.py'):
        (tmp_path / 'tree' / name).write_text('def f(:\n  x = = 2\n', encoding='utf-8')
    return tmp_path


def quoted_stderr(work, method, *request):
    """stderr of ``reveal REQUEST`` in the folder, two workers started by *method*, once nothing in it is raw."""
    if method not in multiprocessing.get_all_start_methods():
        pytest.skip(f'{method} start method unavailable on {sys.platform}')
    env = {**os.environ, 'REVEAL_MAX_WORKERS': '2', 'REVEAL_DISK_CACHE': '0', 'REVEAL_NO_UPDATE_CHECK': '1', 'PYTHONIOENCODING': 'utf-8'}
    run = subprocess.run([sys.executable, str(work / 'driver.py'), method, *request], cwd=work / 'tree', env=env,
                         capture_output=True, text=True, encoding='utf-8', timeout=300)
    assert run.returncode == 3, run.stderr
    assert not re.search(r'^\W*Error: forged', run.stderr, re.MULTILINE), run.stderr
    assert '\x1b' not in run.stderr, ascii(run.stderr)
    return run.stderr


@pytest.mark.parametrize('command', ['metrics', 'check'])
@pytest.mark.parametrize('method', METHODS)
def test_a_file_that_does_not_parse(work, method, command):
    said = quoted_stderr(work, method, command, '.')
    assert r'AST parse failed (syntax error) for "a\nError: forged\n.py"' in said, said
    assert r'AST parse failed (syntax error) for "esc\033[31mred.py"' in said, said
    assert 'AST parse failed (syntax error) for plain.py' in said, said


@pytest.mark.skipif(not hasattr(os, 'geteuid') or os.geteuid() == 0, reason='root reads every file')
@pytest.mark.parametrize('method', METHODS)
def test_a_file_that_cannot_be_read_beside_a_json_answer(work, method):
    """The root logger's line: its handler is made in the worker, by the first message."""
    for name in NAMES:
        (work / 'tree' / name).chmod(0)
    said = quoted_stderr(work, method, 'check', '.', '--format', 'json')
    assert r'a\nError: forged\n.py" ' in said and r'esc\033[31mred.py" ' in said, said
