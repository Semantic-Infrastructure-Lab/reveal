"""A capped required import snapshot cannot supply architectural deltas."""

from dataclasses import replace
import json
from pathlib import Path

import pytest

pygit2 = pytest.importorskip('pygit2')

from conftest import _run_reveal_direct as run  # noqa: E402
from reveal.analyzers.imports import service  # noqa: E402
from reveal.diff import architecture_diff as diff  # noqa: E402


@pytest.fixture
def project(tmp_path):
    root = tmp_path / 'project'
    root.mkdir()
    repo = pygit2.init_repository(str(root))
    for name, source in {'a.py': 'import b\n', 'b.py': 'VALUE = 1\n'}.items():
        (root / name).write_text(source, encoding='utf-8')
    repo.index.add_all()
    repo.index.write()
    author = pygit2.Signature('fixture', 'fixture@example.invalid')
    repo.create_commit('HEAD', author, author, 'fixture', repo.index.write_tree(), [])
    return root


def dirty(root):
    with (root / 'a.py').open('a', encoding='utf-8') as stream:
        stream.write('# equivalent dirty snapshot\n')


def cap_snapshot(monkeypatch, root, side, evidence='both', limit=1):
    """Use actual bounded discovery, optionally retain only one authoritative cap record."""
    original = service.analyze
    observed = []

    def analyze(scope, **kwargs):
        selected = (scope.root.resolve() == root.resolve()) is (side == 'head')
        built = original(replace(scope, cap=limit) if selected else scope, **kwargs)
        if selected:
            observed.append((len(built.files.candidates), built.files.capped))
            if evidence == 'metadata':
                built = replace(built, files=replace(built.files, capped=False))
            elif evidence == 'files':
                built.analysis.resolution.capped = False
        return built

    monkeypatch.setattr(service, 'analyze', analyze)
    return observed


def invoke(root, scheme, transport, *flags):
    args = ([scheme, str(root), '--against', 'HEAD'] if transport == 'command'
            else [f'{scheme}://{root.as_posix()}?against=HEAD'])
    return run(*args, '--format', 'json', *flags)


# ``overview PATH --against REF`` is the current spelling; architecture and both URI forms retire at the cut.
RETIRING = [('architecture', 'command'), ('architecture', 'uri'), ('overview', 'uri')]


def assert_capped_comparison_is_rejected(project, monkeypatch, scheme, transport, side, evidence):
    dirty(project)
    observed = cap_snapshot(monkeypatch, project, side, evidence)
    response = invoke(project, scheme, transport)
    result = json.loads(response.stdout)
    assert observed == [(1, True)]
    assert response.returncode == 3, response.stdout
    assert result['analysis']['snapshots'][side] == {'imports': 'incomplete', 'complexity': 'complete'}
    other = 'head' if side == 'base' else 'base'
    assert result['analysis']['snapshots'][other] == {'imports': 'complete', 'complexity': 'complete'}
    assert result['analysis']['complete'] is False and result['deltas'] is None
    warnings = [w for w in result['meta']['warnings'] if w['type'] == 'scan_capped']
    assert len(warnings) == 1
    assert warnings[0]['snapshot'] == side and warnings[0]['component'] == 'imports'


@pytest.mark.parametrize('side', ['base', 'head'])
@pytest.mark.parametrize('evidence', ['both', 'metadata', 'files'])
def test_real_capped_snapshot_rejects_comparison(project, monkeypatch, side, evidence):
    assert_capped_comparison_is_rejected(project, monkeypatch, 'overview', 'command', side, evidence)


@pytest.mark.until_cut
@pytest.mark.parametrize('scheme,transport', RETIRING)
@pytest.mark.parametrize('side', ['base', 'head'])
@pytest.mark.parametrize('evidence', ['both', 'metadata', 'files'])
def test_real_capped_snapshot_rejects_comparison_on_retiring_forms(project, monkeypatch, scheme, transport, side,
                                                                   evidence):
    assert_capped_comparison_is_rejected(project, monkeypatch, scheme, transport, side, evidence)


def assert_cap_stays_failed(response, answer):
    from reveal.mcp_server import _ToolFailure
    result = json.loads(response.stdout)
    assert response.returncode == 3
    assert result['analysis']['complete'] is False
    assert result['execution']['command']
    assert any(w['type'] == 'scan_capped' for w in result['meta']['warnings'])
    assert isinstance(answer, _ToolFailure)
    assert 'comparison unavailable' in answer.lower()


@pytest.mark.parametrize('side', ['base', 'head'])
def test_cap_remains_failed_through_fields_provenance_and_mcp(project, monkeypatch, side):
    pytest.importorskip('mcp')
    from reveal.mcp_server import reveal_run

    dirty(project)
    cap_snapshot(monkeypatch, project, side)
    response = invoke(project, 'overview', 'command', '--fields', 'analysis', '--provenance')
    answer = reveal_run(['overview', project.as_posix(), '--against', 'HEAD', '--format', 'json', '--provenance'])
    assert_cap_stays_failed(response, answer)


@pytest.mark.until_cut
@pytest.mark.parametrize('scheme', ['architecture', 'overview'])
@pytest.mark.parametrize('side', ['base', 'head'])
def test_cap_remains_failed_through_the_retiring_uri_forms(project, monkeypatch, scheme, side):
    pytest.importorskip('mcp')
    from reveal.mcp_server import reveal_query

    dirty(project)
    cap_snapshot(monkeypatch, project, side)
    response = invoke(project, scheme, 'uri', '--fields', 'analysis', '--provenance')
    answer = reveal_query(f'{scheme}://{project.as_posix()}?against=HEAD', provenance=True)
    assert_cap_stays_failed(response, answer)


def assert_uncapped_population_is_measured(project, monkeypatch, scheme, *flags):
    dirty(project)
    before = invoke(project, scheme, 'command', *flags)
    observed = cap_snapshot(monkeypatch, project, 'head', limit=2)
    after = invoke(project, scheme, 'command', *flags)
    assert observed == [(2, False)]
    assert before.returncode == after.returncode == 0
    assert json.loads(before.stdout) == json.loads(after.stdout)


@pytest.mark.parametrize('limit', [0, 5])
def test_uncapped_exact_population_keeps_measured_comparison(project, monkeypatch, limit):
    assert_uncapped_population_is_measured(project, monkeypatch, 'overview', '--limit', str(limit))


@pytest.mark.until_cut
@pytest.mark.parametrize('scheme', ['architecture', 'overview'])
@pytest.mark.parametrize('top', [0, 5])
def test_uncapped_exact_population_keeps_measured_comparison_with_top(project, monkeypatch, scheme, top):
    assert_uncapped_population_is_measured(project, monkeypatch, scheme, '--top', str(top))


def test_identical_tree_needs_no_import_scan_even_with_tiny_cap(project, monkeypatch):
    observed = cap_snapshot(monkeypatch, project, 'head')
    result = diff.run_architecture_diff(Path(project), 'HEAD')
    assert observed == []
    assert result['analysis'] == {'complete': True, 'basis': 'identical_tree', 'snapshots': {}}
    assert result['deltas']['complexity_centroid']['base'] is None
