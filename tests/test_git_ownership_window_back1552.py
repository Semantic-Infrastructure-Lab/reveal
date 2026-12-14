"""BACK-1552: git --view ownership --scan-limit N counts the newest N commits and says so."""
import json
import os
import subprocess
import sys

import pytest

pytest.importorskip('pygit2')

N = 5  # commits in the fixture history, all by one author touching a.txt


@pytest.fixture(scope='module')
def repo(tmp_path_factory):
    path = tmp_path_factory.mktemp('ownWindow')
    env = {**os.environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t',
           'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@t'}

    def git(*args):
        subprocess.run(['git', *args], cwd=path, check=True, capture_output=True,
                       env=env, timeout=60)

    git('init', '-q')
    for i in range(1, N + 1):
        (path / 'a.txt').write_text(f"{i}\n", encoding='utf-8')
        git('add', 'a.txt')
        git('commit', '-qm', f"c{i}")
    return path


OWNERSHIP = ('git', '.', '--view', 'ownership')


def run(repo, argv, fmt, expected_code=0):
    proc = subprocess.run([sys.executable, '-m', 'reveal.main', *argv, '--format', fmt],
                          cwd=repo, capture_output=True, text=True, encoding='utf-8',
                          timeout=120)
    assert proc.returncode == expected_code, proc.stderr
    return proc


def cuts(data):
    return [w for w in data.get('meta', {}).get('warnings', []) if w.get('type') == 'truncated']


def test_limit_below_history_discloses_window_in_json(repo):
    data = json.loads(run(repo, (*OWNERSHIP, '--scan-limit', '2'), 'json', expected_code=3).stdout)
    assert data['total_commits'] == 2
    [cut] = cuts(data)
    assert (cut['field'], cut['shown'], cut['total'], cut['exact']) == ('commits', 2, 3, False)
    assert 'raise scan-limit' in cut['message']  # the legacy limit is the scan-limit: one hint (BACK-2616)
    assert data['scope']['history_window'] == {'limit': 2, 'commits_counted': 2, 'complete': False}


def test_limit_below_history_discloses_window_in_text(repo):
    out = run(repo, (*OWNERSHIP, '--scan-limit', '2'), 'text', expected_code=3).stdout
    assert 'newest 2 commits' in out
    assert 'Truncated commits: showing 2 of 3+' in out


@pytest.mark.parametrize('limit', [N, N + 10])
def test_limit_covering_history_claims_no_cut(repo, limit):
    """Negative control: a window that reaches the root commit is the whole history."""
    data = json.loads(run(repo, (*OWNERSHIP, '--scan-limit', str(limit)), 'json').stdout)
    assert data['total_commits'] == N
    assert cuts(data) == []
    assert data['scope']['history_window']['complete'] is True
    out = run(repo, (*OWNERSHIP, '--scan-limit', str(limit)), 'text').stdout
    assert 'newest' not in out and 'Truncated' not in out


def test_no_limit_has_no_window(repo):
    data = json.loads(run(repo, OWNERSHIP, 'json').stdout)
    assert cuts(data) == []
    assert 'scope' not in data


def test_window_holds_the_newest_commits_among_same_second_ones(tmp_path):
    """BACK-1426 applied to the window: which commits fall inside it follows `git log`
    order, not an arbitrary order among commits made in one second."""
    n = 8
    for i in range(1, n + 1):
        env = {**os.environ, 'GIT_AUTHOR_NAME': f"a{i}", 'GIT_AUTHOR_EMAIL': f"a{i}@t",
               'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@t',
               'GIT_AUTHOR_DATE': '2026-01-01T00:00:00', 'GIT_COMMITTER_DATE': '2026-01-01T00:00:00'}
        if i == 1:
            subprocess.run(['git', 'init', '-q'], cwd=tmp_path, check=True, env=env, timeout=60)
        (tmp_path / 'f.txt').write_text(f"{i}\n", encoding='utf-8')
        subprocess.run(['git', 'add', 'f.txt'], cwd=tmp_path, check=True, env=env, timeout=60)
        subprocess.run(['git', 'commit', '-qm', f"c{i}"], cwd=tmp_path, check=True,
                       capture_output=True, env=env, timeout=60)
    data = json.loads(run(tmp_path, (*OWNERSHIP, '--scan-limit', '3'), 'json', expected_code=3).stdout)
    assert sorted(a['name'] for a in data['authors']) == ['a6', 'a7', 'a8']
