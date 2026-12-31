"""Every ``date`` of ``reveal git REPO --format json`` is one kind of value, the full time with its UTC offset (BACK-3554): a branch
or a tag had the day alone beside commits that had the time."""

import json
import re
import subprocess

import pytest

from conftest import _run_reveal_in

pytest.importorskip('pygit2')

FULL_TIME = re.compile(r'\d{4}-\d\d-\d\d \d\d:\d\d:\d\d [+-]\d{4}\Z')


@pytest.fixture(scope='module')
def repo(tmp_path_factory):
    root = tmp_path_factory.mktemp('dates')

    def git(*args):
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args], cwd=root, check=True,
                       capture_output=True, timeout=60)
    (root / 'a.py').write_text('x = 1\n', encoding='utf-8')
    git('init', '-q')
    git('add', '.')
    git('commit', '-q', '-m', 'one')
    git('tag', 'light')
    git('tag', '-a', 'annotated', '-m', 'note')
    return root


def test_a_branch_and_a_tag_have_the_time_of_their_commit(repo):
    answer = json.loads(_run_reveal_in(repo, 'git', '.', '--format', 'json').stdout)
    [commit] = answer['commits']['recent']
    assert FULL_TIME.match(commit['date'])
    assert {row['name'] for row in answer['tags']['recent']} == {'light', 'annotated'}
    rows = answer['branches']['recent'] + answer['tags']['recent']
    assert [row['date'] for row in rows] == [commit['date']] * 3


def test_text_shows_the_same_value(repo):
    shown = json.loads(_run_reveal_in(repo, 'git', '.', '--format', 'json').stdout)['commits']['recent'][0]['date']
    text = _run_reveal_in(repo, 'git', '.').stdout
    assert len([line for line in text.splitlines() if shown in line]) == 4  # the branch, two tags and the commit
