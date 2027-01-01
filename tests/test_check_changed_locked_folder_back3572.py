"""``reveal check DIR --changed REF`` with a changed file in a folder it cannot list is incomplete, exit 3 (BACK-3572).

Asking whether the file is there raised: a ``PermissionError`` traceback, and exit 1, which means findings. Python 3.14 answers
False instead, so there the exit was 3 and only ``scope.changed.files`` was one short.
"""
import json
import os
import subprocess

import pytest

from conftest import _run_reveal_direct as run

pytestmark = [
    pytest.mark.cli,
    pytest.mark.skipif(not hasattr(os, 'geteuid') or os.geteuid() == 0, reason='needs a folder this user cannot list'),
]


def _git(*argv):
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false', *argv],
                   check=True, capture_output=True, timeout=60)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Three committed files, each changed since: one in ``locked``, one beside it, one in ``other``."""
    monkeypatch.chdir(tmp_path)
    files = [tmp_path / name for name in ('locked/a.py', 'b.py', 'other/c.py')]
    for file in files:
        file.parent.mkdir(exist_ok=True)
        file.write_text('x = 1\n', encoding='utf-8')
    _git('init', '-q')
    _git('add', '.')
    _git('commit', '-q', '-m', 'one')
    for file in files:
        file.write_text('x = 2\n', encoding='utf-8')
    yield tmp_path
    if (tmp_path / 'locked').is_dir():
        (tmp_path / 'locked').chmod(0o755)


def test_a_locked_folder_makes_the_check_incomplete(repo):
    (repo / 'locked').chmod(0o000)
    result = run('check', '.', '--changed', 'HEAD', '--format', 'json')
    document = json.loads(result.stdout)
    assert (result.returncode, document['summary']['exit_code']) == (3, 3)
    assert 'locked' in json.dumps(document['meta']['warnings'])
    assert document['scope']['changed'] == {'range': 'HEAD', 'files': 3}
    assert document['summary']['total_issues'] == 0


def test_it_says_what_check_says_without_changed(repo):
    (repo / 'locked').chmod(0o000)
    said = [json.loads(run('check', '.', *changed, '--format', 'json').stdout)['meta'] for changed in ((), ('--changed', 'HEAD'))]
    assert said[0]['warnings'] and said[1] == said[0]


def test_in_text_it_is_a_warning(repo):
    (repo / 'locked').chmod(0o000)
    result = run('check', '.', '--changed', 'HEAD')
    assert (result.returncode, 'Traceback' in result.stderr) == (3, False)
    assert 'scan incomplete' in result.stdout and 'locked (PermissionError' in result.stdout


def test_a_folder_beside_the_locked_one_is_checked_in_full(repo):
    (repo / 'locked').chmod(0o000)
    result = run('check', 'other', '--changed', 'HEAD', '--select', 'B001', '--format', 'json')  # no project-wide rule
    document = json.loads(result.stdout)
    assert (result.returncode, document['summary']['files_checked'], document['meta']['warnings']) == (0, 1, [])


def test_control_a_deleted_file_is_not_in_the_list(repo):
    (repo / 'locked' / 'a.py').unlink()
    (repo / 'locked').rmdir()
    (repo / 'locked').write_text('a file now\n', encoding='utf-8')  # its path runs through a file
    (repo / 'b.py').unlink()
    document = json.loads(run('check', '.', '--changed', 'HEAD', '--format', 'json').stdout)
    assert document['scope']['changed'] == {'range': 'HEAD', 'files': 1}
