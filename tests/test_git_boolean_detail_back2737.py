"""Git ``detail`` takes one level of the one scale (normal|full|raw) on every form (BACK-2737, D21).

A typed ``detail=True`` answered as ``full`` on the URI form (``api.query('git://F', detail=True)``) but exited 2
on the noun form (``api.query('git', F, detail=True)``, "got 'true'"), because the noun form spells True as the word
``true`` and the URI form passed it to the shared codec, which still read a boolean as the old two-level spelling.
Calls retired that spelling (``value:calls.detail=true|false``, BACK-2774); git now does the same, so both forms and
the CLI refuse True/False alike and name the level that answers.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_direct as run  # noqa: E402

from reveal.api import query  # noqa: E402
from reveal.errors import RequestValidationError  # noqa: E402

pygit2 = pytest.importorskip('pygit2')
pytestmark = [pytest.mark.unit]


@pytest.fixture
def repo_path(tmp_path):
    repo = pygit2.init_repository(str(tmp_path))
    parent = []
    for i in range(2):
        (tmp_path / 'code.py').write_text(f'def answer():\n    return {i}\n', encoding='utf-8')
        repo.index.add('code.py')
        repo.index.write()
        sig = pygit2.Signature('Dev', 'dev@example.com', 1700000000 + i, 0)
        parent = [repo.create_commit('HEAD', sig, sig, f'change {i}', repo.index.write_tree(), parent)]
    return tmp_path


@pytest.mark.parametrize('value,level', [(True, 'full'), (False, 'normal')])
@pytest.mark.expects_refusal
def test_a_boolean_detail_is_refused_alike_on_both_forms(repo_path, value, level):
    target = (repo_path / 'code.py').as_posix()
    for form in (lambda: query(f'git://{target}', view='blame', detail=value),
                 lambda: query('git', target, view='blame', detail=value)):
        with pytest.raises(RequestValidationError, match=f'--detail {level}'):
            form()


def test_the_level_answers_equally_on_both_forms(repo_path):
    target = (repo_path / 'code.py').as_posix()
    uri = query(f'git://{target}', view='blame', detail='full')
    noun = query('git', target, view='blame', detail='full')
    assert uri['type'] == noun['type'] == 'git_file_blame'
    assert uri['hunks'] == noun['hunks']


@pytest.mark.parametrize('word,level', [('true', 'full'), ('false', 'normal')])
@pytest.mark.expects_refusal
def test_the_cli_refuses_the_two_level_words(repo_path, word, level):
    target = (repo_path / 'code.py').as_posix()
    result = run('git', target, '--view', 'blame', '--detail', word, '--format', 'json')
    assert result.returncode == 2, result.stderr
    assert f'--detail {level}' in json.loads(result.stdout)['error']
