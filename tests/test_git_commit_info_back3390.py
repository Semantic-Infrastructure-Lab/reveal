"""``commit`` is a commit's id in every git answer, and what else is known of the commit is ``commit_info`` (BACK-3390, L14).

A file at a ref and a diff had both keys; a ref's history and a blame hunk held the whole record under ``commit``.
"""
import json

import pytest

from conftest import _run_reveal_direct

pygit2 = pytest.importorskip('pygit2')

FILE = 'proj/app.py'
VIEWS = {
    'overview': (['proj'], 'git_repository', []),
    'ref': (['proj@HEAD~1'], 'git_ref', ['.commit_info']),
    'repository history': (['proj', '--view', 'history'], 'git_ref', ['.commit_info']),
    'timeline': (['proj', '--view', 'history', '--bucket', 'month'], 'git_timeline', []),
    'ownership': (['proj', '--view', 'ownership'], 'git_ownership', []),
    'directory history': (['proj/pkg', '--view', 'history'], 'git_directory_history', []),
    'file history': ([FILE, '--view', 'history'], 'git_file_history', []),
    'file': ([f'{FILE}@HEAD~1'], 'git_file_structure', ['.commit_info']),
    'file text': ([f'{FILE}@HEAD~1', '--detail', 'raw'], 'git_file', ['.commit_info']),
    'diff': ([FILE, '--view', 'diff'], 'git_file_diff', ['.commit_info']),
    'blame': ([FILE, '--view', 'blame'], 'git_file_blame', ['.hunks[].commit_info']),
}
# The hunks are built in git/files.py, outside this step; the change that clears this mark is with the task (BACK-3390).
WAITING = {'blame': pytest.mark.xfail(strict=True, reason='a blame hunk still holds its record under commit (BACK-3390, L14)')}


@pytest.fixture
def proj(tmp_path, monkeypatch):
    root = tmp_path / 'proj'
    (root / 'pkg').mkdir(parents=True)
    repo = pygit2.init_repository(str(root))
    parents = []
    for index in range(3):
        for name in ('app.py', 'pkg/mod.py'):
            (root / name).write_text(f'X = {index}\n', encoding='utf-8')
            repo.index.add(name)
        repo.index.write()
        signature = pygit2.Signature('Ann', 'ann@example.com', 1700000000 + index * 86400, 0)
        parents = [repo.create_commit('HEAD', signature, signature, f'commit {index}', repo.index.write_tree(), parents)]
    monkeypatch.chdir(tmp_path)
    return root


def _answer(*argv):
    run = _run_reveal_direct('git', *argv, '--format', 'json')
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def _values(value, key, path=''):
    """(path, value) of every *key* at any depth."""
    if isinstance(value, dict):
        for name, item in value.items():
            if name == key:
                yield f'{path}.{name}', item
            yield from _values(item, key, f'{path}.{name}')
    elif isinstance(value, list):
        for item in value:
            yield from _values(item, key, path + '[]')


@pytest.mark.parametrize('view', [pytest.param(view, marks=WAITING.get(view, ())) for view in VIEWS])
def test_commit_is_an_id_and_commit_info_the_record(proj, view):
    argv, kind, records = VIEWS[view]
    doc = _answer(*argv)
    assert doc['type'] == kind
    assert [(path, value) for path, value in _values(doc, 'commit') if not isinstance(value, str)] == []
    found = dict(_values(doc, 'commit_info'))
    assert sorted(found) == records
    assert all({'hash', 'author', 'date', 'message'} <= set(record) for record in found.values())


def test_a_ref_keeps_every_fact_of_its_commit(proj):
    record = _answer('proj@HEAD~1')['commit_info']
    assert set(record) == {'hash', 'author', 'email', 'date', 'timestamp', 'message', 'full_hash', 'full_message', 'parents',
                           'committer', 'committer_email'}
    assert record['message'] == 'commit 1' and record['full_hash'].startswith(record['hash'])


def test_the_schema_declares_the_record_where_a_ref_has_it():
    from reveal.adapters.git.adapter import GitAdapter
    declared = {entry['type']: entry['schema']['properties'] for entry in GitAdapter.get_schema()['output_types']}
    assert declared['git_ref'].get('commit_info') == {'type': 'object'}
    assert {kind for kind, keys in declared.items() if keys.get('commit', {'type': 'string'}) != {'type': 'string'}} == set()


def test_the_text_of_a_ref_still_prints_its_commit(proj):
    """Control: the heading of a ref's history."""
    run = _run_reveal_direct('git', 'proj@HEAD~1')
    assert run.returncode == 0 and 'Author: Ann <ann@example.com>\n' in run.stdout and '\ncommit 1\n' in run.stdout
