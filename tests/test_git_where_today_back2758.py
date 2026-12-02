"""``git --where 'date>=today'`` means today, as ``--since today`` does (BACK-2758).

The where term compared the word itself with commit dates and matched nothing: a false zero.
"""
import json
import subprocess

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component


@pytest.fixture(scope='module')
def repo(tmp_path_factory):
    pytest.importorskip('pygit2')
    root = tmp_path_factory.mktemp('today')

    def git(*args, env_date=None):
        import os
        env = dict(os.environ)
        if env_date:
            env.update(GIT_AUTHOR_DATE=env_date, GIT_COMMITTER_DATE=env_date)
        subprocess.run(['git', '-C', str(root), '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args],
                       check=True, capture_output=True, env=env)

    git('init', '-q')
    git('commit', '--allow-empty', '-qm', 'old', env_date='2020-01-01T12:00:00')
    git('commit', '--allow-empty', '-qm', 'new')
    return root


def _messages(repo, *flags):
    result = run('git', str(repo), '--view', 'history', *flags, '--format', 'json')
    assert result.returncode == 0, result.stderr
    document = json.loads(result.stdout)
    rows = document.get('history') or document.get('commits') or []
    return [row['message'].strip() for row in rows]


@pytest.mark.parametrize('term,expected', [
    ('date>=today', ['new']), ('date=today', ['new']), ('date<today', ['old']),
    ('date!=today', ['old']), ('date=2020-01-01..today', ['new', 'old']),
])
def test_today_in_a_where_term_is_the_local_date(repo, term, expected):
    assert _messages(repo, '--where', term) == expected
