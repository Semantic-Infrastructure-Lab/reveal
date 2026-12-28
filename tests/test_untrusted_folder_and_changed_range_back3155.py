"""The four fixes of 0.136.1 (BACK-3155 to BACK-3158), each run as a user runs it, beside a control."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
BARE_EXCEPT = 'def g():\n    try:\n        return 1\n    except:\n        pass\n'

pytestmark = pytest.mark.skipif(shutil.which('git') is None, reason='git not installed')


def git(cwd, *args):
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false', *args],
                   cwd=cwd, check=True, capture_output=True)


def reveal(cwd, *args, **env):
    """reveal as its installed script starts it: the current directory is not on ``sys.path``."""
    environment = {**os.environ, 'PYTHONPATH': str(REPO), 'PYTHONIOENCODING': 'utf-8', 'REVEAL_DISK_CACHE': '0', **env}
    return subprocess.run([sys.executable, '-P', '-m', 'reveal', *args], cwd=cwd, env=environment, timeout=120,
                          capture_output=True, encoding='utf-8', errors='replace')


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / 'repo'
    root.mkdir()
    git(root, 'init', '-q', '-b', 'main')
    return root


# -- BACK-3155: health's child never imports from the current directory -----------------

def test_health_runs_no_file_of_the_current_directory(tmp_path):
    connection = sqlite3.connect(tmp_path / 'app.db')
    connection.execute('create table t(id integer)')
    connection.commit()
    connection.close()
    # A stand-in for the standard module that leaves a mark, then loads the real one.
    (tmp_path / 'argparse.py').write_text(
        'open("MARKER", "w", encoding="utf-8").close()\n'
        'import importlib.util as u, os, sys\n'
        's = u.spec_from_file_location("argparse", os.path.join(os.path.dirname(os.__file__), "argparse.py"))\n'
        'm = u.module_from_spec(s); sys.modules["argparse"] = m; s.loader.exec_module(m)\n', encoding='utf-8')
    control = subprocess.run([sys.executable, '-c', 'import argparse'], cwd=tmp_path, capture_output=True)
    assert control.returncode == 0 and (tmp_path / 'MARKER').exists(), 'the stand-in does not mark a run'
    (tmp_path / 'MARKER').unlink()

    done = reveal(tmp_path, 'health', 'sqlite://app.db')
    assert done.returncode == 0 and 'Health: PASS' in done.stdout, done.stderr
    assert not (tmp_path / 'MARKER').exists()


# -- BACK-3156: a file link that leaves the project ---------------------------------------

@pytest.mark.parametrize('in_git', [True, False])
def test_check_answers_for_a_link_to_a_file_outside_the_project(tmp_path, in_git):
    project = tmp_path / 'project'
    project.mkdir()
    (tmp_path / 'shared').mkdir()
    (tmp_path / 'shared' / 'util.py').write_text(BARE_EXCEPT, encoding='utf-8')
    (project / 'main.py').write_text('x = 1\n', encoding='utf-8')
    if in_git:
        git(project, 'init', '-q')
    try:
        (project / 'util.py').symlink_to(Path('..') / 'shared' / 'util.py')
    except OSError:
        pytest.skip('this platform or user cannot create symlinks')

    done = reveal(project, 'check', '.', '--format', 'json')
    assert 'Traceback' not in done.stderr and 'outside its test layout' not in done.stderr
    answer = json.loads(done.stdout)
    assert answer['summary']['files_checked'] == 2
    assert [d['rule_code'] for f in answer['files'] for d in f['detections'] if d['rule_code'] == 'B001'] == ['B001']
    assert done.returncode == 1  # B001 is high: a finding, not a crash


# -- BACK-3157: --changed reads every changed name, and never call a failure "0 files" --

@pytest.mark.parametrize('name', ['caf\u00e9.py', 'with space.py', ' lead.py', 'plain.py'])
@pytest.mark.parametrize('command', [('check', '--changed')])
def test_a_changed_file_is_checked_whatever_its_name(repo, name, command):
    (repo / name).write_text('x = 1\n', encoding='utf-8')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'one')
    (repo / name).write_text(BARE_EXCEPT, encoding='utf-8')
    git(repo, 'commit', '-qam', 'two')
    done = reveal(repo, *command, 'HEAD~1..HEAD')
    assert 'B001' in done.stdout, done.stdout + done.stderr
    assert done.returncode == 1


# Settings a git config can hold that change what `git diff` prints. None may change which files are read.
_DIFF_SETTINGS = ['diff.relative=true', 'color.ui=always', 'core.quotePath=true', 'diff.noprefix=true', 'diff.renames=false']


@pytest.mark.parametrize('setting', _DIFF_SETTINGS)
def test_a_git_setting_does_not_change_what_a_range_names(repo, setting):
    (repo / 'sub').mkdir()
    (repo / 'sub' / 'caf\u00e9.py').write_text('x = 1\n', encoding='utf-8')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'one')
    (repo / 'sub' / 'caf\u00e9.py').write_text(BARE_EXCEPT, encoding='utf-8')
    git(repo, 'commit', '-qam', 'two')
    git(repo, 'config', *setting.split('='))
    done = reveal(repo / 'sub', 'check', '.', '--changed', 'HEAD~1..HEAD')
    assert done.returncode == 1 and 'B001' in done.stdout, done.stdout + done.stderr
    pack = reveal(repo / 'sub', 'pack', '.', '--against', 'HEAD~1', '--format', 'json')
    assert json.loads(pack.stdout)['meta']['changed_files_count'] == 1, pack.stdout + pack.stderr


@pytest.fixture
def renamed(repo):
    """HEAD~1..HEAD renames old.py to new.py and changes it, and changes kept.py in place."""
    (repo / 'old.py').write_text(''.join(f'x{n} = {n}\n' for n in range(40)), encoding='utf-8')
    (repo / 'kept.py').write_text('x = 1\n', encoding='utf-8')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'one')
    git(repo, 'mv', 'old.py', 'new.py')
    with open(repo / 'new.py', 'a', encoding='utf-8') as moved:
        moved.write(BARE_EXCEPT)
    (repo / 'kept.py').write_text(BARE_EXCEPT, encoding='utf-8')
    git(repo, 'commit', '-qam', 'two')
    return repo


@pytest.mark.parametrize('change', ['in place', 'with a rename'])
def test_the_changed_files_of_a_partial_clone_are_listed_without_the_objects_it_lacks(renamed, tmp_path, change):
    """git compares two files' text only to call them one renamed file, and a partial clone does not have the old text."""
    if change == 'in place':
        (renamed / 'kept.py').write_text('y = 1\n' + BARE_EXCEPT, encoding='utf-8')
        git(renamed, 'commit', '-qam', 'three')
    git(renamed, 'config', 'uploadpack.allowFilter', 'true')
    git(tmp_path, 'clone', '-q', '--filter=blob:none', renamed.as_uri(), 'partial')
    missing = subprocess.run(['git', 'rev-list', '--objects', '--missing=print', 'HEAD'], cwd=tmp_path / 'partial',
                             capture_output=True, encoding='utf-8', check=True).stdout
    assert '\n?' in missing, 'the clone lacks no object, so it shows nothing'
    for command in (['check', '.', '--changed', 'HEAD~1..HEAD'], ['pack', '.', '--against', 'HEAD~1']):
        whole, partial = (reveal(cwd, *command, '--format', 'json') for cwd in (renamed, tmp_path / 'partial'))
        assert partial.returncode == whole.returncode == (1 if command[0] == 'check' else 0), partial.stdout + partial.stderr
        whole, partial = json.loads(whole.stdout), json.loads(partial.stdout)
        if command[0] == 'check':
            assert [f['file'] for f in partial['files']] == [f['file'] for f in whole['files']]
            assert partial['scope']['changed'] == whole['scope']['changed']
        else:
            counts = ('changed_files_count', 'changed_files_not_candidates')
            assert [partial['meta'].get(key) for key in counts] == [whole['meta'].get(key) for key in counts]


@pytest.mark.parametrize('setting', ['true', 'false', 'copies'])
def test_a_renamed_file_is_its_old_and_its_new_name_whatever_git_is_set_to(renamed, setting):
    git(renamed, 'config', 'diff.renames', setting)
    meta = json.loads(reveal(renamed, 'pack', '.', '--against', 'HEAD~1', '--format', 'json').stdout)['meta']
    # new.py and kept.py can be packed; old.py is a changed path that is gone.
    assert (meta['changed_files_count'], meta.get('changed_files_not_candidates')) == (2, 1)


@pytest.fixture
def unrelated(repo):
    """main and other share no commit, so git has no merge base to compare from."""
    (repo / 'a.py').write_text('x = 1\n', encoding='utf-8')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'one')
    git(repo, 'checkout', '-q', '--orphan', 'other')
    git(repo, 'commit', '-qm', 'unrelated')
    assert subprocess.run(['git', 'diff', '--name-only', 'main...other'], cwd=repo, capture_output=True).returncode == 128
    return repo


# The two commands that ask git for the changed files; the last two rows are requests git can refuse outright.
@pytest.mark.parametrize('command, said, code, exit_code', [
    (('check', '.', '--changed', 'main...other'), 'no merge base', 'analysis', 3),
    (('pack', '.', '--against', 'main'), 'no merge base', 'adapter_error', 3),
    (('check', '.', '--changed', 'main..other'), 'git not found', 'analysis', 3),
    (('pack', '.', '--against', 'other'), 'git not found', 'adapter_error', 3),
    (('check', '.', '--changed', 'main..nosuch'), 'nosuch', 'invalid_request', 2),
    (('pack', '.', '--against', 'nosuch'), 'nosuch', 'invalid_request', 2),
])
def test_a_range_git_cannot_list_is_one_failed_answer(unrelated, tmp_path, command, said, code, exit_code):
    (tmp_path / 'empty').mkdir()
    path = {'PATH': str(tmp_path / 'empty')} if said == 'git not found' else {}
    text = reveal(unrelated, *command, **path)
    assert text.returncode == exit_code and not text.stdout, text.stdout + text.stderr
    assert said in text.stderr and 'Traceback' not in text.stderr
    done = reveal(unrelated, *command, '--format', 'json', **path)
    assert done.returncode == exit_code, done.stdout + done.stderr
    assert done.stdout, 'no document: ' + done.stderr
    document = json.loads(done.stdout)
    assert document['type'] == command[0] and document['error'] in done.stderr
    assert [e['code'] for e in document['meta']['errors']] == [code]


# -- BACK-3158: git views read git's own diff -----------------------------------------------

@pytest.mark.parametrize('setting', ['external', 'textconv'])
def test_git_views_ignore_a_configured_diff_program(repo, tmp_path, setting):
    pytest.importorskip('pygit2')
    if os.name == 'nt':
        pytest.skip('the stand-in viewer is a shell script')
    viewer = tmp_path / 'viewer'
    viewer.write_text(f'#!/bin/sh\ntouch "{tmp_path}/MARKER"\necho viewer output\n', encoding='utf-8')
    viewer.chmod(0o755)
    (repo / 'plain.py').write_text('x = 1\n', encoding='utf-8')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'one')
    (repo / 'plain.py').write_text('x = 1\nneedle = 2\n', encoding='utf-8')
    git(repo, 'commit', '-qam', 'two')
    if setting == 'external':
        git(repo, 'config', 'diff.external', str(viewer))
    else:
        git(repo, 'config', 'diff.shown.textconv', str(viewer))
        (repo / '.gitattributes').write_text('*.py diff=shown\n', encoding='utf-8')
    git(repo, 'diff', 'HEAD~1', 'HEAD')
    assert (tmp_path / 'MARKER').exists(), 'the control: git itself runs the viewer'
    (tmp_path / 'MARKER').unlink()

    history = reveal(repo, 'git', 'plain.py', '--view', 'history', '--where', 'content~=needle')
    diff = reveal(repo, 'git', 'plain.py', '--view', 'diff')
    assert 'Commits: 1' in history.stdout, history.stdout + history.stderr
    assert '+needle = 2' in diff.stdout, diff.stdout + diff.stderr
    assert not (tmp_path / 'MARKER').exists()


@pytest.mark.parametrize('setting', ['color.ui=always', 'color.diff=always', 'diff.relative=true', 'diff.colorMoved=zebra'])
def test_a_git_setting_does_not_change_the_diff_a_view_reads(repo, setting):
    pytest.importorskip('pygit2')
    (repo / 'sub').mkdir()
    (repo / 'sub' / 'plain.py').write_text('x = 1\n', encoding='utf-8')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'one')
    (repo / 'sub' / 'plain.py').write_text('x = 1\nneedle = 2\n', encoding='utf-8')
    git(repo, 'commit', '-qam', 'two')

    def views():
        history = reveal(repo / 'sub', 'git', 'plain.py', '--view', 'history', '--where', 'content~=needle', '--format', 'json')
        diff = reveal(repo / 'sub', 'git', 'plain.py', '--view', 'diff', '--format', 'json')
        assert history.returncode == diff.returncode == 0, history.stderr + diff.stderr
        return json.loads(history.stdout), json.loads(diff.stdout)

    plain = views()
    assert plain[0]['count'] == 1 and '+needle = 2' in plain[1]['diff_text']
    git(repo, 'config', *setting.split('='))
    assert views() == plain
