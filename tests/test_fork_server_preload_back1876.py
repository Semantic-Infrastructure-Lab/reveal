"""BACK-1876: a fork server imports reveal once for all the pool workers it forks.

Under forkserver (Linux's default from Python 3.14) every worker imported reveal, its rules and the grammar package
again. The answer never changed, so what is pinned is where the imports happen: a job sees them already loaded.
"""

import json
import multiprocessing
import subprocess
import sys
import textwrap

import pytest

pytestmark = [pytest.mark.cli, pytest.mark.integration]

_DRIVER = textwrap.dedent('''
    import json, multiprocessing, sys
    from concurrent.futures import ProcessPoolExecutor

    def loaded(_item):
        return ['reveal.rules.bugs.B001' in sys.modules, 'tree_sitter_language_pack' in sys.modules]

    if __name__ == '__main__':
        multiprocessing.set_start_method(sys.argv[1], force=True)
        if sys.argv[2:]:
            multiprocessing.set_forkserver_preload(sys.argv[2:])
        from reveal.logging_setup import worker_init
        with ProcessPoolExecutor(max_workers=1, **worker_init()) as pool:
            seen = pool.submit(loaded, 0).result()
        from multiprocessing import forkserver
        print(json.dumps([seen, forkserver._forkserver._preload_modules]))
''')


def _run(tmp_path, method, *preload):
    if method not in multiprocessing.get_all_start_methods():
        pytest.skip(f'{method} start method unavailable on {sys.platform}')
    driver = tmp_path / 'driver.py'
    driver.write_text(_DRIVER, encoding='utf-8')
    out = subprocess.run([sys.executable, str(driver), method, *preload], capture_output=True, text=True,
                         encoding='utf-8', timeout=120)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_a_fork_servers_worker_finds_reveal_imported(tmp_path):
    seen, modules = _run(tmp_path, 'forkserver')
    assert seen == [True, True]
    assert modules == ['__main__', 'reveal.worker_preload']


def test_a_spawned_worker_imports_what_its_job_needs(tmp_path):
    """Control: nothing is preloaded where there is no fork server."""
    seen, modules = _run(tmp_path, 'spawn')
    assert seen == [False, False] and modules == ['__main__']


def test_a_hosts_own_preload_list_is_left_alone(tmp_path):
    seen, modules = _run(tmp_path, 'forkserver', 'json')
    assert seen == [False, False] and modules == ['json']
