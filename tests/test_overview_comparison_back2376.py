"""Overview comparison qualification and existing comparison proof controls.

The transports are the subcommand and ``api.query('overview', PATH, ...)``; the ``overview://`` URI and the
``architecture`` noun retire at the cut and are checked under ``until_cut`` until then. ``--top`` retired for
``--limit``: ``--limit 1`` caps the centroid population at 4 rows as ``top=0`` did, and ``--limit 0`` is uncapped.
"""

from copy import deepcopy
import json
from urllib.parse import quote

import pytest

pygit2 = pytest.importorskip('pygit2')

from conftest import _run_reveal_direct as run  # noqa: E402
from conftest import without_covered_notes, without_request_notes  # noqa: E402
from reveal import api  # noqa: E402
from reveal.adapters.architecture import ArchitectureAdapter  # noqa: E402
from reveal.adapters.overview import OverviewAdapter  # noqa: E402


def source(complexity):
    branches = ''.join(f'    if value == {n}:\n        return {n}\n' for n in range(complexity - 1))
    return 'from helper import VALUE\n\ndef choose(value):\n' + branches + '    return VALUE\n'


def make_repository(root, *, complexity=13, content=None):
    root.mkdir(parents=True, exist_ok=True)
    repo = pygit2.init_repository(str(root))
    content = content if content is not None else source(complexity) if complexity else 'VALUE = 1\n'
    (root / 'app.py').write_text(content, encoding='utf-8')
    (root / 'helper.py').write_text('VALUE = 1\n', encoding='utf-8')
    (root / '.gitignore').write_text('ignored.py\n', encoding='utf-8')
    repo.index.add_all()
    repo.index.write()
    signature = pygit2.Signature('fixture', 'fixture@example.invalid')
    oid = repo.create_commit('HEAD', signature, signature, 'comparison fixture', repo.index.write_tree(), [])
    repo.references.create('refs/tags/base+%26=é', oid)
    return root


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return make_repository(tmp_path / 'project space & percent%')


def invoke(root, *, noun='overview', transport='cli', ref='HEAD', limit=None,
           query='', flags=(), format='json'):
    if transport == 'cli':
        argv = [noun, str(root), '--against', ref]
        if limit is not None:
            argv += ['--limit', str(limit)]
    else:  # the URI spelling, until the cut
        parameters = f'against={quote(ref, safe="")}'
        if limit is not None:
            parameters += f'&limit={limit}'
        if query:
            parameters += '&' + query
        argv = [f'{noun}://{quote(root.as_posix(), safe="/.:")}?{parameters}']
    return run(*argv, '--format', format, *flags)


# A transport parameter whose URI case retires at the cut.
TRANSPORTS = ['cli', pytest.param('uri', marks=pytest.mark.until_cut)]


def corrupt_proof(before, kind):
    result = deepcopy(before)
    analysis = result['analysis']
    if kind == 'basis':
        analysis.pop('basis')
    elif kind == 'unknown_basis':
        analysis['basis'] = 'unknown'
    elif kind == 'snapshots':
        analysis.pop('snapshots')
    elif kind == 'empty_snapshots':
        analysis['snapshots'] = {}
    elif kind in ('base', 'head'):
        analysis['snapshots'].pop(kind)
    elif kind in ('imports', 'complexity'):
        analysis['snapshots']['head'].pop(kind)
    elif kind == 'noncomplete_component':
        analysis['snapshots']['head']['complexity'] = 'incomplete'
    elif kind == 'unexpected_snapshots':
        analysis['snapshots'] = {'head': {'imports': 'complete', 'complexity': 'complete'}}
    else:
        raise AssertionError(f'unrecognized proof corruption: {kind}')
    return result


PROOF_CASES = [
    ('identical_tree', 'basis'), ('identical_tree', 'unknown_basis'),
    ('identical_tree', 'snapshots'), ('identical_tree', 'unexpected_snapshots'),
    ('snapshots', 'basis'), ('snapshots', 'unknown_basis'),
    ('snapshots', 'snapshots'), ('snapshots', 'empty_snapshots'),
    ('snapshots', 'base'), ('snapshots', 'head'),
    ('snapshots', 'imports'), ('snapshots', 'complexity'),
    ('snapshots', 'noncomplete_component'),
]


@pytest.mark.until_cut  # the architecture noun retires (overview: test_overview_comparison_uses_required_proof_guard)
@pytest.mark.parametrize('basis,kind', PROOF_CASES)
@pytest.mark.parametrize('transport', ['cli', 'uri'])
def test_existing_comparison_rejects_lost_or_contradictory_proof(project, monkeypatch, basis, kind, transport):
    if basis == 'snapshots':
        with (project / 'app.py').open('a', encoding='utf-8') as stream:
            stream.write('\n# tracked edit forces snapshots\n')
    monkeypatch.setattr(ArchitectureAdapter, 'post_process', staticmethod(
        lambda result, args: corrupt_proof(result, kind)))
    response = invoke(project, noun='architecture', transport=transport)
    assert response.returncode == 3, (response.stdout, response.stderr)
    answer = json.loads(response.stdout)
    assert answer['type'] == 'overview_diff'
    assert any(error['code'] == 'invalid_adapter_answer' for error in answer['meta']['errors'])


@pytest.mark.until_cut  # the architecture noun retires (overview: test_overview_comparison_uses_required_proof_guard)
@pytest.mark.parametrize('basis', ['identical_tree', 'snapshots'])
@pytest.mark.parametrize('transport', ['cli', 'uri'])
def test_existing_valid_comparison_proof_stays_complete(project, basis, transport):
    if basis == 'snapshots':
        with (project / 'app.py').open('a', encoding='utf-8') as stream:
            stream.write('\n# tracked edit forces snapshots\n')
    response = invoke(project, noun='architecture', transport=transport)
    assert response.returncode == 0, (response.stdout, response.stderr)
    answer = json.loads(response.stdout)
    assert answer['analysis']['basis'] == basis and answer['analysis']['complete'] is True
    if basis == 'identical_tree':
        assert answer['analysis']['snapshots'] == {}
        assert answer['deltas']['complexity_centroid'] == {
            'base': None, 'head': None, 'change': 0.0, 'top_n': 20}
    else:
        assert answer['analysis']['snapshots'] == {
            side: {'imports': 'complete', 'complexity': 'complete'} for side in ('base', 'head')}
        assert answer['deltas']['complexity_centroid'] == {
            'base': 13.0, 'head': 13.0, 'change': 0.0, 'top_n': 20}


@pytest.mark.until_cut  # the architecture noun retires (overview: test_overview_comparison_uses_required_proof_guard)
@pytest.mark.parametrize('side', ['base', 'head'])
@pytest.mark.parametrize('transport', ['cli', 'uri'])
def test_existing_required_snapshot_loss_stays_incomplete(tmp_path, side, transport):
    root = make_repository(tmp_path / 'loss', content='def broken(\n' if side == 'base' else None)
    (root / 'app.py').write_text(source(13) if side == 'base' else 'def broken(\n', encoding='utf-8')
    response = invoke(root, noun='architecture', transport=transport)
    assert response.returncode == 3, (response.stdout, response.stderr)
    answer = json.loads(response.stdout)
    assert answer['analysis']['basis'] == 'snapshots'
    assert answer['analysis']['complete'] is False
    assert answer['deltas'] is None
    assert answer['analysis']['snapshots'][side]['complexity'] != 'complete'
    assert not any(error.get('code') == 'invalid_adapter_answer'
                   for error in answer.get('meta', {}).get('errors', []))


def canonical(response, code=0):
    assert response.returncode == code, (response.stdout, response.stderr)
    answer = json.loads(response.stdout)
    assert answer['type'] == 'overview_diff'
    return answer


def same_answer(left, right):
    left, right = without_covered_notes(left), without_request_notes(right)  # the URI request's own note (BACK-2716)
    if 'execution' in left:
        assert left['execution']['command'] and right['execution']['command']
        del left['execution']['command'], right['execution']['command']
    assert left == right


LIMITS = [(1, 4), (2, 8), (5, 20), (0, 0)]  # --limit N caps the population at 4N; 0 is uncapped (top_n says 0)


@pytest.mark.parametrize('ref', ['HEAD', 'base+%26=é'])
@pytest.mark.parametrize('limit,population', LIMITS)
@pytest.mark.parametrize('provenance', [False, True])
def test_overview_comparison_exact_parity_and_live_head(project, ref, limit, population, provenance):
    (project / 'app.py').write_text(source(23), encoding='utf-8')
    flags = ['--provenance'] if provenance else []
    left = canonical(invoke(project, ref=ref, limit=limit, flags=flags))
    if not provenance:  # the API answer carries no provenance manifest
        assert api.query('overview', str(project), against=ref, limit=limit) == left
    assert left['base_ref'] == ref and left['head_ref'] == 'working tree'
    assert left['path'] == left['source'] == project.as_posix()
    assert left['analysis']['basis'] == 'snapshots' and left['analysis']['complete'] is True
    assert left['deltas']['complexity_centroid'] == {
        'base': 13.0, 'head': 23.0, 'change': 10.0, 'top_n': population}


@pytest.mark.until_cut  # the overview:// URI retires
@pytest.mark.parametrize('ref', ['HEAD', 'base+%26=é'])
@pytest.mark.parametrize('limit,population', LIMITS)
@pytest.mark.parametrize('provenance', [False, True])
def test_overview_comparison_exact_uri_parity(project, ref, limit, population, provenance):
    (project / 'app.py').write_text(source(23), encoding='utf-8')
    flags = ['--provenance'] if provenance else []
    left = canonical(invoke(project, ref=ref, limit=limit, flags=flags))
    right = canonical(invoke(project, transport='uri', ref=ref, limit=limit, flags=flags))
    same_answer(left, right)
    assert left['base_ref'] == ref and left['head_ref'] == 'working tree'
    assert left['path'] == left['source'] == project.as_posix()
    assert left['analysis']['basis'] == 'snapshots' and left['analysis']['complete'] is True
    assert left['deltas']['complexity_centroid'] == {
        'base': 13.0, 'head': 23.0, 'change': 10.0, 'top_n': population}


@pytest.mark.parametrize('transport', TRANSPORTS)
@pytest.mark.parametrize('limit,population', [(1, 4), (5, 20), (0, 0)])
def test_overview_identical_tree_retains_unmeasured_centroids(project, transport, limit, population):
    answer = canonical(invoke(project, transport=transport, limit=limit))
    assert answer['analysis'] == {'complete': True, 'basis': 'identical_tree', 'snapshots': {}}
    assert answer['head_ref'] == 'working tree'
    assert answer['deltas']['complexity_centroid'] == {
        'base': None, 'head': None, 'change': 0.0, 'top_n': population}
    text = invoke(project, transport=transport, limit=limit, format='text')
    assert text.returncode == 0
    assert 'neither snapshot was analyzed' in text.stdout
    assert 'Complexity centroid' not in text.stdout


@pytest.mark.parametrize('base,head', [(0, 0), (13, 13), (13, 23)])
def test_overview_analyzed_zero_unchanged_and_changed_are_measurements(tmp_path, base, head):
    root = make_repository(tmp_path / 'measurements', complexity=base)
    content = source(head) if head else 'VALUE = 1\n'
    (root / 'app.py').write_text(content + '\n# force real snapshots\n', encoding='utf-8')
    answer = canonical(invoke(root))
    assert answer['analysis']['basis'] == 'snapshots'
    assert answer['deltas']['complexity_centroid'] == {
        'base': float(base), 'head': float(head), 'change': float(head - base), 'top_n': 20}


def test_overview_comparison_retains_actual_cycle_and_entrypoint_deltas(project):
    (project / 'helper.py').write_text('from app import choose\nVALUE = 1\n', encoding='utf-8')
    answer = canonical(invoke(project))
    assert answer['deltas']['circular_groups'] == {'introduced': [['app.py', 'helper.py']], 'resolved': []}
    assert answer['deltas']['entry_points'] == {'added': [], 'removed': ['app.py']}
    assert answer['edge_rule'] and answer['edge_rule_sections']


@pytest.mark.parametrize('side', ['base', 'head'])
@pytest.mark.parametrize('transport', TRANSPORTS)
@pytest.mark.parametrize('fields', [(), ('--fields', 'deltas')])
def test_overview_required_snapshot_loss_survives_projection(tmp_path, side, transport, fields):
    root = make_repository(tmp_path / 'loss', content='def broken(\n' if side == 'base' else None)
    (root / 'app.py').write_text(source(13) if side == 'base' else 'def broken(\n', encoding='utf-8')
    answer = canonical(invoke(root, transport=transport, flags=fields), 3)
    assert answer['analysis']['complete'] is False and answer['analysis']['basis'] == 'snapshots'
    assert answer['deltas'] is None and answer['error']
    assert answer['analysis']['snapshots'][side]['complexity'] != 'complete'


@pytest.mark.parametrize('transport', TRANSPORTS)
@pytest.mark.parametrize('kind', ['ref', 'resource', 'nonrepo'])
@pytest.mark.parametrize('format', ['text', 'json'])
def test_overview_invalid_comparison_is_canonical_usage(project, transport, kind, format):
    root = project / 'missing' if kind == 'resource' else project.parent if kind == 'nonrepo' else project
    response = invoke(root, transport=transport, ref='missing-ref' if kind == 'ref' else 'HEAD', format=format)
    if format == 'json':
        answer = canonical(response, 2)
        assert answer['error']
        assert all(error['code'] == 'invalid_request' for error in answer['meta']['errors'])
    else:
        assert response.returncode == 2, (response.stdout, response.stderr)
        label = 'reveal overview' if transport == 'cli' else 'overview://'  # the spelling typed (BACK-2749)
        assert response.stderr.count(f'Error ({label}):') == 1
        assert 'Requested output failed' not in response.stderr


@pytest.mark.parametrize('flags', [('--against', ''), ('--against', '%FF'), ('--against', 'HEAD', '--limit', '-1')])
def test_overview_malformed_comparison_still_resolves_comparison_identity(project, flags):
    response = run('overview', str(project), *flags, '--format', 'json')
    assert canonical(response, 2)['error']


@pytest.mark.until_cut  # the overview:// URI and its ?top= retire
@pytest.mark.parametrize('query', ['against', 'against=', 'against=%FF', 'against=HEAD&top=-1'])
def test_overview_malformed_uri_still_resolves_comparison_identity(project, query):
    response = run(f'overview://{quote(project.as_posix(), safe="/.:")}?{query}', '--format', 'json')
    assert canonical(response, 2)['error']


# verbose=false is the default of the control verbose stands for, so it is not a given control (BACK-2701)
@pytest.mark.until_cut  # the overview:// URI retires
@pytest.mark.parametrize('control,value', [('no_imports', 'true'), ('no_imports', 'false'), ('all', 'true'),
                                           ('all', 'false'), ('verbose', 'true')])
def test_overview_comparison_rejects_explicit_ordinary_uri_controls(project, control, value):
    assert canonical(invoke(project, transport='uri', query=f'{control}={value}'), 2)['error']


# --all is satisfied on the comparison, which has no cap it lifts (Scott 2026-11-18, BACK-2656): it answers quietly,
# tests/test_overview_applicability_back2656.py.
@pytest.mark.parametrize('flags', [('--imports', 'off'), ('--imports', 'on'), ('--no-git',),
                                   pytest.param(('--no-imports',), marks=pytest.mark.until_cut),
                                   pytest.param(('--verbose',), marks=pytest.mark.until_cut)])
def test_overview_comparison_rejects_ordinary_cli_controls(project, flags):
    answer = canonical(invoke(project, flags=list(flags)), 2)
    assert answer['error'] and 'deprecated' not in answer['error']


def _forbid_analysis(monkeypatch):
    from reveal.adapters import overview
    from reveal.diff import architecture_diff
    calls = []
    def forbidden(*args, **kwargs):
        calls.append(True)
        raise AssertionError('incompatible comparison reached analysis')
    monkeypatch.setattr(overview, '_run_scope', forbidden)
    monkeypatch.setattr(overview, '_run_imports_analysis', forbidden)
    monkeypatch.setattr(architecture_diff, 'run_architecture_diff', forbidden)
    return calls


@pytest.mark.parametrize('control,value', [('imports', 'off'), ('imports', 'on'), ('imports', False), ('no_git', True)])
def test_api_noun_comparison_controls_reject_before_map_or_engine(project, monkeypatch, control, value):
    calls = _forbid_analysis(monkeypatch)
    with pytest.raises(ValueError, match='is not read by this answer|no longer collects Git history'):
        api.query('overview', str(project), against='HEAD', **{control: value})
    assert calls == []


# A typed False on the legacy word verbose is its default, so not given, as on every noun's verbose (the URI's
# explicit verbose=false is still refused above).
@pytest.mark.until_cut  # the overview:// URI and no_imports/verbose retire
@pytest.mark.parametrize('control,value', [('no_imports', False), ('no_imports', True), ('all', False), ('all', True),
                                           ('verbose', True)])
def test_api_comparison_controls_reject_before_map_or_engine(project, monkeypatch, control, value):
    calls = _forbid_analysis(monkeypatch)
    with pytest.raises(ValueError):
        api.query(f'overview://{project.as_posix()}?against=HEAD', **{control: value})
    assert calls == []


def test_api_none_is_no_comparison_and_typed_limit_caps_it(project, monkeypatch):
    from reveal.diff import architecture_diff
    ordinary = api.query('overview', str(project))
    assert ordinary['type'] == 'overview'
    original = architecture_diff.run_architecture_diff
    def forbidden(*args, **kwargs):
        raise AssertionError('None selected comparison')
    monkeypatch.setattr(architecture_diff, 'run_architecture_diff', forbidden)
    assert api.query('overview', str(project), against=None) == ordinary
    monkeypatch.setattr(architecture_diff, 'run_architecture_diff', original)
    result = api.query('overview', str(project), against='HEAD', limit=1)
    assert result['type'] == 'overview_diff'
    assert result['deltas']['complexity_centroid']['top_n'] == 4


@pytest.mark.until_cut  # the overview:// URI and ?top= retire
def test_api_none_resets_operation_and_typed_top_overrides_uri(project, monkeypatch):
    from reveal.diff import architecture_diff
    ordinary = api.query(f'overview://{project.as_posix()}')
    original = architecture_diff.run_architecture_diff
    def forbidden(*args, **kwargs):
        raise AssertionError('None reset selected comparison')
    monkeypatch.setattr(architecture_diff, 'run_architecture_diff', forbidden)
    assert api.query(f'overview://{project.as_posix()}?against=HEAD', against=None) == ordinary
    monkeypatch.setattr(architecture_diff, 'run_architecture_diff', original)
    result = api.query(f'overview://{project.as_posix()}?against=HEAD&top=5', top=0)
    assert result['type'] == 'overview_diff'
    assert result['deltas']['complexity_centroid']['top_n'] == 4


@pytest.mark.until_cut  # the overview:// URI retires
@pytest.mark.parametrize('query', ['against=', 'against=%FF'])
def test_api_valid_override_cannot_rescue_invalid_original_uri(project, query):
    with pytest.raises(ValueError):
        api.query(f'overview://{project.as_posix()}?{query}', against='HEAD')


@pytest.mark.parametrize('transport', ['cli', pytest.param('uri', marks=pytest.mark.until_cut), 'api'])
def test_ordinary_overview_never_calls_comparison_engine(project, monkeypatch, transport):
    from reveal.diff import architecture_diff
    def forbidden(*args, **kwargs):
        raise AssertionError('ordinary map invoked comparison engine')
    monkeypatch.setattr(architecture_diff, 'run_architecture_diff', forbidden)
    if transport == 'api':
        answer = api.query('overview', str(project))
    else:
        argv = ['overview', str(project)] if transport == 'cli' else [f'overview://{project.as_posix()}']
        response = run(*argv, '--format', 'json')
        assert response.returncode == 0, response.stderr
        answer = json.loads(response.stdout)
    assert answer['type'] == 'overview' and answer['map_status'] == 'complete'


@pytest.mark.parametrize('ref,expected', [('HEAD', 0), ('missing-ref', 2)])
@pytest.mark.parametrize('transport', TRANSPORTS)
def test_comparison_never_calls_ordinary_map_collectors(project, monkeypatch, ref, expected, transport):
    from reveal.adapters import overview
    calls = []
    def forbidden(*args, **kwargs):
        calls.append(True)
        raise AssertionError('comparison invoked ordinary map owner')
    monkeypatch.setattr(overview, '_run_scope', forbidden)
    monkeypatch.setattr(overview, '_run_imports_analysis', forbidden)
    canonical(invoke(project, transport=transport, ref=ref), expected)
    assert calls == []


@pytest.mark.parametrize('basis,kind', PROOF_CASES)
def test_overview_comparison_uses_required_proof_guard(project, monkeypatch, basis, kind):
    if basis == 'snapshots':
        (project / 'app.py').write_text(source(23), encoding='utf-8')
    monkeypatch.setattr(OverviewAdapter, 'post_process', staticmethod(
        lambda result, args: corrupt_proof(result, kind)))
    answer = canonical(invoke(project), 3)
    assert any(error['code'] == 'invalid_adapter_answer' for error in answer['meta']['errors'])


@pytest.mark.parametrize('transport', TRANSPORTS)
def test_comparison_artifact_fields_and_output_failure_keep_outcomes(project, tmp_path, transport):
    (project / 'app.py').write_text(source(23), encoding='utf-8')
    artifact = tmp_path / 'comparison.json'
    text = invoke(project, transport=transport, format='text', flags=['--output', f'json={artifact}'])
    assert text.returncode == 0, (text.stdout, text.stderr)
    answer = canonical(invoke(project, transport=transport))
    assert json.loads(artifact.read_text(encoding='utf-8')) == answer
    mirror = tmp_path / 'primary-json-mirror.json'
    primary = canonical(invoke(project, transport=transport, flags=['--output', f'json={mirror}']))
    assert json.loads(mirror.read_text(encoding='utf-8')) == primary
    selected = canonical(invoke(project, transport=transport, flags=['--fields', 'deltas']))
    assert selected['deltas'] == answer['deltas']
    assert 'analysis' not in selected  # explicit payload selection retains the independently captured outcome
    failed = canonical(invoke(project, transport=transport, flags=['--output', f'text={tmp_path}']), 3)
    assert failed['meta']['output_errors']


@pytest.mark.parametrize('flags', [('--max-items', '1'), ('--exclude', 'app.py')])
def test_comparison_controls_preserve_population_and_symmetric_policy(project, flags):
    (project / 'app.py').write_text(source(23), encoding='utf-8')
    left = canonical(invoke(project, flags=flags))
    if flags[0] == '--exclude':  # --max-items is a presentation cap of the CLI's output, not an API control
        assert api.query('overview', str(project), against='HEAD', exclude=[flags[1]]) == left
    centroid = left['deltas']['complexity_centroid']
    assert centroid['top_n'] == 20
    assert centroid['base'] == (0.0 if '--exclude' in flags else 13.0)
    assert centroid['head'] == (0.0 if '--exclude' in flags else 23.0)


@pytest.mark.until_cut  # the overview:// URI retires
@pytest.mark.parametrize('flags', [('--max-items', '1'), ('--exclude', 'app.py')])
def test_comparison_controls_answer_alike_on_the_uri(project, flags):
    (project / 'app.py').write_text(source(23), encoding='utf-8')
    left = canonical(invoke(project, flags=flags))
    right = canonical(invoke(project, transport='uri', flags=flags))
    same_answer(left, right)


def test_comparison_head_preserves_existing_transport_boundary(project):
    rejected = invoke(project, flags=['--head', '1'])
    # BACK-2654 rule 3: the unknown flag gets the teaching (supported controls), not argparse's bare error.
    assert rejected.returncode == 2 and "unsupported control '--head'; supported controls: " in rejected.stderr


@pytest.mark.until_cut  # the overview:// URI retires
def test_comparison_head_after_the_uri_is_refused_alike(project):
    # After the URI --head is the subcommand's flag (BACK-2673): refused the same way, where it was noted unused.
    response = invoke(project, transport='uri', flags=['--head', '1'])
    assert response.returncode == 2 and "unsupported control '--head'; supported controls: " in response.stderr


def test_comparison_gitignore_policy_selects_live_ignored_files(project):
    (project / 'ignored.py').write_text('from app import choose\n', encoding='utf-8')
    ignored = canonical(invoke(project))
    assert ignored['analysis']['basis'] == 'identical_tree'
    included = canonical(invoke(project, flags=['--respect-gitignore=off']))
    assert api.query('overview', str(project), against='HEAD', respect_gitignore='off') == included
    assert included['analysis']['basis'] == 'snapshots'
    assert any(row['file'] == 'app.py' and row['head'] == 1 for row in included['deltas']['fan_in'])


@pytest.mark.until_cut  # the overview:// URI retires
def test_comparison_gitignore_uri_key_answers_as_the_flag(project):
    (project / 'ignored.py').write_text('from app import choose\n', encoding='utf-8')
    included = canonical(invoke(project, flags=['--respect-gitignore=off']))
    uri = canonical(invoke(project, transport='uri', query='respect_gitignore=false'))
    same_answer(included, uri)


def test_overview_schema_declares_comparison_without_a_second_mode():
    schema = OverviewAdapter.get_schema()
    assert schema['query_params']['against']['role'] == 'operation'
    assert schema['query_params']['against']['uri_codec'] == 'percent'
    assert {'overview', 'overview_diff'} <= {output['type'] for output in schema['output_types']}
    assert 'section' not in schema['query_params']


def test_snapshot_ast_shell_never_analyzes(project, monkeypatch):
    from reveal.adapters.ast import AstAdapter
    from reveal.analyzers.imports import service
    def forbidden(*args, **kwargs):
        raise AssertionError('composition shell started analysis')
    monkeypatch.setattr(service, 'analyze', forbidden)
    monkeypatch.setattr(AstAdapter, 'get_structure', forbidden)
    AstAdapter(str(project))


@pytest.mark.parametrize('top,limit', [(1, 16), (5, 80)])
def test_comparison_builds_once_per_side_without_retired_adapter(project, monkeypatch, top, limit):
    from reveal.adapters.ast import AstAdapter
    from reveal.adapters.imports import ImportsAdapter
    from reveal.analyzers.imports import service
    calls, queries = [], []
    analyze, extract, initialize = service.analyze, AstAdapter.get_structure, AstAdapter.__init__
    def counted_analysis(scope, **kwargs):
        calls.append('imports')
        return analyze(scope, **kwargs)
    def counted_ast(self, **kwargs):
        calls.append('ast')
        return extract(self, **kwargs)
    def ast_init(self, resource, query=None):
        if query:
            queries.append(query)
        initialize(self, resource, query)
    def forbidden(*args, **kwargs):
        raise AssertionError('comparison reached retired adapter or duplicate import scan')
    monkeypatch.setattr(service, 'analyze', counted_analysis)
    monkeypatch.setattr(AstAdapter, 'get_structure', counted_ast)
    monkeypatch.setattr(AstAdapter, '__init__', ast_init)
    monkeypatch.setattr(ImportsAdapter, 'get_structure', forbidden)
    monkeypatch.setattr(ImportsAdapter, '__init__', forbidden)
    monkeypatch.setattr(ArchitectureAdapter, '__init__', forbidden)
    (project / 'app.py').write_text(source(23), encoding='utf-8')
    answer = canonical(invoke(project, limit=top))
    assert calls.count('imports') == calls.count('ast') == 2
    assert queries == [f'complexity>9&sort=-complexity&limit={limit}'] * 2
    assert answer['deltas']['complexity_centroid']['change'] == 10.0
