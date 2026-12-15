"""BACK-1690: an absolute git:// directory inside a work tree scopes to that directory.

``git:///abs/repo/sub?type=ownership`` (today ``git:///abs/repo/sub --view ownership``) answered for the whole repository ("Ownership
(Repository): .") because the parser read every absolute directory as a repo root,
while the relative spelling ``git://sub?type=ownership`` scoped to ``sub``. The two
spellings of one directory must give the same answer; the work-tree root itself,
the relative spelling and a path outside any repo keep today's output.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytest.importorskip('pygit2')

from reveal.utils.path_utils import to_posix

from conftest import _run_reveal_direct, without_request_note_lines, without_request_notes  # noqa: E402

pytestmark = [
    pytest.mark.cli,  # the git:// and overview:// entry points via _run_reveal_direct (BACK-1149)
    pytest.mark.skipif(shutil.which('git') is None, reason='git not installed'),
]

# Every git:// view that takes a path (help://schemas/git: --view history|blame|diff|ownership, the
# log alias until the cut, the bucketed timeline and the default file-content view).
VIEWS = [('--view', 'ownership'), ('--view', 'history'),
         pytest.param(('--view', 'log'), marks=pytest.mark.until_cut),  # history's retiring alias
         ('--view', 'history', '--bucket', 'month'), ('--view', 'blame'), ('--view', 'diff'), ()]
# The relative reference's exit per (subdirectory, view): a directory has no blame or file content, and an untracked
# directory has no history at HEAD but an (empty) timeline. The equality below is only evidence when both answered.
ANSWERS = {('sub', 'ownership'), ('sub', 'history'), ('sub', 'log'), ('sub', 'history-month'), ('sub', 'diff'),
           ('untracked', 'history-month')}
ANSWERS |= {('sub/deep', view) for sub, view in ANSWERS if sub == 'sub'}


def _view_id(view) -> str:
    return '-'.join(word for word in view if not word.startswith('--')) or 'content'


def _git(root: Path, *args: str, author: str = 'alice', date: str = '2026-01-01T12:00:00') -> None:
    env = dict(os.environ, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    subprocess.run(
        ['git', '-C', str(root), '-c', f'user.name={author}', '-c', f'user.email={author}@example.com',
         '-c', 'commit.gpgsign=false', '-c', 'core.excludesFile=', *args],
        check=True, capture_output=True, text=True, encoding='utf-8', env=env, timeout=30,
    )


def _commit(root: Path, rel: str, text: str, message: str, author: str, date: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding='utf-8')
    _git(root, 'add', rel)
    _git(root, 'commit', '-q', '-m', message, author=author, date=date)


@pytest.fixture
def layout(tmp_path):
    """tmp/repo: 4 commits, 2 of them under sub/, 1 under sub/deep/; tmp itself is no repo."""
    repo = tmp_path / 'repo'
    repo.mkdir()
    _git(repo, 'init', '-q')
    _commit(repo, 'top.py', 'a = 1\n', 'root one', 'alice', '2026-01-01T12:00:00')
    _commit(repo, 'sub/a.py', 'b = 1\n', 'sub one', 'bob', '2026-01-02T12:00:00')
    _commit(repo, 'sub/deep/b.py', 'c = 1\n', 'deep one', 'bob', '2026-01-03T12:00:00')
    _commit(repo, 'top.py', 'a = 2\n', 'root two', 'alice', '2026-01-04T12:00:00')
    (repo / 'untracked').mkdir()
    (repo / 'untracked' / 'u.py').write_text('u = 1\n', encoding='utf-8')
    (tmp_path / 'norepo').mkdir()
    return tmp_path, repo


def _reveal(cwd: Path, uri: str, *flags: str):
    old = os.getcwd()
    os.chdir(cwd)
    try:
        return _run_reveal_direct(uri, *flags)
    finally:
        os.chdir(old)


def _abs(path: Path) -> str:
    return path.as_posix()


def _answer(result, typed: str):
    """(exit, JSON, stderr); an error envelope's ``source`` echoes the typed resource, so it is checked and dropped."""
    data = without_request_notes(json.loads(result.stdout))  # each spelling's own note names its own path (BACK-2716)
    if 'error' in data:
        assert data.pop('source') == typed.partition('?')[0]
    return result.returncode, data, without_request_note_lines(result.stderr)


@pytest.mark.parametrize('view', VIEWS)
@pytest.mark.parametrize('sub', ['sub', 'sub/deep', 'untracked'])
def test_absolute_subdir_answers_like_the_relative_spelling(layout, sub, view):
    parent, repo = layout
    typed = f'{_abs(repo)}/{sub}'
    relative = _reveal(repo, f'git://{sub}', *view, '--format', 'json')
    absolute = _reveal(parent, f'git://{typed}', *view, '--format', 'json')
    reference = _answer(relative, sub)
    # the reference answered for its own path, or failed on it, never on the request's spelling
    assert reference[0] == (0 if (sub, _view_id(view)) in ANSWERS else 2), reference
    assert reference[1]['type'].startswith('git_') and 'deprecated' not in reference[1].get('error', ''), reference
    if reference[0]:
        assert sub in reference[1]['error'], reference
    assert _answer(absolute, typed) == reference


@pytest.mark.until_cut  # git's ?type= query string retires (--view)
@pytest.mark.parametrize('sub', ['sub', 'sub/deep'])
def test_absolute_subdir_query_string_answers_like_the_relative_spelling(layout, sub):
    parent, repo = layout
    typed = f'{_abs(repo)}/{sub}?type=ownership'
    relative = _reveal(repo, f'git://{sub}?type=ownership', '--format', 'json')
    absolute = _reveal(parent, f'git://{typed}', '--format', 'json')
    assert relative.returncode == 0
    assert _answer(absolute, typed) == _answer(relative, f'{sub}?type=ownership')


@pytest.mark.parametrize('sub, commits, messages', [
    ('sub', 2, ['deep one', 'sub one']),
    ('sub/deep', 1, ['deep one']),
])
def test_absolute_subdir_scope_names_the_subdir(layout, sub, commits, messages):
    parent, repo = layout
    uri = f'git://{_abs(repo)}/{sub}'
    owners = _reveal(parent, uri, '--view', 'ownership', '--format', 'json')
    data = json.loads(owners.stdout)
    assert owners.returncode == 0
    assert (data['path'], data['source_type'], data['total_commits']) == (sub, 'directory', commits)
    assert [a['name'] for a in data['authors']] == ['bob']

    history = json.loads(_reveal(parent, uri, '--view', 'history', '--format', 'json').stdout)
    assert (history['path'], history['source_type']) == (sub, 'directory')
    assert [c['message'] for c in history['commits']] == messages

    text = _reveal(parent, uri, '--view', 'ownership')
    assert f'Ownership (Directory): {sub} @ HEAD' in text.stdout
    assert f'Commits: {commits} ' in text.stdout


def test_overview_of_absolute_subdir_maps_its_own_scope(layout):
    """Absolute map targets retain their spelling without requesting Git history."""
    parent, repo = layout
    result = _reveal(parent, 'overview', f'{_abs(repo)}/sub', '--format', 'json')
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data['path'] == data['source'] == _abs(repo) + '/sub'
    assert data['scope']['total_code_files'] == 2
    assert data['map']['metadata']['scanned_files'] == 2
    assert data['map_status'] == 'complete' and 'git_log' not in data


@pytest.mark.parametrize('view', VIEWS)
@pytest.mark.parametrize('spelling', ['root', 'root/', 'root/.git'])
def test_work_tree_root_keeps_the_repository_view(layout, spelling, view):
    """Negative control: the work tree (or its .git dir) spelled absolutely is the repo, byte for byte."""
    parent, repo = layout
    target = _abs(repo) + spelling[len('root'):]
    expected = _reveal(repo, 'git://.', *view)
    assert expected.returncode == 0 and expected.stdout, expected.stderr
    actual = _reveal(parent, f'git://{target}', *view)
    actual_text, expected_text = actual.stdout, expected.stdout
    if not view:
        actual_heading, _, actual_text = actual_text.partition('\n')
        expected_heading, _, expected_text = expected_text.partition('\n')
        assert actual_heading.removeprefix('Repository: ').rstrip('/\\') == to_posix(repo)
        assert expected_heading == 'Repository: .'
    assert (actual.returncode, actual_text, without_request_note_lines(actual.stderr)) == \
        (expected.returncode, expected_text, without_request_note_lines(expected.stderr))


def test_repository_view_counts_every_commit(layout):
    """Negative control: the root's ownership is repo-wide (4 commits, both authors)."""
    parent, repo = layout
    data = json.loads(_reveal(parent, f'git://{_abs(repo)}', '--view', 'ownership', '--format', 'json').stdout)
    assert (data['source_type'], data['total_commits']) == ('repository', 4)
    assert sorted(a['name'] for a in data['authors']) == ['alice', 'bob']


def test_relative_spelling_is_unchanged(layout):
    """Negative control: the spelling that always scoped correctly still does."""
    _, repo = layout
    data = json.loads(_reveal(repo, 'git://sub', '--view', 'ownership', '--format', 'json').stdout)
    assert (data['path'], data['source_type'], data['total_commits']) == ('sub', 'directory', 2)


def test_absolute_dir_outside_any_repo_is_still_not_applicable(layout):
    """Negative control: no repository above the path says so instead of answering."""
    parent, _ = layout
    target = _abs(parent / 'norepo')
    result = _reveal(parent, f'git://{target}', '--view', 'ownership')
    output = result.stdout + result.stderr
    assert f'not applicable: Not a git repository: {target}' in output
    assert 'Ownership' not in output
