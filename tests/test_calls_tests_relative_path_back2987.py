"""calls --tests exclude answers for every spelling of the target path (BACK-2987).

BACK-2919's tests ran on absolute paths only; the relative spelling the help teaches exited 3 with
'test layout roots must be normalized absolute paths'.
"""
import json
import os
import subprocess
import sys

import pytest


def _calls(cwd, *args):
    return subprocess.run([sys.executable, '-P', '-m', 'reveal', 'calls', *args, '--format', 'json'],
                          cwd=cwd, capture_output=True, text=True, encoding='utf-8', timeout=120)


@pytest.fixture(params=['marker', 'no-marker'])
def project(tmp_path, request):
    root = tmp_path / 'proj'
    (root / 'src').mkdir(parents=True)
    (root / 'tests').mkdir()
    if request.param == 'marker':
        (root / 'pyproject.toml').write_text('[project]\nname = "p"\n', encoding='utf-8')
    (root / 'src' / 'core.py').write_text(
        'def helper(x):\n    return x + 1\n\n\ndef prod_caller(x):\n    return helper(x)\n', encoding='utf-8')
    (root / 'tests' / 'test_core.py').write_text(
        'from src.core import helper\n\n\ndef test_helper():\n    assert helper(1) == 2\n\n\n'
        'def prod_caller():\n    return 2\n', encoding='utf-8')
    return root


# (directory the command runs in, the target as typed)
SPELLINGS = [('..', 'proj'), ('..', os.path.join('.', 'proj')), ('.', '.'), ('src', '..')]


@pytest.mark.parametrize('cwd, target', SPELLINGS)
def test_callers_exclude_tests_on_a_relative_path(project, cwd, target):
    everything = _calls(project / cwd, target, '--callers', 'helper')
    assert everything.returncode == 0, everything.stderr
    assert json.loads(everything.stdout)['total_callers'] == 2  # control: the test caller is there to exclude

    answer = _calls(project / cwd, target, '--callers', 'helper', '--tests', 'exclude')
    assert answer.returncode == 0, answer.stderr
    document = json.loads(answer.stdout)
    assert [row['caller'] for level in document['levels'] for row in level['callers']] == ['prod_caller']


@pytest.mark.parametrize('cwd, target', SPELLINGS)
@pytest.mark.parametrize('depth', ['1', '2'])
def test_callees_exclude_tests_on_a_relative_path(project, cwd, target, depth):
    answer = _calls(project / cwd, target, '--callees', 'prod_caller', '--depth', depth, '--tests', 'exclude')
    assert answer.returncode == 0, answer.stderr
    files = [match['file'].replace('\\', '/') for match in json.loads(answer.stdout)['matches']]
    assert len(files) == 1 and files[0].endswith('src/core.py')


def test_a_relative_file_target(project):
    answer = _calls(project, os.path.join('src', 'core.py'), '--callers', 'helper', '--tests', 'exclude')
    assert answer.returncode == 0, answer.stderr
    assert json.loads(answer.stdout)['total_callers'] == 1
