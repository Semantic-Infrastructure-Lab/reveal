"""No pool worker, fork server or helper process imports a Python file of the current directory (BACK-3508).

``spawn`` (macOS, Windows) and ``forkserver`` (Linux from Python 3.14) start their processes with ``python -c``, which
puts the current directory first on the child's path. The stand-ins here only leave a mark, then load the real module.
The driver notes which of reveal's pools each command started, so a command that no longer pools cannot pass by that.
"""
import ast
import multiprocessing
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

import reveal

pytestmark = [pytest.mark.cli, pytest.mark.integration]

PACKAGE = Path(reveal.__file__).parent
STAND_INS = ('pickle', 'random', 'selectors', 'signal', 'socket', 'struct')
_STAND_IN = textwrap.dedent('''
    import importlib.util as u, os, sys
    open(os.path.join({marks!r}, __name__), "a", encoding="utf-8").close()
    s = u.spec_from_file_location(__name__, os.path.join(os.path.dirname(os.__file__), __name__ + ".py"))
    m = u.module_from_spec(s); sys.modules[__name__] = m; s.loader.exec_module(m)
''')
_DRIVER = textwrap.dedent('''
    import sys

    if __name__ == '__main__':
        import multiprocessing
        from concurrent.futures.process import ProcessPoolExecutor
        multiprocessing.set_start_method(sys.argv[1], force=True)
        start = ProcessPoolExecutor.__init__

        def noted(self, *args, **kwargs):
            site = sys._getframe(1)
            with open(sys.argv[2], 'a', encoding='utf-8') as log:
                print(site.f_code.co_filename.replace(chr(92), '/').split('/reveal/')[-1], site.f_code.co_name, file=log)
            start(self, *args, **kwargs)
        ProcessPoolExecutor.__init__ = noted
        sys.path.insert(1, sys.argv[3])  # -E drops PYTHONPATH
        from reveal.main import main
        main(['reveal', *sys.argv[4:]])
''')
# A command for each of reveal's pools, and the others that read a folder's files.
COMMANDS = {
    'check .': ('cli/file_checker.py', '_run_parallel_streaming'),
    'metrics .': ('adapters/stats/adapter.py', '_collect_filtered_stats'),
    'imports . --sort=-fan-in': ('utils/parallel.py', 'run_jobs'),
    'markdown . --match visible': ('utils/parallel.py', 'grep_files'),
    '. --grep return --max-items 500': ('utils/parallel.py', 'run_jobs'),
    'ast .': ('utils/parallel.py', 'run_jobs'),
    'calls . --callers f1': None,
    'overview .': None,
}


@pytest.fixture
def folder(tmp_path):
    tree = tmp_path / 'tree'
    tree.mkdir()
    (tmp_path / 'marks').mkdir()
    for i in range(210):
        (tree / f'm{i}.py').write_text(f'import m{(i + 1) % 210}\ndef f{i}(a):\n    return a\n', encoding='utf-8')
        (tree / f'n{i}.md').write_text(f'# Note {i}\n\nvisible\n', encoding='utf-8')
    for name in STAND_INS:
        (tree / f'{name}.py').write_text(_STAND_IN.format(marks=str(tmp_path / 'marks')), encoding='utf-8')
    (tmp_path / 'driver.py').write_text(_DRIVER, encoding='utf-8')
    return tree


def marks(folder):
    return sorted(path.name for path in (folder.parent / 'marks').iterdir())


def run(folder, method, words, *flags):
    """reveal as its installed script starts it (its own folder is first on the path); returns the pools it started."""
    log = folder.parent / 'pools'
    log.write_text('', encoding='utf-8')
    env = {**os.environ, 'PYTHONPATH': str(PACKAGE.parent), 'PYTHONIOENCODING': 'utf-8', 'REVEAL_DISK_CACHE': '0',
           'REVEAL_NO_UPDATE_CHECK': '1', 'REVEAL_MAX_WORKERS': '2'}
    env.pop('PYTHONSAFEPATH', None)
    done = subprocess.run([sys.executable, *flags, str(folder.parent / 'driver.py'), method, str(log),
                           str(PACKAGE.parent), *words.split()],
                          cwd=folder, env=env, capture_output=True, encoding='utf-8', errors='replace', timeout=300)
    assert done.returncode in (0, 1) and done.stdout, done.stderr
    return {tuple(line.split()) for line in log.read_text(encoding='utf-8').splitlines()}


def test_the_stand_ins_mark_a_run(folder):
    """The broken control: a plain ``python -c`` child in this folder runs them all."""
    subprocess.run([sys.executable, '-c', 'import ' + ', '.join(STAND_INS)], cwd=folder, check=True, timeout=60)
    assert marks(folder) == sorted(STAND_INS)


@pytest.mark.parametrize('words', COMMANDS)
@pytest.mark.parametrize('method', ['fork', 'spawn', 'forkserver'])
def test_a_pooled_command_runs_no_file_of_the_current_directory(folder, method, words):
    if method not in multiprocessing.get_all_start_methods():
        pytest.skip(f'{method} start method unavailable on {sys.platform}')
    pools = run(folder, method, words)
    assert COMMANDS[words] is None or COMMANDS[words] in pools, pools
    assert marks(folder) == []


@pytest.mark.parametrize('words', ['check .', 'markdown . --match visible'])
@pytest.mark.parametrize('method', ['spawn', 'forkserver'])
def test_nor_when_python_is_told_to_ignore_its_environment(folder, method, words):
    """``python -E`` passes ``-E`` on to its children, which then read no ``PYTHONSAFEPATH`` either."""
    if method not in multiprocessing.get_all_start_methods():
        pytest.skip(f'{method} start method unavailable on {sys.platform}')
    run(folder, method, words, '-E')
    assert marks(folder) == []


def test_every_pool_of_reveal_is_started_by_a_command_above():
    sites = {(path.relative_to(PACKAGE).as_posix(), owner.name)
             for path in PACKAGE.rglob('*.py') for owner in ast.walk(ast.parse(path.read_text(encoding='utf-8')))
             if isinstance(owner, ast.FunctionDef) for node in ast.walk(owner)
             if isinstance(node, ast.Call) and getattr(node.func, 'id', getattr(node.func, 'attr', '')) == 'ProcessPoolExecutor'}
    assert sites == {site for site in COMMANDS.values() if site}
