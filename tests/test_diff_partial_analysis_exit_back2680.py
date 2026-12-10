"""A directory diff with a file it could not analyze is an incomplete answer: exit 3 (BACK-2680).

ast, calls and metrics exit 3 on a tree holding a file whose analysis raised or returned a failure. diff:// over
the same tree did not:

- a git-directory pair disclosed the file in an ``analysis_failed`` warning (BACK-1854, BACK-2672) and exited 0,
  because ``DiffAdapter.execution_facts`` called every answer complete;
- a plain directory pair did not look at the file's outcome at all: a returned failure (the notebook analyzer on
  invalid JSON) left the file out with no warning and exit 0, and a raised one replaced the whole comparison
  with an error.

Each pair now discloses the file, keeps the healthy files' answer and exits 3. A pair with nothing lost still
exits 0.
"""
import json
import subprocess

import pytest

from conftest import _run_reveal_direct

_ENV = {'GIT_AUTHOR_NAME': 'T', 'GIT_AUTHOR_EMAIL': 't@example.com', 'GIT_COMMITTER_NAME': 'T',
        'GIT_COMMITTER_EMAIL': 't@example.com', 'PATH': '/usr/bin:/bin'}
_BAD_NOTEBOOK = '{not json'
_GOOD_NOTEBOOK = '{"cells": [], "metadata": {}, "nbformat": 4, "nbformat_minor": 5}'
_ONE = 'def a():\n    return 1\n'
_TWO = 'def a():\n    return 1\n\ndef c():\n    return 2\n'


def _git(repo, *args):
    subprocess.run(['git', '-C', str(repo), *args], check=True, env={**_ENV, 'HOME': str(repo)}, timeout=60)


def _dirs(tmp_path, notebook):
    left, right = tmp_path / 'left', tmp_path / 'right'
    left.mkdir()
    right.mkdir()
    (left / 'mod.py').write_text(_ONE, encoding='utf-8')
    (right / 'mod.py').write_text(_TWO, encoding='utf-8')
    if notebook is not None:
        (right / 'nb.ipynb').write_text(notebook, encoding='utf-8')
    return left, right


def _repo(tmp_path, notebook):
    pkg = tmp_path / 'pkg'
    pkg.mkdir()
    _git(tmp_path, 'init', '-q')
    (pkg / 'mod.py').write_text(_ONE, encoding='utf-8')
    _git(tmp_path, 'add', '-A')
    _git(tmp_path, 'commit', '-q', '-m', 'one')
    (pkg / 'nb.ipynb').write_text(notebook, encoding='utf-8')
    (pkg / 'mod.py').write_text(_TWO, encoding='utf-8')
    _git(tmp_path, 'add', '-A')
    _git(tmp_path, 'commit', '-q', '-m', 'two')
    return tmp_path


def _answer(*args):
    run = _run_reveal_direct(*args, '--format', 'json')
    return run.returncode, json.loads(run.stdout)


def _failed(doc):
    return [w for w in doc.get('meta', {}).get('warnings', []) if w.get('type') == 'analysis_failed']


def _pair_args(form, left, right):
    return {'subcommand': ['diff', left, right], 'uri': [f'diff://{left}:{right}']}[form]


@pytest.mark.parametrize('form', ['subcommand', 'uri'])
def test_git_directory_pair_with_a_failed_file_exits_3(tmp_path, monkeypatch, form):
    monkeypatch.chdir(_repo(tmp_path, _BAD_NOTEBOOK))
    rc, doc = _answer(*_pair_args(form, 'git://HEAD~1/pkg', 'git://HEAD/pkg'))
    (warning,) = _failed(doc)
    assert warning['field'] == 'right' and warning['files'] == ['pkg/nb.ipynb']
    assert doc['summary']['functions']['added'] == 1  # the healthy file still answers
    assert rc == 3, doc['meta']


@pytest.mark.parametrize('form', ['subcommand', 'uri'])
def test_directory_pair_discloses_a_returned_failure_and_exits_3(tmp_path, form):
    left, right = _dirs(tmp_path, _BAD_NOTEBOOK)
    rc, doc = _answer(*_pair_args(form, left.as_posix(), right.as_posix()))
    failed = _failed(doc)
    assert failed, doc.get('meta')
    (warning,) = failed
    assert warning['field'] == 'right' and warning['files'] == ['nb.ipynb']
    assert 'Expecting property name' in json.dumps(warning['failures'])
    assert doc['summary']['functions']['added'] == 1
    assert rc == 3, doc['meta']


def test_directory_pair_keeps_the_comparison_when_an_analyzer_raises(tmp_path, monkeypatch):
    """A file whose read raised (an unreadable file) is one lost file, not a lost comparison."""
    from reveal.registry import get_analyzer
    left, right = _dirs(tmp_path, None)
    locked = right / 'locked.py'
    locked.write_text('def z():\n    return 0\n', encoding='utf-8')
    analyzer = get_analyzer('x.py', allow_fallback=False)
    original = analyzer.get_structure

    def get_structure(self, *args, **kwargs):
        if self.path.name == 'locked.py':
            raise PermissionError(13, 'Permission denied', str(locked))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(analyzer, 'get_structure', get_structure)
    rc, doc = _answer('diff', left.as_posix(), right.as_posix())
    assert 'error' not in doc, doc.get('meta')
    (warning,) = _failed(doc)
    assert warning['files'] == ['locked.py']
    (record,) = warning['failures']
    assert record['cause'].startswith('PermissionError')
    # The cause is the error's class and strerror, never str(OSError), which embeds the absolute path (BACK-2249);
    # the message names the side as the caller spelled it.
    assert record['path'] == 'locked.py' and record['reason'] == 'PermissionError: Permission denied'
    assert doc['summary']['functions']['added'] == 1
    assert rc == 3, doc['meta']


def test_api_query_discloses_a_directory_pair_failure(tmp_path):
    from reveal import api
    left, right = _dirs(tmp_path, _BAD_NOTEBOOK)
    doc = api.query(f'diff://{left.as_posix()}:{right.as_posix()}')
    (warning,) = _failed(doc)
    assert warning['files'] == ['nb.ipynb']


# Negative controls: nothing lost, nothing changes.

def test_git_directory_pair_without_a_failure_exits_0(tmp_path, monkeypatch):
    monkeypatch.chdir(_repo(tmp_path, _GOOD_NOTEBOOK))
    rc, doc = _answer('diff', 'git://HEAD~1/pkg', 'git://HEAD/pkg')
    assert not _failed(doc)
    assert rc == 0 and doc['summary']['functions']['added'] == 1


@pytest.mark.parametrize('notebook', [_GOOD_NOTEBOOK, None])
def test_directory_pair_without_a_failure_exits_0(tmp_path, notebook):
    left, right = _dirs(tmp_path, notebook)
    rc, doc = _answer('diff', left.as_posix(), right.as_posix())
    assert not _failed(doc)
    assert rc == 0 and doc['summary']['functions']['added'] == 1


def test_file_pair_is_unchanged(tmp_path):
    left, right = _dirs(tmp_path, None)
    rc, doc = _answer('diff', (left / 'mod.py').as_posix(), (right / 'mod.py').as_posix())
    assert rc == 0 and doc['summary']['functions']['added'] == 1 and not _failed(doc)


def test_a_missing_side_is_still_an_invalid_request(tmp_path):
    left, _right = _dirs(tmp_path, None)
    rc, _doc = _answer('diff', left.as_posix(), (tmp_path / 'absent').as_posix())
    assert rc == 2
