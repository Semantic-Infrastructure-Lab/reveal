"""``help://schemas/git`` names the keys the git answers have, each with its type (BACK-3554, review C finding F6).

It named ``contributors``, which no blame has, and left out ``commit_info``, ``stats``, ``total_matches`` and others. Real
answers are read for every type the page declares, each optional key in a request that brings it out.
"""
import json

import pytest

from conftest import _run_reveal_direct

pygit2 = pytest.importorskip('pygit2')

JSON_TYPES = {'string': str, 'integer': int, 'boolean': bool, 'array': list, 'object': dict, 'null': type(None)}
HISTORY = ('--view', 'history')
MONTHS = (*HISTORY, '--bucket', 'month')
# What each type is asked for: plain first, then what brings its optional keys out.
REQUESTS = {
    'git_repository': [('proj',), ('proj', '--where', 'content~=add')],
    'git_ref': [('proj@HEAD~1',), ('proj', *HISTORY), ('proj', *HISTORY, '--where', 'content~=add')],
    'git_file_structure': [('proj/app.py@HEAD~1',), ('proj/bad.xml@HEAD',), ('proj/logo.png@HEAD',)],
    'git_file': [('proj/app.py@HEAD~1', '--detail', 'raw')],
    'git_file_history': [('proj/app.py', *HISTORY), ('proj/app.py', *HISTORY, '--element', 'add'),
                         ('proj/app.py', *HISTORY, '--sort', 'date', '--limit', '1'),
                         ('proj/app.py', *HISTORY, '--where', 'content~=add')],
    'git_directory_history': [('proj/pkg', *HISTORY), ('proj/pkg', *HISTORY, '--sort', 'date', '--limit', '1'),
                              ('proj/pkg', *HISTORY, '--where', 'content~=add')],
    'git_file_diff': [('proj/app.py', '--view', 'diff'), ('proj/app.py', '--view', 'diff', '--element', 'add')],
    'git_timeline': [('proj', *MONTHS), ('proj/app.py', *MONTHS, '--element', 'add')],
    'git_file_blame': [('proj/app.py', '--view', 'blame'), ('proj/app.py', '--view', 'blame', '--element', 'add'),
                       ('proj/app.py', '--view', 'blame', '--ignore-commits', 'HEAD~2')],
    'git_ownership': [('proj', '--view', 'ownership')],
}


@pytest.fixture
def proj(tmp_path, monkeypatch):
    root = tmp_path / 'proj'
    (root / 'pkg').mkdir(parents=True)
    repo = pygit2.init_repository(str(root))
    (root / 'bad.xml').write_text('<a><b></a>', encoding='utf-8')
    (root / 'logo.png').write_bytes(b'\x89PNG\r\n\x1a\n\x00\xff')
    parents = []
    for index in range(3):
        (root / 'app.py').write_text(f'def add(a):\n    return a + {index}\n\n\ndef twice(a):\n    return add(add(a))\n', encoding='utf-8')
        (root / 'pkg' / 'mod.py').write_text(f'X = {index}\n', encoding='utf-8')
        for name in ('app.py', 'pkg/mod.py', 'bad.xml', 'logo.png'):
            repo.index.add(name)
        repo.index.write()
        signature = pygit2.Signature('Ann', 'ann@example.com', 1700000000 + index * 86400, 0)
        parents = [repo.create_commit('HEAD', signature, signature, f'commit {index}', repo.index.write_tree(), parents)]
    monkeypatch.chdir(tmp_path)
    return repo


def _declared():
    run = _run_reveal_direct('help://schemas/git/full', '--format', 'json')
    assert run.returncode == 0, run.stderr
    return {entry['type']: entry['schema']['properties'] for entry in json.loads(run.stdout)['output_types']}


def _answers(kind, repo):
    for argv in REQUESTS[kind]:
        argv = [str(repo.revparse_single(word).id) if word.startswith('HEAD~') else word for word in argv]
        run = _run_reveal_direct('git', *argv, '--format', 'json')
        doc = json.loads(run.stdout)
        assert doc['type'] == kind, (argv, doc)
        if run.returncode == 3:
            doc.pop('error', None)  # a failed answer's, on every noun and type
        yield argv, doc


def _is(value, declared):
    names = declared['type'] if isinstance(declared['type'], list) else [declared['type']]
    return any(type(value) is JSON_TYPES[name] for name in names)


def test_every_type_of_the_page_is_asked():
    assert set(_declared()) == set(REQUESTS)


def _lose_the_search(repo, commit, subpath, pattern):
    from reveal.adapters.git import files
    files._content_search_error = 'the search could not run'
    return False


@pytest.fixture(params=['whole', 'with losses'])
def clone(proj, monkeypatch, request):
    """The repository, and the same one as a shallow clone whose changed-line search fails: each loss adds a key."""
    if request.param == 'with losses':
        from reveal.adapters.git import files
        monkeypatch.setattr(pygit2.Repository, 'is_shallow', property(lambda self: True))
        monkeypatch.setattr(files, '_commit_diff_contains', _lose_the_search)
    return proj


@pytest.mark.parametrize('kind', list(REQUESTS))
def test_the_page_names_every_key_an_answer_has_with_its_type(clone, kind):
    declared = _declared()[kind]
    for argv, doc in _answers(kind, clone):
        assert set(doc) - set(declared) == set(), argv
        assert {key: doc[key] for key in declared if key in doc and not _is(doc[key], declared[key])} == {}, argv


@pytest.mark.parametrize('clone', ['with losses'], indirect=True)
@pytest.mark.parametrize('kind', list(REQUESTS))
def test_an_answer_has_every_key_the_page_names(clone, kind):
    seen = {key for _, doc in _answers(kind, clone) for key in doc}
    assert set(_declared()[kind]) - seen == set()


def test_the_words_the_page_lists_for_detail_are_the_option_s():
    from reveal.adapters.git.params import DETAIL
    words = _declared()['git_file_blame'].get('detail', {}).get('enum')
    assert words == ['normal', 'full'] and set(words) < set(DETAIL.choices)
