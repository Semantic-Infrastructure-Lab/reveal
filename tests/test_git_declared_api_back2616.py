"""Git declaration foundation: API controls must reach the existing query owners."""
import pytest

from conftest import without_request_notes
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


@pytest.mark.until_cut  # a git:// query string retires
def test_typed_view_and_zero_limit_override_uri(repo_path):
    uri = f'git://{repo_path}?type=history&limit=1'
    assert len(query(uri)['history']) == 1
    result = query(uri, view='history', limit=0)
    assert len(result['history']) == 3  # limit=0 is every row (Caps row, BACK-2654); it was an empty page
    assert len(query(uri)['history']) == 1


def test_typed_repeated_where_uses_existing_commit_predicates(repo_path):
    result = query(f'git://{repo_path}', view='history',
                   where=['message~=change', 'timestamp>1700000000', 'timestamp<1700000002'])
    assert [c['message'] for c in result['history']] == ['change 1']


def test_uri_and_noun_forms_with_typed_controls_match(repo_path):
    a = query(f'git://{repo_path}', view='history', where=['message=change 2'])
    b = query('git', str(repo_path), view='history', where=['message=change 2'])
    assert a == b and len(a['history']) == 1


@pytest.mark.until_cut  # a git:// query string retires
def test_canonical_uri_and_typed_controls_match(repo_path):
    a = query(f'git://{repo_path}?view=history&where=message%3Dchange%202')
    b = query(f'git://{repo_path}', view='history', where=['message=change 2'])
    a, b = without_request_notes(a), without_request_notes(b)  # each request's own note (BACK-2716)
    assert a == b and len(a['history']) == 1


def test_typed_raw_detail_reaches_historical_file_owner(repo_path):
    result = query(f'git://{repo_path}/code.py@HEAD~1', detail='raw')
    assert result['type'] == 'git_file' and 'return 1' in result['content']


def test_typed_validation(repo_path):
    with pytest.raises(ValueError, match='limit must be a whole number'):
        query(f'git://{repo_path}', view='history', limit=-1)
    with pytest.raises(TypeError, match="unsupported control 'misspelled_control'"):
        query(f'git://{repo_path}', misspelled_control=True)


@pytest.mark.until_cut  # a git:// query string retires
def test_typed_false_and_original_uri_validation(repo_path):
    with pytest.raises(ValueError, match='limit must be a whole number'):
        query(f'git://{repo_path}?limit=-1', limit=1)
    with pytest.raises(ValueError, match='view'):
        query(f'git://{repo_path}?view=history&type=blame')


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


@pytest.mark.until_cut  # a git:// query string retires
def test_positive_merge_policy_and_legacy_ownership_scope(repo_path):
    _merged(repo_path)
    uri = f'git://{repo_path}?view=history'
    whole = without_request_notes(query(uri))  # the request's own note names its own controls (BACK-2716)
    without = without_request_notes(query(uri, merges=False))
    assert len(without['history']) == len(whole['history']) - 1
    assert without_request_notes(query(uri + '&merges=off')) == without
    assert without_request_notes(query(uri, merges=True)) == whole
    assert without_request_notes(query(uri + '&merges=1')) == whole  # existing ownership-only legacy spelling


def test_time_setting_and_regex_validation(repo_path):
    uri = f'git://{repo_path}'
    assert query(uri, view='history', since='2023-11-15')['history'] == []
    assert len(query(uri, view='history', since='2023-11-13')['history']) == 3
    with pytest.raises(ValueError, match='regular expression'):
        query(uri, view='history', where=['message~=[', 'message=change 1'])


@pytest.mark.until_cut  # a git:// query string retires; only it can repeat a setting
def test_repeated_time_aliases_and_original_regex_validation(repo_path):
    uri = f'git://{repo_path}?view=history'
    # BACK-2654 rule 12: since is a setting; two bounds are an invalid request (they used to AND).
    with pytest.raises(ValueError, match='since is given twice with different values'):
        query(uri + '&since=2023&since=2023-11-15')
    assert query(uri + '&since=2023-11-15&since=2023-11-15')['history'] == []
    with pytest.raises(ValueError, match='regular expression'):
        query(uri + '&message~=[', where=['message=change 1'])


def test_diff_content_predicate_stays_on_existing_pickaxe_owner(repo_path):
    canonical = query(f'git://{repo_path}/code.py', view='history', where=['content~=return 1'])
    assert [c['message'] for c in canonical['commits']] == ['change 2', 'change 1']


@pytest.mark.until_cut  # a git:// query string retires
def test_diff_content_legacy_predicate_matches_the_where_term(repo_path):
    uri = f'git://{repo_path}/code.py?type=history'
    legacy = query(uri + '&content~=return 1')
    canonical = query(uri, where=['content~=return 1'])
    assert canonical == legacy
    assert [c['message'] for c in canonical['commits']] == ['change 2', 'change 1']


def test_none_overrides_are_omitted_controls(repo_path):
    uri = f'git://{repo_path}'
    assert query(uri, view='history', limit=None, since=None) == query(uri, view='history')
    assert len(query(uri, view='history', limit=None, since=None)['history']) == 3
    assert query(uri, view=None)['type'] == 'git_repository'


@pytest.mark.until_cut  # a git:// query string retires
def test_none_overrides_restore_omitted_defaults(repo_path):
    uri = f'git://{repo_path}?view=history&limit=1&since=2024'
    result = query(uri, limit=None, since=None)
    assert len(result['history']) == 3
    assert query(f'git://{repo_path}?view=history', view=None)['type'] == 'git_repository'
