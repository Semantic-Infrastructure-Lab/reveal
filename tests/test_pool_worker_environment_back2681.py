"""A pool worker reads the settings of the request, not of the process that forked it (BACK-2681).

Under forkserver (the Linux default from Python 3.14) a worker inherits the environment of the fork server,
which starts once per process and keeps the environment of that moment. A long-lived host (the API, the MCP
server, a test run) that changes ``REVEAL_*`` after its first pool then had workers judge with the old
values: ``REVEAL_C901_THRESHOLD=abc`` exited 0 on a pooled ``check`` though the serial path exits 2.
"""
import multiprocessing
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest


@pytest.mark.skipif('forkserver' not in multiprocessing.get_all_start_methods(), reason='no forkserver on this platform')
def test_a_setting_changed_after_the_first_pool_reaches_the_workers(tmp_path):
    for i in range(41):
        (tmp_path / f'm{i}.py').write_text(f'def f{i}():\n    return 1\n', encoding='utf-8')
    script = tmp_path / 'host.py'
    script.write_text(textwrap.dedent(f'''
        import multiprocessing, os, sys
        sys.path.insert(0, {str(Path(__file__).resolve().parent)!r})
        from conftest import _run_reveal_direct
        if __name__ == '__main__':
            multiprocessing.set_start_method('forkserver', force=True)
            os.environ['REVEAL_MAX_WORKERS'] = '4'
            first = _run_reveal_direct('check', {tmp_path.as_posix()!r}, '--select', 'C901')
            os.environ['REVEAL_C901_THRESHOLD'] = 'abc'
            second = _run_reveal_direct('check', {tmp_path.as_posix()!r}, '--select', 'C901')
            print('RESULT', first.returncode, second.returncode)
            print(second.stdout + second.stderr)
    '''), encoding='utf-8')
    env = {k: v for k, v in os.environ.items() if k != 'REVEAL_C901_THRESHOLD'}
    run = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, encoding='utf-8',
                         env=env, cwd=tmp_path, timeout=300)
    line = next((x for x in run.stdout.splitlines() if x.startswith('RESULT')), None)
    assert line is not None, (run.returncode, run.stdout[-800:], run.stderr[-800:])
    assert line.split()[1:] == ['0', '2'], run.stdout[-900:]
    assert 'REVEAL_C901_THRESHOLD' in run.stdout
