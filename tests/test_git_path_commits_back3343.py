"""BACK-3343: which commits touch a path is git's own answer, in every view.

Each view asked "is the path in this commit's tree, and different from some parent's?". So the commit that deleted a
file (or renamed it away, or removed a directory or a function) was in no history, a merge that only brought the
other side up to date was in the list, and history, the timeline and ownership gave three numbers for one file.

Every expected list here is what ``git log`` prints in the fixture, never another answer of reveal's.
"""
import os
import subprocess
from collections import Counter

import pytest

pygit2 = pytest.importorskip('pygit2')

from reveal.adapters.git import GitAdapter
from reveal.adapters.git.churn import get_churn_counts

pytestmark = pytest.mark.component

_GIT_ENV = {'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}


class _Repo:
    """A repository built by git itself, one commit a day from 2026-01-01."""

    def __init__(self, path):
        self.path = path
        self.day = 0
        path.mkdir()
        self.git('init', '-q')
        self.git('symbolic-ref', 'HEAD', 'refs/heads/main')
        for key, value in (('core.autocrlf', 'false'), ('core.fileMode', 'false'), ('commit.gpgSign', 'false')):
            self.git('config', key, value)

    def git(self, *args, who='Ann'):
        when = f'2026-01-{max(self.day, 1):02d}T12:00:00'
        env = {**os.environ, **_GIT_ENV, 'GIT_AUTHOR_DATE': when, 'GIT_COMMITTER_DATE': when}
        for role in ('AUTHOR', 'COMMITTER'):
            env.update({f'GIT_{role}_NAME': who, f'GIT_{role}_EMAIL': f'{who.lower()}@example.com'})
        done = subprocess.run(['git', *args], cwd=str(self.path), env=env, capture_output=True, timeout=60, check=True)
        return done.stdout.decode('utf-8')

    def write(self, name, text):
        target = self.path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode('utf-8'))
        self.git('add', name)

    def commit(self, message, who='Ann'):
        self.day += 1
        self.git('commit', '-q', '-m', message, who=who)

    def merge(self, branch, message, *options):
        self.day += 1
        self.git('merge', '-q', '--no-ff', '-m', message, *options, branch)

    def log(self, *args, form='%s'):
        return self.git('log', f'--format={form}', *args).splitlines()


@pytest.fixture(scope='module')
def repo(tmp_path_factory):
    """Each path has one shape of history: see the messages. ``pkg/back.py`` is the manager's seven-commit case."""
    r = _Repo(tmp_path_factory.mktemp('back3343') / 'repo')
    for name in ('pkg/back.py', 'pkg/plain.py', 'gone.py', 'old.py', 'gonedir/x.py', 'both.py', 'dropped.py', 'tool.sh'):
        r.write(name, f'# {name}\n' + ''.join(f'{i}\n' for i in range(9)))
    r.commit('add all')
    r.write('pkg/back.py', 'two\n')
    r.write('gone.py', 'two\n')
    r.commit('fix back and gone', who='Bob')
    r.git('rm', '-q', 'pkg/back.py')
    r.commit('fix: delete back', who='Bob')
    r.git('rm', '-q', 'gone.py')
    r.commit('delete gone')
    r.git('mv', 'old.py', 'new.py')
    r.commit('rename old to new')
    r.git('rm', '-q', '-r', 'gonedir')
    r.commit('remove gonedir')
    r.git('update-index', '--chmod=+x', 'tool.sh')
    r.commit('make tool executable')

    # A side branch that leaves back.py alone while main adds it again: the merge differs from one parent only.
    r.git('branch', 'quiet')
    r.write('pkg/back.py', 'three\n')
    r.commit('add back again')
    r.git('checkout', '-q', '-f', 'quiet')
    r.write('side.txt', 's\n')
    r.commit('side only')
    r.git('checkout', '-q', '-f', 'main')
    r.merge('quiet', 'merge quiet')

    # Both sides change both.py (far apart): the merge differs from each parent.
    r.git('branch', 'busy')
    lines = [f'{i}\n' for i in range(9)]
    r.write('both.py', '# main\n' + ''.join(lines))
    r.commit('main edits both')
    r.git('checkout', '-q', '-f', 'busy')
    r.write('both.py', '# both.py\n' + ''.join(lines[:-1]) + 'side\n')
    r.commit('side edits both', who='Bob')
    r.git('checkout', '-q', '-f', 'main')
    r.merge('busy', 'merge busy')

    # The merge throws the side's edit away: git log leaves that edit out, --full-history lists it.
    r.git('branch', 'lost')
    r.write('pkg/plain.py', 'main\n')
    r.commit('main edits plain')
    r.git('checkout', '-q', '-f', 'lost')
    r.write('dropped.py', 'lost\n')
    r.commit('edit that the merge drops', who='Bob')
    r.git('checkout', '-q', '-f', 'main')
    r.merge('lost', 'merge lost', '-s', 'ours')
    return r


PRESENT = ['pkg/back.py', 'pkg/plain.py', 'new.py', 'both.py', 'dropped.py', 'tool.sh', 'pkg', 'side.txt']
ABSENT = ['gone.py', 'old.py', 'gonedir', 'gonedir/x.py']
# The merge switch of a view, and the git log that answers it.
MERGES = {'omitted': ({}, []), 'off': ({'no_merges': '1'}, ['--no-merges']), 'on': ({'no_merges': '0'}, ['--full-history'])}


def _answer(repo, path, **query):
    return GitAdapter(path=str(repo.path), subpath=path, query={'limit': '0', **query}).get_structure()


def _messages(answer):
    return [commit['message'] for commit in answer['commits']]


def test_the_fixture_holds_the_cases_it_is_named_for(repo):
    """git's own lists, written out once: a fixture that lost a case would leave the comparisons below empty."""
    assert repo.log('--', 'pkg/back.py') == ['add back again', 'fix: delete back', 'fix back and gone', 'add all']
    assert repo.log('--full-history', '--', 'pkg/back.py')[0] == 'merge quiet'
    assert repo.log('--', 'both.py') == ['merge busy', 'side edits both', 'main edits both', 'add all']
    assert repo.log('--', 'dropped.py') == ['add all']
    assert repo.log('--full-history', '--', 'dropped.py') == ['merge lost', 'edit that the merge drops', 'add all']
    assert repo.log('--', 'gone.py') == ['delete gone', 'fix back and gone', 'add all']
    assert repo.log('--', 'old.py') == ['rename old to new', 'add all']
    assert repo.log('--', 'gonedir') == ['remove gonedir', 'add all']
    assert repo.log('--', 'tool.sh') == ['make tool executable', 'add all']


@pytest.mark.parametrize('merges', MERGES)
@pytest.mark.parametrize('path', PRESENT + ABSENT)
def test_history_lists_the_commits_git_log_lists(repo, path, merges):
    query, options = MERGES[merges]
    assert sorted(_messages(_answer(repo, path, type='history', **query))) == sorted(repo.log(*options, '--', path))


@pytest.mark.parametrize('merges', MERGES)
@pytest.mark.parametrize('path', PRESENT + ABSENT)
def test_the_timeline_counts_the_commits_git_log_lists(repo, path, merges):
    query, options = MERGES[merges]
    answer = _answer(repo, path, type='history', bucket='month', **query)
    assert answer['commit_count'] == len(repo.log(*options, '--', path))


@pytest.mark.parametrize('query, options', [({}, ['--no-merges']), ({'merges': '0'}, ['--no-merges']),
                                            ({'merges': '1'}, ['--full-history'])], ids=['omitted', 'off', 'on'])
@pytest.mark.parametrize('path', PRESENT)
def test_ownership_credits_the_commits_git_log_lists(repo, path, query, options):
    answer = GitAdapter(path=str(repo.path), subpath=path, query={'type': 'ownership', **query}).get_structure()
    assert {a['name']: a['commits'] for a in answer['authors']} == Counter(repo.log(*options, '--', path, form='%an'))


@pytest.mark.parametrize('path', ['pkg/back.py', 'gone.py', 'pkg'])
def test_filters_read_the_same_commits(repo, path):
    """The commit a filter missed was the deletion: its message says fix."""
    fixes = [message for message in repo.log('--', path) if 'fix' in message]
    assert fixes
    answer = GitAdapter(path=str(repo.path), subpath=path, query='type=history&limit=0&message~=fix').get_structure()
    assert _messages(answer) == fixes
    for bound, option in (('since=2026-01-03', '--since=2026-01-03T00:00:00'),
                          ('until=2026-01-03', '--until=2026-01-03T23:59:59')):
        answer = GitAdapter(path=str(repo.path), subpath=path, query=f'type=history&limit=0&{bound}').get_structure()
        assert _messages(answer) == repo.log(option, '--', path) != []


# Metrics documents merges as counted unless --merges off: its default is the other views' --merges on.
@pytest.mark.parametrize('no_merges, options', [(False, ['--full-history']), (True, ['--no-merges'])],
                         ids=['merges', 'no-merges'])
def test_churn_counts_the_commits_git_log_lists_for_every_file(repo, no_merges, options):
    paths = sorted(set(repo.git('log', '--format=', '--name-only', '--no-renames', '-m').split()))
    assert {'gone.py', 'old.py', 'dropped.py', 'pkg/back.py'} <= set(paths)
    expected = {path: len(repo.log(*options, '--', path)) for path in paths}
    counts = get_churn_counts(pygit2.Repository(str(repo.path)), 'HEAD', None, no_merges=no_merges)
    assert counts == {path: count for path, count in expected.items() if count}


@pytest.mark.parametrize('day', ['09', '14'])
def test_churn_since_a_date_counts_what_git_log_since_counts(repo, day):
    since = f'2026-01-{day}T00:00:00'
    counts = get_churn_counts(pygit2.Repository(str(repo.path)), 'HEAD', None, since=since)
    expected = {path: len(repo.log('--full-history', f'--since={since}', '--', path)) for path in PRESENT if path != 'pkg'}
    assert counts == {path: count for path, count in expected.items() if count}


def test_a_merge_older_than_the_date_still_decides_which_side_churn_reads(tmp_path):
    """The side's commit has a later date than the merge that dropped it (two clocks): git log does not list it."""
    r = _Repo(tmp_path / 'repo')
    r.write('x.py', '1\n')
    r.commit('add x')
    r.git('branch', 'side')
    r.write('y.py', '1\n')
    r.commit('add y')
    r.git('checkout', '-q', '-f', 'side')
    r.day = 19
    r.write('x.py', '2\n')
    r.commit('edit x on a fast clock')
    r.git('checkout', '-q', '-f', 'main')
    r.day = 4
    r.merge('side', 'merge side', '-s', 'ours')
    r.day = 20
    r.write('y.py', '2\n')
    r.commit('edit y')
    assert (r.log('--no-merges', '--', 'x.py'), r.log('--no-merges', '--', 'y.py')) == (['add x'], ['edit y', 'add y'])
    counts = get_churn_counts(pygit2.Repository(str(r.path)), 'HEAD', None, since='2026-01-10T00:00:00', no_merges=True)
    assert counts == {'y.py': 1}


@pytest.fixture(scope='module')
def elements(tmp_path_factory):
    """``m.py`` holds ``f`` (two lines) and ``g``; ``f`` is changed, removed and written again."""
    r = _Repo(tmp_path_factory.mktemp('back3343e') / 'repo')
    pad = ''.join(f'# {i}\n' for i in range(6))

    def source(f, g):
        return (f'def f():\n    return {f}\n\n' if f else '') + pad + f'\ndef g():\n    return {g}\n'

    r.write('m.py', source(1, 1))
    r.commit('add f and g')
    r.write('m.py', source(1, 2))
    r.commit('change g')
    r.write('m.py', source(2, 2))
    r.commit('change f')
    r.git('tag', 'before')
    r.write('m.py', source(None, 2))
    r.commit('remove f')
    r.git('tag', 'removed')
    r.write('m.py', source(3, 2))
    r.commit('write f again')
    r.git('branch', 'side')
    r.write('m.py', source(4, 2))
    r.commit('change f on main')
    r.git('checkout', '-q', '-f', 'side')
    r.write('m.py', source(3, 3))
    r.commit('change g on side')
    r.git('checkout', '-q', '-f', 'main')
    r.merge('side', 'merge side')
    return r


def _commits_of_f(repo, ref):
    """What git says changed ``f``: its line log on each side of the removal, and the commits that add or remove its
    ``def`` line."""
    found = set(repo.log('-S', 'def f():', ref, '--', 'm.py'))
    for tip in {'before', ref} - {'removed'}:  # the line log needs the lines at its tip
        found |= set(repo.log('-s', '-L', '/^def f/,+2:m.py', tip))
    return found


@pytest.mark.parametrize('ref', ['HEAD', 'removed'])
def test_an_element_has_the_commits_git_gives_its_lines(elements, ref):
    expected = _commits_of_f(elements, ref)
    assert {'remove f', 'change f', 'add f and g'} <= expected and not any('g' == m[-1:] for m in expected - {'add f and g'})
    answer = GitAdapter(path=str(elements.path), ref=ref, subpath='m.py',
                        query={'type': 'history', 'element': 'f', 'limit': '0'}).get_structure()
    assert sorted(_messages(answer)) == sorted(expected)


def test_a_path_only_a_dropped_side_held_is_not_called_unknown(tmp_path):
    """git log prints nothing for it, so neither does history; the message must not say no commit ever held it."""
    from reveal.errors import MissingResourceError
    r = _Repo(tmp_path / 'repo')
    r.write('a.py', '1\n')
    r.commit('add a')
    r.git('branch', 'side')
    r.write('a.py', '2\n')
    r.commit('edit a')
    r.git('checkout', '-q', '-f', 'side')
    r.write('only_side.py', '1\n')
    r.commit('add only_side')
    r.git('checkout', '-q', '-f', 'main')
    r.merge('side', 'merge side', '-s', 'ours')
    assert r.log('--', 'only_side.py') == []
    with pytest.raises(MissingResourceError, match='--merges on'):
        _answer(r, 'only_side.py', type='history')
    full = _messages(_answer(r, 'only_side.py', type='history', no_merges='0'))
    assert full == r.log('--full-history', '--', 'only_side.py') == ['merge side', 'add only_side']
