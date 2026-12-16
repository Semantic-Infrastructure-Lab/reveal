"""Git declaration foundation: API controls must reach the existing query owners."""
import pytest

from reveal.api import query

pygit2 = pytest.importorskip('pygit2')


@pytest.fixture
def repo_path(tmp_path):
    repo = pygit2.init_repository(str(tmp_path))
    parent = []
    for i in range(3):
        (tmp_path / 'code.py').write_text(f'def answer():\n    return {i}\n', encoding='utf-8')
        repo.index.add('code.py')
        repo.index.write()
        sig = pygit2.Signature('Scott', 'scott@example.com', 1700000000 + i, 0)
        parent = [repo.create_commit('HEAD', sig, sig, f'change {i}', repo.index.write_tree(), parent)]
    return tmp_path


def test_typed_view_and_zero_limit_reach_the_owner(repo_path):
    uri = f'git://{repo_path}'
    assert len(query(uri, view='history', limit=1)['history']) == 1
    result = query(uri, view='history', limit=0)
    assert len(result['history']) == 3  # limit=0 is every row (Caps row, BACK-2654); it was an empty page
    assert query('git', str(repo_path), view='history', limit=0) == result
    assert len(query(uri, view='history', limit=1)['history']) == 1  # nothing carried over from the uncapped request


def test_typed_repeated_where_uses_existing_commit_predicates(repo_path):
    result = query(f'git://{repo_path}', view='history',
                   where=['message~=change', 'timestamp>1700000000', 'timestamp<1700000002'])
    assert [c['message'] for c in result['history']] == ['change 1']


def test_uri_and_noun_forms_with_typed_controls_match(repo_path):
    a = query(f'git://{repo_path}', view='history', where=['message=change 2'])
    b = query('git', str(repo_path), view='history', where=['message=change 2'])
    assert a == b and len(a['history']) == 1


def test_typed_raw_detail_reaches_historical_file_owner(repo_path):
    result = query(f'git://{repo_path}/code.py@HEAD~1', detail='raw')
    assert result['type'] == 'git_file' and 'return 1' in result['content']


def test_typed_validation(repo_path):
    with pytest.raises(ValueError, match='limit must be a whole number'):
        query(f'git://{repo_path}', view='history', limit=-1)
    with pytest.raises(TypeError, match="unsupported control 'misspelled_control'"):
        query(f'git://{repo_path}', misspelled_control=True)


def _merged(repo_path):
    repo = pygit2.Repository(str(repo_path))
    head = repo.head.target
    sig = pygit2.Signature('Scott', 'scott@example.com', 1700000010, 0)
    side = repo.create_commit(None, sig, sig, 'side', repo.head.peel().tree.id, [head])
    repo.create_commit('HEAD', sig, sig, 'merge', repo.head.peel().tree.id, [head, side])


def test_positive_merge_policy(repo_path):
    _merged(repo_path)
    uri = f'git://{repo_path}'
    whole = query(uri, view='history')
    without = query(uri, view='history', merges=False)
    assert len(without['history']) == len(whole['history']) - 1
    assert query(uri, view='history', merges='off') == without
    assert query(uri, view='history', merges=True) == whole


def test_time_setting_and_regex_validation(repo_path):
    uri = f'git://{repo_path}'
    assert query(uri, view='history', since='2023-11-15')['history'] == []
    assert len(query(uri, view='history', since='2023-11-13')['history']) == 3
    with pytest.raises(ValueError, match='regular expression'):
        query(uri, view='history', where=['message~=[', 'message=change 1'])


def test_diff_content_predicate_stays_on_existing_pickaxe_owner(repo_path):
    canonical = query(f'git://{repo_path}/code.py', view='history', where=['content~=return 1'])
    assert [c['message'] for c in canonical['commits']] == ['change 2', 'change 1']


def test_none_overrides_are_omitted_controls(repo_path):
    uri = f'git://{repo_path}'
    assert query(uri, view='history', limit=None, since=None) == query(uri, view='history')
    assert len(query(uri, view='history', limit=None, since=None)['history']) == 3
    assert query(uri, view=None)['type'] == 'git_repository'
