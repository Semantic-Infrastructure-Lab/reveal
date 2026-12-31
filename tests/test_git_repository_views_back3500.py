"""``git REPO --view diff`` and ``--view blame`` are refused, not answered with the history (BACK-3500).

A diff is read from a file or a directory and a blame from a file. A repository (or a repository at a ref) has neither
in its address, and Git answered both with its commit history: exit 0, no warning, one document for three views. The
rule: two different views of one resource never give one document. The views are the declaration's own choices, so a
view added later is held to it.
"""
import itertools
import json

import pytest

from conftest import _run_reveal_direct
from reveal.errors import RequestValidationError

pygit2 = pytest.importorskip('pygit2')

from reveal.adapters.git.params import VIEW  # noqa: E402

REPOSITORY = ('proj', 'proj@HEAD', 'proj@HEAD~1')
RESOURCES = (*REPOSITORY, 'proj/app.py', 'proj/app.py@HEAD~1', 'proj/pkg', 'proj/pkg@HEAD~1')
NEEDS = {'diff': 'a file or directory', 'blame': 'a file'}


@pytest.fixture
def proj(tmp_path, monkeypatch):
    root = tmp_path / 'proj'
    (root / 'pkg').mkdir(parents=True)
    repo = pygit2.init_repository(str(root))
    parents = []
    for index in range(3):
        for name in ('app.py', 'pkg/mod.py'):
            (root / name).write_text(f'def serve():\n    return {index}\n', encoding='utf-8')
            repo.index.add(name)
        repo.index.write()
        signature = pygit2.Signature('Ann', 'ann@example.com', 1700000000 + index * 86400, 0)
        parents = [repo.create_commit('HEAD', signature, signature, f'commit {index}', repo.index.write_tree(),
                                      parents)]
    monkeypatch.chdir(tmp_path)
    return root


def _json(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    return run, json.loads(run.stdout)


def _refused(run, doc, view):
    assert run.returncode == 2, (run.returncode, run.stdout[:300], run.stderr)
    assert f'--view {view} needs {NEEDS[view]}:' in doc['error'], doc
    assert doc['meta']['errors'][0]['code'] == 'invalid_request', doc
    assert 'commit' not in doc and 'history' not in doc, doc


@pytest.mark.parametrize('resource', RESOURCES)
def test_two_views_of_one_resource_never_give_one_document(proj, resource):
    answers = {}
    for view in VIEW.choices:
        run, doc = _json('git', resource, '--view', view)
        if run.returncode == 0:
            answers[view] = doc
    assert {'history', 'ownership'} <= set(answers), sorted(answers)
    same = [pair for pair in itertools.combinations(answers, 2) if answers[pair[0]] == answers[pair[1]]]
    assert same == []


@pytest.mark.parametrize('view', NEEDS)
@pytest.mark.parametrize('resource', REPOSITORY)
@pytest.mark.parametrize('form', ['noun', 'uri'])
def test_a_repository_has_no_diff_or_blame(proj, form, resource, view):
    argv = ('git', resource) if form == 'noun' else (f'git://{resource}',)
    _refused(*_json(*argv, '--view', view), view)


@pytest.mark.parametrize('view,flags', [('diff', ('--context', '1')), ('diff', ('--where', 'author=Ann')),
                                        ('blame', ('--detail', 'full')), ('blame', ('--limit', '1'))],
                         ids=lambda value: value if isinstance(value, str) else ' '.join(value))
def test_the_missing_file_is_named_before_a_control_the_view_does_not_read(proj, view, flags):
    """One error that says what to change: dropping the control would only reach the next refusal."""
    _refused(*_json('git', 'proj', '--view', view, *flags), view)


@pytest.mark.parametrize('view', NEEDS)
def test_the_python_api_refuses_them_too(proj, view):
    from reveal import query
    from reveal.adapters.git.adapter import GitAdapter
    for ask in (lambda: query('git', 'proj', view=view), lambda: query('git://proj', view=view),
                lambda: GitAdapter('proj', params={'view': view})):
        with pytest.raises(RequestValidationError, match=f'--view {view} needs {NEEDS[view]}:'):
            ask()


@pytest.mark.parametrize('resource,view,kind', [
    ('proj', 'history', 'git_ref'), ('proj@HEAD~1', 'history', 'git_ref'), ('proj', 'ownership', 'git_ownership'),
    ('proj/app.py', 'diff', 'git_file_diff'), ('proj/app.py@HEAD~1', 'blame', 'git_file_blame'),
    ('proj/pkg', 'diff', 'git_file_diff'),
])
def test_a_view_its_resource_has_still_answers(proj, resource, view, kind):
    run, doc = _json('git', resource, '--view', view)
    assert run.returncode == 0 and doc['type'] == kind, (run.stderr, doc['type'])
