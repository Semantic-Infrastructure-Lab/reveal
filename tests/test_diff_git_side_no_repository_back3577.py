"""A git side of ``reveal diff`` in a folder that is no repository is the request's fault, exit 2, with one sentence, in both
spellings and on either side (BACK-3577): ``git://PATH@REF`` was a failed analysis, exit 3.
"""
import json

import pytest

from conftest import _run_reveal_direct

pytest.importorskip('pygit2')

SPELLINGS = {'README': ('git://README@HEAD', 'git://HEAD/README'), 'app.py': ('git://app.py@HEAD', 'git://HEAD/app.py'),
             '.': ('git://.@HEAD', 'git://HEAD/.')}


@pytest.fixture
def plain(tmp_path_factory, monkeypatch):
    """A folder in no repository, with a file diff compares and one it declines."""
    folder = tmp_path_factory.mktemp('plain')
    monkeypatch.chdir(folder)
    monkeypatch.setenv('GIT_CEILING_DIRECTORIES', str(folder.parent))
    (folder / 'README').write_text('hi\n', encoding='utf-8')
    (folder / 'app.py').write_text('def add(a):\n    return a\n', encoding='utf-8')
    return folder


@pytest.mark.parametrize('named, side', [(name, side) for name, pair in SPELLINGS.items() for side in pair])
@pytest.mark.parametrize('other', ['README', 'app.py', '.'])
def test_it_exits_2_and_names_the_side(plain, named, side, other):
    for pair in ((side, other), (other, side)):
        run = _run_reveal_direct('diff', *pair, '--format', 'json')
        document = json.loads(run.stdout)
        assert (run.returncode, document['error']) == (2, f'Not a git repository: {named}'), pair
        assert [error['code'] for error in document['meta']['errors']] == ['invalid_request'], pair


def test_the_plain_git_read_still_declines(plain):
    """The control: ``reveal git README`` there is not applicable, exit 0, as before."""
    run = _run_reveal_direct('git', 'README', '--format', 'json')
    assert (run.returncode, json.loads(run.stdout)['applicable']) == (0, False)
