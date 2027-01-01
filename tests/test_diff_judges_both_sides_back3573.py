"""``reveal diff`` judges both sides before it declines a pair: a side that is not there, or that ``reveal FILE`` refuses, is an
invalid request, exit 2, whichever side it is and whatever the other one holds (BACK-3573).

A left side with nothing to compare (JSON, Markdown, a README) declined the pair, exit 0, before the right one was read.
"""
import json
import os

import pytest

from conftest import _run_reveal_direct

pygit2 = pytest.importorskip('pygit2')

# What each side is by itself, and for an invalid one the word its error names it by.
COMPARED, DECLINED = 'compared', 'declined'
SIDES = {
    'app.py': COMPARED, '.': COMPARED, 'git://app.py@HEAD': COMPARED, 'git://HEAD/app.py': COMPARED,
    'README': DECLINED, 'data.json': DECLINED, 'notes.md': DECLINED, 'rows.xml': DECLINED, 'env://': DECLINED,
    'git://HEAD/README': DECLINED, 'git://data.json@HEAD': DECLINED,
    'logo.png': 'logo.png', 'nosuch': 'nosuch', 'nosuch.json': 'nosuch.json', 'git://logo.png@HEAD': 'logo.png',
    'git://gone.py@HEAD': 'gone.py', 'git://HEAD/gone.py': 'gone.py', 'git://app.py@noref': 'noref',
}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A repository with a file of each kind."""
    (tmp_path / 'app.py').write_text('def add(a):\n    return a\n', encoding='utf-8')
    (tmp_path / 'README').write_text('hi\n', encoding='utf-8')
    (tmp_path / 'data.json').write_text('{"a": 1}\n', encoding='utf-8')
    (tmp_path / 'notes.md').write_text('# Title\n\ntext\n', encoding='utf-8')
    (tmp_path / 'rows.xml').write_text('<a><b/></a>\n', encoding='utf-8')
    (tmp_path / 'logo.png').write_bytes(b'\x89PNG\r\n\x1a\n\x00\x01\xff')
    repo = pygit2.init_repository(str(tmp_path))
    repo.index.add_all()
    repo.index.write()
    signature = pygit2.Signature('Ann', 'ann@example.com', 1700000000, 0)
    repo.create_commit('HEAD', signature, signature, 'one', repo.index.write_tree(), [])
    monkeypatch.chdir(tmp_path)
    return tmp_path


def answered(*sides):
    run = _run_reveal_direct('diff', *sides, '--format', 'json')
    return run.returncode, json.loads(run.stdout)


@pytest.mark.parametrize('left', list(SIDES))
def test_every_pair_of_sides(folder, left):
    for right in SIDES:
        code, document = answered(left, right)
        kinds = [SIDES[left], SIDES[right]]
        invalid = [kind for kind in kinds if kind not in (COMPARED, DECLINED)]
        if invalid:
            assert (code, [error['code'] for error in document['meta']['errors']]) == (2, ['invalid_request']), (left, right)
            assert invalid[0] in document['error'] and 'applicable' not in document, (left, right)
        elif DECLINED in kinds:
            assert (code, document['applicable'], document['meta']['errors']) == (0, False, []), (left, right)
            declined = left if kinds[0] == DECLINED else right
            assert f'diff:// compares functions, classes and imports; {declined} (' in document['reason'], (left, right)
        else:
            assert code == 0 and 'functions' in document['diff'], (left, right)


def test_one_element_of_the_pair(folder):
    assert answered('data.json', 'nosuch.py/add')[0] == 2
    assert answered('data.json', 'logo.png/add')[0] == 2
    assert answered('data.json', 'app.py/add')[1]['applicable'] is False


def test_the_text_and_the_python_api_say_it_too(folder):
    from reveal import api
    from reveal.errors import RequestValidationError
    run = _run_reveal_direct('diff', 'README', 'nosuch')
    assert (run.returncode, run.stdout) == (2, '') and 'File not found: nosuch' in run.stderr
    with pytest.raises(FileNotFoundError, match='File not found: nosuch'):
        api.query('diff://data.json:nosuch')
    with pytest.raises(RequestValidationError, match='No analyzer found for file: logo.png'):
        api.query('diff://data.json:logo.png')


def test_a_git_side_outside_every_repository(tmp_path_factory, monkeypatch):
    folder = tmp_path_factory.mktemp('plain')
    monkeypatch.chdir(folder)
    monkeypatch.setenv('GIT_CEILING_DIRECTORIES', str(folder.parent))
    (folder / 'README').write_text('hi\n', encoding='utf-8')
    assert answered('README', 'git://HEAD/zz')[0] == 2


@pytest.mark.skipif(not hasattr(os, 'geteuid') or os.geteuid() == 0, reason='root reads every file')
def test_a_side_that_could_not_be_read_is_a_failed_analysis(folder):
    """Exit 3, also beside a side with nothing to compare; a side that is not there is still the request's fault."""
    (folder / 'locked.py').write_text('x = 1\n', encoding='utf-8')
    (folder / 'locked.py').chmod(0)
    assert answered('locked.py', 'app.py')[0] == answered('app.py', 'locked.py')[0] == 3
    assert answered('locked.py', 'README')[0] == answered('README', 'locked.py')[0] == 3
    assert answered('locked.py', 'nosuch')[0] == answered('nosuch', 'locked.py')[0] == 2
