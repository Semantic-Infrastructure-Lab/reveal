"""A git history lists its rows under ``commits``, whatever it is the history of (BACK-3500).

A file's and a directory's history had ``commits`` and a repository's, or a ref's, ``history``: one view, two row keys.
"""
import json

import pytest

from conftest import _run_reveal_direct

pygit2 = pytest.importorskip('pygit2')

HISTORIES = [('proj', 'git_ref'), ('proj@HEAD~1', 'git_ref'), ('proj/app.py', 'git_file_history'),
             ('proj/pkg', 'git_directory_history')]


@pytest.fixture
def proj(tmp_path, monkeypatch):
    root = tmp_path / 'proj'
    (root / 'pkg').mkdir(parents=True)
    repo = pygit2.init_repository(str(root))
    parents = []
    for index in range(4):
        for name in ('app.py', 'pkg/mod.py'):
            (root / name).write_text(f'X = {index}\n', encoding='utf-8')
            repo.index.add(name)
        repo.index.write()
        signature = pygit2.Signature('Ann', 'ann@example.com', 1700000000 + index * 86400, 0)
        parents = [repo.create_commit('HEAD', signature, signature, f'commit {index}', repo.index.write_tree(),
                                      parents)]
    monkeypatch.chdir(tmp_path)
    return root


def _run(*argv):
    run = _run_reveal_direct(*argv)
    assert run.returncode == 0, run.stderr
    return run.stdout


@pytest.mark.parametrize('resource,kind', HISTORIES)
def test_every_history_lists_commits(proj, resource, kind):
    doc = json.loads(_run('git', resource, '--view', 'history', '--limit', '2', '--format', 'json'))
    assert doc['type'] == kind and 'history' not in doc, sorted(doc)
    newest = 2 if '~1' in resource else 3
    assert [row['message'] for row in doc['commits']] == [f'commit {newest}', f'commit {newest - 1}']
    cuts = [w for w in doc['meta']['warnings'] if w.get('type') == 'truncated']
    assert [(cut['field'], cut['shown']) for cut in cuts] == [('commits', 2)]  # the cut names the rows it cut


@pytest.mark.parametrize('resource,kind', HISTORIES)
def test_one_field_selection_and_one_item_cap_fit_every_history(proj, resource, kind):
    picked = json.loads(_run('git', resource, '--view', 'history', '--fields', 'commits.message', '--format', 'json'))
    assert picked['commits'] and all(set(row) == {'message'} for row in picked['commits']), picked
    capped = json.loads(_run('git', resource, '--view', 'history', '--max-items', '1', '--format', 'json'))
    assert len(capped['commits']) == 1


def test_the_schema_declares_the_rows_every_history_has():
    from reveal.adapters.git.adapter import GitAdapter
    declared = {entry['type']: entry['schema']['properties'] for entry in GitAdapter.get_schema()['output_types']}
    for kind in {kind for _, kind in HISTORIES}:
        assert declared[kind].get('commits') == {'type': 'array'} and 'history' not in declared[kind], kind


def test_the_overview_keeps_its_commits_block(proj):
    """Unchanged: the repository overview's ``commits`` is a block beside ``branches`` and ``tags``."""
    doc = json.loads(_run('git', 'proj', '--format', 'json'))
    assert [row['message'] for row in doc['commits']['recent']][:1] == ['commit 3']


def test_the_text_of_a_repository_history_keeps_its_heading(proj):
    text = _run('git', 'proj', '--view', 'history')
    assert 'History:\n' in text and text.count('commit ') >= 4
