"""Git command adoption must respect the repository namespace and existing view owners.

A git:// query string retires at the cut (the resource URI stays and takes flags): requests are spelled
``reveal git PATH --flags`` here, and the URI-query comparisons are checked until the cut (BACK-2938)."""
import json

import pytest

from conftest import _run_reveal_in, without_covered_notes, without_request_notes
from test_git_declared_api_back2616 import repo_path


def git(repo_path, path, *flags):
    """``reveal git PATH FLAGS --format json`` from the repository."""
    return _run_reveal_in(repo_path, 'git', str(path), *flags, '--format', 'json')


VIEW_IDENTITY = [
    ('', [], '', 'git_repository'),
    ('@HEAD~1', [], '', 'git_ref'),
    ('/code.py', [], '', 'git_file_structure'),
    ('/code.py@HEAD~1', ['--detail', 'raw'], '?detail=raw', 'git_file'),
    ('/code.py', ['--view', 'history'], '?view=history', 'git_file_history'),
    ('/code.py', ['--view', 'blame'], '?view=blame', 'git_file_blame'),
    ('/code.py', ['--view', 'diff'], '?view=diff', 'git_file_diff'),
    ('', ['--view', 'ownership'], '?view=ownership', 'git_ownership'),
    ('', ['--view', 'history', '--bucket', 'month'], '?view=history&bucket=month', 'git_timeline'),
]


@pytest.mark.parametrize('suffix,controls,query,kind', VIEW_IDENTITY)
def test_cli_answers_the_existing_view_identity(repo_path, suffix, controls, query, kind):
    cli = git(repo_path, str(repo_path) + suffix, *controls)
    assert cli.returncode == 0, cli.stderr
    answer = json.loads(cli.stdout)
    assert answer['type'] == kind and answer['meta']['errors'] == []
    assert not [w for w in answer['meta']['warnings'] if w.get('code') == 'retired_spelling']


@pytest.mark.parametrize('suffix,controls,query,kind', [
    pytest.param(*case, marks=pytest.mark.until_cut) if case[2] else case for case in VIEW_IDENTITY])
def test_cli_uri_share_existing_view_identity(repo_path, suffix, controls, query, kind):
    path = str(repo_path) + suffix
    cli = _run_reveal_in(repo_path, 'git', path, *controls, '--format', 'json')
    uri = _run_reveal_in(repo_path, 'git://' + path + query, '--format', 'json')
    assert cli.returncode == uri.returncode == 0, (cli.stderr, uri.stderr)
    a, b = without_covered_notes(json.loads(cli.stdout)), without_request_notes(json.loads(uri.stdout))  # BACK-2716
    assert a == b and a['type'] == kind
    assert a['meta']['errors'] == []


def test_historical_file_is_valid_after_worktree_deletion(repo_path):
    (repo_path / 'code.py').unlink()
    result = _run_reveal_in(repo_path, 'git', str(repo_path / 'code.py') + '@HEAD~1',
                            '--detail', 'raw', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert 'return 1' in json.loads(result.stdout)['content']


def test_ref_request_error_and_output_failure_are_distinct(repo_path):
    path = str(repo_path) + '@not-a-real-ref'
    result = _run_reveal_in(repo_path, 'git', path, '--format', 'json')
    assert result.returncode == 2
    answer = json.loads(result.stdout)
    assert answer['type'] == 'git_ref' and answer['meta']['errors'][0]['code'] == 'invalid_request'
    failed_output = _run_reveal_in(repo_path, 'git', path, '--format', 'json',
                                   '--output', f"json={repo_path / 'missing-dir' / 'answer.json'}")
    assert failed_output.returncode == 3
    assert json.loads(failed_output.stdout)['error'] == answer['error']


def commit_bytes(repo_path, content):
    import pygit2
    repo = pygit2.Repository(str(repo_path))
    (repo_path / 'code.py').write_bytes(content)
    repo.index.add('code.py')
    repo.index.write()
    sig = pygit2.Signature('Scott', 'scott@example.com', 1700000020, 0)
    repo.create_commit('HEAD', sig, sig, 'damaged source', repo.index.write_tree(), [repo.head.target])


def test_recovered_structure_is_incomplete_instead_of_clean(repo_path):
    commit_bytes(repo_path, b'def retained():\n    return 1\n\ndef broken(:\n')
    result = _run_reveal_in(repo_path, f'git://{repo_path}/code.py', '--format', 'json')
    assert result.returncode == 3
    data = json.loads(result.stdout)
    assert data['structure']['functions']
    assert any(w.get('code') == 'analysis_incomplete' for w in data['meta']['warnings'])


def test_replacement_decoding_keeps_text_but_discloses_required_loss(repo_path):
    commit_bytes(repo_path, b'def retained():\n    return 1\n# \xff\n')
    result = git(repo_path, repo_path / 'code.py', '--detail', 'raw')
    assert result.returncode == 3
    data = json.loads(result.stdout)
    assert 'def retained' in data['content']
    assert any(w.get('code') == 'analysis_incomplete' for w in data['meta']['warnings'])


def test_semantic_blame_uses_the_requested_revision_after_worktree_deletion(repo_path):
    (repo_path / 'code.py').unlink()
    result = git(repo_path, f'{repo_path / "code.py"}@HEAD~1', '--view', 'blame', '--element', 'answer')
    assert result.returncode == 0
    answer = json.loads(result.stdout)
    assert answer['element']['name'] == 'answer'
    assert not result.stderr


def test_element_history_cannot_count_parser_failure_as_absence(repo_path, monkeypatch):
    import reveal.registry
    class FailedAnalyzer:
        def __init__(self, *args, **kwargs):
            pass
        def get_structure(self):
            raise ValueError('semantic source could not be analyzed')
    monkeypatch.setattr(reveal.registry, 'get_analyzer', lambda *a, **kw: FailedAnalyzer)
    result = git(repo_path, repo_path / 'code.py', '--view', 'history', '--element', 'answer')
    assert result.returncode == 3
    assert 'semantic source could not be analyzed' in json.loads(result.stdout)['error']


def test_proven_absent_blame_element_is_a_request_error(repo_path):
    result = git(repo_path, repo_path / 'code.py', '--view', 'blame', '--element', 'absent')
    assert result.returncode == 2
    assert 'Element not found' in json.loads(result.stdout)['error']


@pytest.mark.parametrize('view', ['diff', 'blame', 'ownership'])
def test_named_tree_path_missing_at_ref_is_usage(repo_path, view):
    result = git(repo_path, repo_path / 'absent.py', '--view', view)
    assert result.returncode == 2
    assert json.loads(result.stdout)['meta']['errors'][0]['code'] == 'invalid_request'


def test_content_search_decode_loss_keeps_known_matches_and_is_incomplete(repo_path):
    commit_bytes(repo_path, b'def answer():\n    return 2\n# \xff\n')
    result = git(repo_path, repo_path / 'code.py', '--view', 'history', '--where', 'content~=return')
    assert result.returncode == 3
    data = json.loads(result.stdout)
    assert data['commits']
    assert any(w.get('code') == 'analysis_incomplete' for w in data['meta']['warnings'])

    followup = git(repo_path, repo_path, '--view', 'history', '--limit', '1')
    assert followup.returncode == 0, followup.stdout
    assert not any(w.get('code') == 'analysis_incomplete' for w in json.loads(followup.stdout)['meta']['warnings'])


@pytest.mark.parametrize('kind', ['branch', 'tag'])
def test_unreadable_enumerated_ref_does_not_look_like_a_complete_list(repo_path, monkeypatch, kind):
    import pygit2
    from reveal.adapters.git import refs
    if kind == 'tag':
        repo = pygit2.Repository(str(repo_path))
        repo.create_reference('refs/tags/release', repo.head.target)
    monkeypatch.setattr(refs, '_get_' + kind + '_info', lambda *args: None)
    result = _run_reveal_in(repo_path, f'git://{repo_path}', '--format', 'json')
    assert result.returncode == 3
    answer = json.loads(result.stdout)
    assert answer['head']
    proof = answer['meta']['ref_sources']['branches' if kind == 'branch' else 'tags']
    assert proof['failed'] == 1 and proof['candidates'] == proof['analyzed'] + proof['failed']



def test_native_ref_read_failure_is_analysis_instead_of_invalid_name(repo_path, monkeypatch):
    import pygit2
    from reveal.adapters.git.adapter import GitAdapter
    real = pygit2.Repository(str(repo_path))
    class BrokenRepo:
        def revparse_single(self, ref):
            raise pygit2.GitError('required object read failed')
        def __getattr__(self, name):
            return getattr(real, name)
    monkeypatch.setattr(GitAdapter, '_open_repository', lambda self: BrokenRepo())
    result = _run_reveal_in(repo_path, f'git://{repo_path}@HEAD~1', '--format', 'json')
    assert result.returncode == 3
    assert json.loads(result.stdout)['meta']['errors'][0]['code'] != 'invalid_request'


@pytest.mark.parametrize('flags', [['--view', 'history', '--bucket', 'month', '--scan-limit', '1'],
                                   ['--view', 'ownership', '--scan-limit', '1']], ids=' '.join)
def test_input_window_cut_is_incomplete_but_a_list_page_is_complete(repo_path, flags):
    limited = git(repo_path, repo_path, *flags)
    assert limited.returncode == 3
    assert any(w.get('code') == 'analysis_incomplete' for w in json.loads(limited.stdout)['meta']['warnings'])
    page = git(repo_path, repo_path, '--view', 'history', '--limit', '1')
    assert page.returncode == 0 and len(json.loads(page.stdout)['history']) == 1


def test_content_match_keeps_literal_operator_semantics(repo_path):
    from reveal.api import query
    result = query('git', str(repo_path / 'code.py'), view='history', where=['content~=['])
    assert result['commits'] == []


@pytest.mark.parametrize('kind,field', [('history', 'history'), ('ownership', 'authors')])
def test_postprocessing_cannot_erase_required_observations(repo_path, monkeypatch, kind, field):
    from reveal.adapters.git.adapter import GitAdapter
    def erase(self, result, args):
        result.pop(field)
        return result
    monkeypatch.setattr(GitAdapter, 'post_process', erase, raising=False)
    result = git(repo_path, repo_path, '--view', kind)
    assert result.returncode == 3
    assert any(e['code'] == 'invalid_adapter_answer' for e in json.loads(result.stdout)['meta']['errors'])


def test_recovered_source_failure_survives_projection(repo_path):
    commit_bytes(repo_path, b'def retained():\n    return 1\n\ndef broken(:\n')
    result = _run_reveal_in(repo_path, f'git://{repo_path}/code.py', '--fields', 'type', '--format', 'json')
    assert result.returncode == 3


def test_measured_empty_structure_and_unsupported_analyzer_stay_distinct(repo_path):
    import pygit2
    commit_bytes(repo_path, b'')
    empty = _run_reveal_in(repo_path, f'git://{repo_path}/code.py', '--format', 'json')
    assert empty.returncode == 0 and json.loads(empty.stdout)['meta']['blob_analysis']['available'] is True
    repo = pygit2.Repository(str(repo_path))
    (repo_path / 'plain.unknown_reveal_kind').write_text('some text\n', encoding='utf-8')
    repo.index.add('plain.unknown_reveal_kind')
    repo.index.write()
    sig = pygit2.Signature('Scott', 'scott@example.com', 1700000030, 0)
    repo.create_commit('HEAD', sig, sig, 'unsupported file', repo.index.write_tree(), [repo.head.target])
    unsupported = _run_reveal_in(repo_path, f'git://{repo_path}/plain.unknown_reveal_kind', '--format', 'json')
    assert unsupported.returncode == 0
    data = json.loads(unsupported.stdout)
    assert data['structure'] == {} and data['meta']['blob_analysis']['available'] is False
    assert any(w['code'] == 'not_applicable' for w in data['meta']['warnings'])


@pytest.mark.parametrize('view,field,extra', [('ownership', 'authors', []),
                                              ('history', 'buckets', ['--bucket', 'month'])])
def test_canonical_aggregate_limit_is_a_display_cap_with_full_counts(repo_path, view, field, extra):
    result = git(repo_path, repo_path, '--view', view, *extra, '--limit', '0')
    uncapped = git(repo_path, repo_path, '--view', view, *extra)
    assert result.returncode == uncapped.returncode == 0
    data = json.loads(result.stdout)
    # Caps row (BACK-2654): limit=0 is every row, as when omitted; it used to be an empty page
    assert data[field] and data[field] == json.loads(uncapped.stdout)[field]
    assert data['total_commits' if view == 'ownership' else 'commit_count'] == 3


def test_scan_limit_is_distinct_from_rows(repo_path):
    limited = git(repo_path, repo_path, '--view', 'ownership', '--scan-limit', '1', '--limit', '0')
    assert limited.returncode == 3
    data = json.loads(limited.stdout)
    assert len(data['authors']) == 1 and data['total_commits'] == 1  # limit=0: every author row (Caps row, BACK-2654)
    assert data['scope']['history_window']['complete'] is False


@pytest.mark.until_cut
def test_scan_limit_keeps_legacy_window(repo_path):
    from reveal.api import query
    legacy = query(f'git://{repo_path}?type=ownership&limit=1')
    assert legacy['total_commits'] == 1 and len(legacy['authors']) == 1
    modern = query(f'git://{repo_path}?type=ownership&limit=1', limit=0)
    assert modern['total_commits'] == 3 and len(modern['authors']) == 1


def test_scan_limit_rejects_a_view_without_an_input_budget(repo_path):
    result = git(repo_path, repo_path, '--view', 'history', '--scan-limit', '1')
    assert result.returncode == 2


@pytest.mark.parametrize('mark', ['?', '@'])
def test_typed_resource_keeps_literal_namespace_punctuation(repo_path, mark):
    import os
    import pygit2
    if mark == '?' and os.name == 'nt':
        pytest.skip('Windows filenames cannot contain a question mark')
    path = repo_path / ('literal' + mark + 'repo')
    repo = pygit2.init_repository(str(path))
    (path / 'value.py').write_text('value = 42\n', encoding='utf-8')
    repo.index.add('value.py')
    repo.index.write()
    sig = pygit2.Signature('Scott', 'scott@example.com', 1700000040, 0)
    repo.create_commit('HEAD', sig, sig, 'literal source', repo.index.write_tree(), [])
    result = _run_reveal_in(repo_path, 'git', path.name, '--view', 'history', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['history'][0]['message'] == 'literal source'


@pytest.mark.parametrize('suffix,flags', [('', []), ('/code.py', ['--view', 'blame'])])
def test_raw_detail_rejects_views_without_raw_content(repo_path, suffix, flags):
    result = git(repo_path, str(repo_path) + suffix, *flags, '--detail', 'raw')
    assert result.returncode == 2


@pytest.mark.until_cut
def test_original_resource_control_scope_is_validated_before_overrides(repo_path):
    from reveal.api import query
    with pytest.raises(ValueError, match='raw'):
        query(f'git://{repo_path}?detail=raw', detail=None)


@pytest.mark.parametrize('view,extra', [('ownership', []), ('history', ['--bucket', 'month']), ('blame', [])])
def test_content_predicate_rejects_views_without_that_analysis(repo_path, view, extra):
    result = git(repo_path, repo_path / 'code.py', '--view', view, *extra, '--where', 'content~=return')
    assert result.returncode == 2


def test_row_sort_and_offset_apply_after_aggregation(repo_path):
    import pygit2
    repo = pygit2.Repository(str(repo_path))
    for name, timestamp, value in [('Amy', 1702680000, 3), ('Zed', 1705358400, 4)]:
        (repo_path / 'code.py').write_text(f'def answer():\n    return {value}\n', encoding='utf-8')
        repo.index.add('code.py')
        repo.index.write()
        sig = pygit2.Signature(name, name.lower() + '@example.com', timestamp, 0)
        repo.create_commit('HEAD', sig, sig, name, repo.index.write_tree(), [repo.head.target])
    result = _run_reveal_in(repo_path, 'git', str(repo_path), '--view', 'ownership', '--sort', 'name',
                            '--offset', '1', '--limit', '1', '--format', 'json')
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data['total_commits'] == 5 and data['contributor_count'] == 3
    assert [a['name'] for a in data['authors']] == ['Scott']
    timeline = _run_reveal_in(repo_path, 'git', str(repo_path), '--view', 'history', '--bucket', 'month',
                              '--sort=-period', '--offset', '1', '--limit', '1', '--format', 'json')
    assert timeline.returncode == 0, timeline.stderr
    data = json.loads(timeline.stdout)
    assert data['commit_count'] == 5 and data['distinct_author_count'] == 3
    assert [b['period'] for b in data['buckets']] == ['2023-12']
    from reveal.api import query
    overlay = query('git', str(repo_path), view='ownership', limit=1, sort='name', offset=1)
    assert overlay['total_commits'] == 5 and [a['name'] for a in overlay['authors']] == ['Scott']


@pytest.mark.until_cut
def test_legacy_type_limit_stays_its_scan_limit_under_overrides(repo_path):
    import pygit2
    repo = pygit2.Repository(str(repo_path))
    for name, timestamp, value in [('Amy', 1702680000, 3), ('Zed', 1705358400, 4)]:
        (repo_path / 'code.py').write_text(f'def answer():\n    return {value}\n', encoding='utf-8')
        repo.index.add('code.py')
        repo.index.write()
        sig = pygit2.Signature(name, name.lower() + '@example.com', timestamp, 0)
        repo.create_commit('HEAD', sig, sig, name, repo.index.write_tree(), [repo.head.target])
    from reveal.api import query
    overlay = query(f'git://{repo_path}?view=ownership&limit=1', sort='name', offset=1)
    assert overlay['total_commits'] == 5 and [a['name'] for a in overlay['authors']] == ['Scott']
    # A legacy type= request's limit is its scan-limit whatever else is typed (ruling Q1 A; it flipped to a row cap
    # when any override was given).
    legacy = query(f'git://{repo_path}?type=ownership&limit=1', sort='name', offset=1)
    assert legacy['total_commits'] == 1 and legacy['scope']['history_window']['limit'] == 1


@pytest.mark.parametrize('expression', ['limit=0', 'type=history', 'ref=HEAD~1'])
def test_where_cannot_change_controls_instead_of_filtering_data(repo_path, expression):
    result = git(repo_path, repo_path, '--where', expression)
    assert result.returncode == 2 and 'where cannot set query controls' in result.stderr


@pytest.mark.parametrize('expression', ['content', 'content~', 'content~='])
def test_changed_content_predicate_requires_literal_text(repo_path, expression):
    result = git(repo_path, repo_path, '--where', expression)
    assert result.returncode == 2 and 'content predicate requires nonempty literal text' in result.stderr


def test_missing_object_behind_a_known_ref_is_required_source_loss(repo_path, monkeypatch):
    import pygit2
    from reveal.adapters.git.adapter import GitAdapter
    real = pygit2.Repository(str(repo_path))
    class MissingObjectRepo:
        def revparse_single(self, ref):
            raise KeyError(ref)
        def __getattr__(self, name):
            return getattr(real, name)
    monkeypatch.setattr(GitAdapter, '_open_repository', lambda self: MissingObjectRepo())
    result = git(repo_path, repo_path, '--view', 'history')
    assert result.returncode == 3


@pytest.mark.parametrize('view', ['ownership', 'timeline', 'repository'])
def test_removed_rows_need_a_matching_truncation_receipt(repo_path, monkeypatch, view):
    from reveal.adapters.git.adapter import GitAdapter
    def erase_rows(self, result, args):
        if view == 'ownership':
            result['authors'] = []
        elif view == 'timeline':
            result['buckets'] = []
        else:
            result['branches']['recent'] = []
        return result
    monkeypatch.setattr(GitAdapter, 'post_process', erase_rows, raising=False)
    flags = {'ownership': ['--view', 'ownership'], 'timeline': ['--view', 'history', '--bucket', 'month'],
             'repository': []}[view]
    result = git(repo_path, repo_path, *flags)
    assert result.returncode == 3
    assert any(e['code'] == 'invalid_adapter_answer' for e in json.loads(result.stdout)['meta']['errors'])


def test_declared_presentation_cut_keeps_source_counts(repo_path, monkeypatch):
    from reveal.adapters.git.adapter import GitAdapter
    from reveal.utils.results import note_truncation
    def cut(self, result, args):
        total = len(result['authors'])
        result['authors'] = []
        note_truncation(result, 'authors', 0, total, 'presentation')
        return result
    monkeypatch.setattr(GitAdapter, 'post_process', cut, raising=False)
    result = git(repo_path, repo_path, '--view', 'ownership')
    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload['authors'] == []
    assert payload['contributor_count'] > 0


def _more_commits(repo_path):
    import pygit2
    repo = pygit2.Repository(str(repo_path))
    tree = repo.index.write_tree()
    for i in range(25):
        sig = pygit2.Signature('Scott', 'scott@example.com', 1700000100 + i, 0)
        repo.create_commit('HEAD', sig, sig, f'more {i}', tree, [repo.head.target])


def test_global_all_lifts_the_declared_limit(repo_path):
    _more_commits(repo_path)
    capped = git(repo_path, repo_path, '--view', 'history')
    every = git(repo_path, repo_path, '--view', 'history', '--all')
    assert capped.returncode == every.returncode == 0
    assert len(json.loads(every.stdout)['history']) == 28 > len(json.loads(capped.stdout)['history'])


@pytest.mark.until_cut
def test_global_all_reaches_the_same_declared_limit_as_the_uri(repo_path):
    _more_commits(repo_path)
    cli = _run_reveal_in(repo_path, 'git', str(repo_path), '--view', 'history', '--all', '--format', 'json')
    uri = _run_reveal_in(repo_path, f'git://{repo_path}?view=history', '--all', '--format', 'json')
    assert cli.returncode == uri.returncode == 0
    a, b = without_covered_notes(json.loads(cli.stdout)), without_request_notes(json.loads(uri.stdout))  # BACK-2716
    assert len(a['history']) == len(b['history']) == 28
    assert a == b


@pytest.mark.parametrize('name,value', [('since', '2100-01-01'), ('until', '1900-01-01')])
def test_date_flags_reach_the_history_owner(repo_path, name, value):
    from reveal.api import query
    assert len(query('git', str(repo_path), view='history')['history']) == 3
    cli = git(repo_path, repo_path, '--view', 'history', '--' + name, value)
    assert cli.returncode == 0, cli.stderr
    assert json.loads(cli.stdout)['history'] == []
    assert query('git', str(repo_path), view='history', **{name: value})['history'] == []


@pytest.mark.until_cut
@pytest.mark.parametrize('name,value', [('since', '2100-01-01'), ('until', '1900-01-01')])
def test_declared_date_flags_reach_the_existing_history_owner(repo_path, name, value):
    from reveal.api import query
    resource = f'git://{repo_path}?view=history'
    assert len(query(resource)['history']) == 3
    cli = _run_reveal_in(repo_path, 'git', str(repo_path), '--view', 'history', '--' + name, value, '--format', 'json')
    uri = _run_reveal_in(repo_path, resource + '&' + name + '=' + value, '--format', 'json')
    assert cli.returncode == uri.returncode == 0
    a, b = without_covered_notes(json.loads(cli.stdout)), without_request_notes(json.loads(uri.stdout))  # BACK-2716
    assert a == b and a['history'] == []
    assert query(resource, **{name: value})['history'] == []


def test_full_detail_reaches_full_blame(repo_path):
    target = repo_path / 'code.py'
    cli = git(repo_path, target, '--view', 'blame', '--detail', 'full')
    assert cli.returncode == 0, cli.stderr
    full, normal = json.loads(cli.stdout), json.loads(git(repo_path, target, '--view', 'blame').stdout)
    assert full['detail'] is True and normal['detail'] is not True


@pytest.mark.until_cut
def test_declared_verbose_reaches_full_blame(repo_path):
    target = str(repo_path / 'code.py')
    cli = _run_reveal_in(repo_path, 'git', target, '--view', 'blame', '--verbose', '--format', 'json')
    uri = _run_reveal_in(repo_path, f'git://{target}?view=blame', '--verbose', '--format', 'json')
    assert cli.returncode == uri.returncode == 0
    a, b = json.loads(cli.stdout), without_request_notes(json.loads(uri.stdout))  # the flag keeps its own note beside the request note (BACK-2716)
    assert a == b and a['detail'] is True
