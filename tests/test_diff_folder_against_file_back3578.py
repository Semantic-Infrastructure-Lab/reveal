"""``reveal diff FOLDER FILE`` is refused, exit 2, naming both kinds (BACK-3578). A folder's elements are keyed by their file
and a file's are not, so the same function read as added and removed.
"""
import json

import pytest

from conftest import _run_reveal_direct

pygit2 = pytest.importorskip('pygit2')

FOLDERS = ['pkg', 'git://HEAD/pkg', 'git://pkg@HEAD']
FILES = ['app.py', 'git://app.py@HEAD', 'git://HEAD/app.py', 'README', 'data.json']


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / 'pkg').mkdir()
    for name in ('app.py', 'pkg/app.py'):
        (tmp_path / name).write_text('def add(a):\n    return a\n', encoding='utf-8')
    (tmp_path / 'README').write_text('hi\n', encoding='utf-8')
    (tmp_path / 'data.json').write_text('{"a": 1}\n', encoding='utf-8')
    repo = pygit2.init_repository(str(tmp_path))
    repo.index.add_all()
    repo.index.write()
    signature = pygit2.Signature('Ann', 'ann@example.com', 1700000000, 0)
    repo.create_commit('HEAD', signature, signature, 'one', repo.index.write_tree(), [])
    monkeypatch.chdir(tmp_path)


def answered(*sides):
    run = _run_reveal_direct('diff', *sides, '--format', 'json')
    return run.returncode, json.loads(run.stdout)


@pytest.mark.parametrize('file', FILES)
@pytest.mark.parametrize('folder', FOLDERS)
def test_the_pair_is_refused_either_way_round(project, folder, file):
    code, document = answered(folder, file)
    assert (code, [error['code'] for error in document['meta']['errors']]) == (2, ['invalid_request'])
    assert document['error'].startswith(f'diff does not compare a folder against a file: {folder} is a folder, {file} is a file.')
    code, document = answered(file, folder)
    assert code == 2
    assert document['error'].startswith(f'diff does not compare a folder against a file: {file} is a file, {folder} is a folder.')


@pytest.mark.parametrize('pair', [(a, b) for a in FOLDERS for b in FOLDERS] + [(a, b) for a in FILES[:3] for b in FILES[:3]])
def test_two_of_a_kind_are_compared(project, pair):
    """The same function on both sides: nothing added, removed or modified."""
    code, document = answered(*pair)
    assert (code, document['summary']['functions']) == (0, {'added': 0, 'removed': 0, 'modified': 0})


def test_a_side_that_is_neither_is_declined(project):
    assert [answered(*pair)[1]['applicable'] for pair in (('pkg', 'env://'), ('env://', 'pkg'))] == [False, False]


def test_one_element_of_the_pair_is_still_compared(project):
    """An element is found by its name on each side, whatever file holds it."""
    code, document = answered('pkg', 'app.py/add')
    assert (code, document['change']) == (0, 'unchanged')
