"""A --where term the answer cannot honour is refused, not answered as if it matched (BACK-2746).

git ``content`` is a changed-line text match: only ``=`` and ``~=``. ``content!=x`` answered every commit under a false
"not a field of a commit" typo warning, and ``content!~=x`` silently answered none. ``field!~=value`` is the not-contains
operator ``!~`` mistyped: the shared parser read it as a field named ``field!`` and every noun answered a complete-looking
zero. Both now exit 2 and say what to write.
"""
import json
import os
import subprocess

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component

pytest.importorskip('pygit2')


@pytest.fixture(scope='module')
def repo(tmp_path_factory):
    path = tmp_path_factory.mktemp('whereOps')
    env = {**os.environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t',
           'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@t'}

    def git(*args):
        subprocess.run(['git', *args], cwd=path, check=True, capture_output=True, env=env, timeout=60)

    git('init', '-q')
    for message in ('fix parser', 'add feature x', 'docs update'):
        (path / 'f.txt').write_text(message + '\n', encoding='utf-8')
        git('add', 'f.txt')
        git('commit', '-qm', message)
    return path


def _history(repo, term):
    return run('git', str(repo), '--view', 'history', '--where', term, '--format', 'json')


@pytest.mark.parametrize('term', ['content!=feature', 'content!~feature', 'content>=a', '!content'])
def test_git_content_takes_only_equals_and_substring(repo, term):
    result = _history(repo, term)
    assert result.returncode == 2, (term, result.stdout[:200], result.stderr[:300])
    assert 'content' in result.stderr and '~=' in result.stderr, result.stderr
    assert 'not fields of a commit' not in result.stdout + result.stderr  # the false typo warning is gone


def test_a_bare_content_is_still_refused(repo):
    assert _history(repo, 'content').returncode == 2


@pytest.mark.parametrize('term, commits', [('content~=feature', 2), ('content=feature', 2)])
def test_git_content_equals_and_substring_still_answer(repo, term, commits):
    """Control: the two operators content does support."""
    result = _history(repo, term)
    assert result.returncode == 0, result.stderr
    assert len(json.loads(result.stdout)['history']) == commits


@pytest.mark.parametrize('term', ['message!~=feature', 'content!~=feature'])
def test_a_field_ending_in_bang_names_the_operator_it_meant(repo, term):
    result = _history(repo, term)
    assert result.returncode == 2, (term, result.stdout[:200])
    assert '!~' in result.stderr and '!=' in result.stderr, result.stderr


def test_the_same_refusal_on_markdown(tmp_path):
    (tmp_path / 'a.md').write_text('---\ntype: a\n---\n# x\n', encoding='utf-8')
    result = run('markdown', str(tmp_path), '--where', 'type!~=a', '--respect-gitignore', 'off')
    assert result.returncode == 2, result.stdout[:300]
    assert '!~' in result.stderr, result.stderr


def test_the_real_not_contains_operator_still_answers(repo):
    """Control: `!~` is the operator the refusal points to."""
    result = _history(repo, 'message!~feature')
    assert result.returncode == 0, result.stderr
    assert len(json.loads(result.stdout)['history']) == 2
