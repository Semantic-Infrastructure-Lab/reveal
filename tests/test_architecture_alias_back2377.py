"""The retired architecture spelling shares Overview binding, proof and presentation.

The alias is refused now; every answer check runs on ``overview`` (``--top`` is ``--limit``, where 0 is no cap;
``no_imports`` is ``imports='off'``).
"""
from copy import deepcopy
import json
from urllib.parse import quote

import pytest

from conftest import _run_reveal_direct as run
from reveal import api
from reveal.adapters.architecture import ArchitectureAdapter
from reveal.adapters.overview import OverviewAdapter


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = tmp_path / 'project & percent%'
    for number in range(7):
        folder = root / f'pkg{number}'
        folder.mkdir(parents=True)
        (folder / 'module.py').write_text('VALUE = 1\n', encoding='utf-8')
    return root


ADAPTERS = {'overview': OverviewAdapter, 'architecture': ArchitectureAdapter}


def uri(project, query=''):
    return f'architecture://{quote(project.as_posix(), safe="/:")}' + ('?' + query if query else '')


@pytest.mark.parametrize('limit,returned', [(0, 7), (1, 1), (2, 2), (5, 5)])
def test_overview_map_is_bounded_by_limit_with_no_note(project, limit, returned):
    response = run('overview', str(project), '--limit', str(limit), '--format', 'json')
    assert response.returncode == 0, response.stderr
    result = json.loads(response.stdout)
    assert result['type'] == 'overview' and result['map_status'] == 'complete'
    assert result['map']['components']['total'] == 7
    assert result['map']['components']['returned'] == returned  # top=0 showed none; --limit 0 is no cap
    assert [w for w in result['meta']['warnings'] if w.get('code') == 'retired_spelling'] == []
    assert 'facts' not in result and 'risks' not in result


def test_api_noun_keywords_none_reset_and_expansion(project):
    def returned(**kwargs):
        return api.query('overview', str(project), **kwargs)['map']['components']['returned']
    assert (returned(limit=2), returned(limit=None), returned(limit=0)) == (2, 5, 7)
    assert api.query('overview', str(project), imports='on')['map_status'] == 'complete'
    scope_only = api.query('overview', str(project), imports='off')
    assert scope_only['map_status'] == 'not_requested' and scope_only['map'] is None
    assert (returned(all=False), returned(all=True)) == (5, 7)
    assert api.query('overview', str(project), against=None)['type'] == 'overview'


@pytest.mark.parametrize('kwargs,match', [({'limit': True}, "limit must be a whole number, got 'true'"),
                                          ({'imports': 'maybe'}, "imports must be a valid boolean, got 'maybe'"),
                                          ({'limit': -1}, "limit must be a whole number, got '-1'")])
def test_invalid_noun_keywords_reject(project, kwargs, match):
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError, match=match):
        api.query('overview', str(project), **kwargs)


@pytest.mark.parametrize('noun', ['overview'])
def test_renderer_uses_canonical_map_and_artifact(project, noun):
    artifact = project / 'answer.json'
    response = run(noun, str(project), '--output', f'json={artifact}')
    assert response.returncode == 0, response.stderr
    assert 'Overview:' in response.stdout and 'Code scope' in response.stdout
    assert 'Architecture Brief' not in response.stdout
    assert json.loads(artifact.read_text(encoding='utf-8'))['type'] == 'overview'


@pytest.mark.parametrize('noun', ['overview'])
def test_final_map_proof_and_fields_retain_failure(project, monkeypatch, noun):
    def corrupt(result, args):
        result = deepcopy(result)
        result['map'].pop('rules')
        return result
    monkeypatch.setattr(ADAPTERS[noun], 'post_process', staticmethod(corrupt))
    response = run(noun, str(project), '--format', 'json', '--fields', 'scope')
    assert response.returncode == 3
    result = json.loads(response.stdout)
    assert result['type'] == 'overview'
    assert result['scope']['total_code_files'] == 7
    assert any(error['code'] == 'invalid_adapter_answer' for error in result['meta']['errors'])


@pytest.fixture
def repository(project):
    pygit2 = pytest.importorskip('pygit2')
    repo = pygit2.init_repository(str(project))
    repo.index.add_all()
    repo.index.write()
    signature = pygit2.Signature('fixture', 'fixture@example.invalid')
    repo.create_commit('HEAD', signature, signature, 'base', repo.index.write_tree(), [])
    return project


@pytest.mark.parametrize('transport', ['cli', 'api'])
def test_comparison_retains_canonical_identity_and_snapshot_proof(repository, transport):
    if transport == 'api':
        result = api.query('overview', str(repository), against='HEAD')
    elif transport == 'alias-api':
        result = api.query(uri(repository), against='HEAD')
    else:
        argv = {'cli': ['overview', str(repository), '--against', 'HEAD'],
                'alias-cli': ['architecture', str(repository), '--against', 'HEAD'],
                'alias-uri': [uri(repository, 'against=HEAD')]}[transport]
        response = run(*argv, '--format', 'json')
        assert response.returncode == 0, response.stderr
        result = json.loads(response.stdout)
    assert result['type'] == 'overview_diff'
    assert result['analysis']['basis'] == 'identical_tree'
    assert result['analysis']['complete'] is True and result['analysis']['snapshots'] == {}
    assert ArchitectureAdapter.execution_facts(result) == OverviewAdapter.execution_facts(result)


@pytest.mark.parametrize('noun', ['overview'])
def test_final_comparison_proof_cannot_be_removed(repository, monkeypatch, noun):
    def corrupt(result, args):
        result = deepcopy(result)
        result['analysis'].pop('basis')
        return result
    monkeypatch.setattr(ADAPTERS[noun], 'post_process', staticmethod(corrupt))
    response = run(noun, str(repository), '--against', 'HEAD', '--format', 'json', '--fields', 'deltas')
    assert response.returncode == 3
    result = json.loads(response.stdout)
    assert result['type'] == 'overview_diff'
    assert any(error['code'] == 'invalid_adapter_answer' for error in result['meta']['errors'])
