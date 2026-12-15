"""Overview's ordinary and comparison operations share declared execution.

The current spelling is the overview subcommand (``reveal overview PATH [--against REF]``) and ``api.query('overview',
...)``. Its retired alias, the architecture subcommand and ``architecture://`` URI (the same answer, a subclass of
OverviewAdapter), answers each request too until the cut; so do the ``surface://`` URI and the legacy flags.
"""
import copy
import json
import sys
from urllib.parse import quote

import pytest

from conftest import _run_reveal_direct as run
from reveal import api
from reveal.adapters.overview import OverviewAdapter

# overview: the current subcommand; architecture: its retired subcommand and URI, which answer until the cut.
NOUNS = ['overview', pytest.param('architecture', marks=pytest.mark.until_cut)]
# cli: the subcommand; uri: the noun's URI (architecture:// for overview's answers, surface://), until the cut.
TRANSPORTS = ['cli', pytest.param('uri', marks=pytest.mark.until_cut)]


def forms(noun, cli=(), query=''):
    """The request in each spelling of *noun*: the overview subcommand, or the architecture subcommand and URI."""
    if noun == 'overview':
        return [['overview', 'proj', *cli]]
    return [['architecture', 'proj', *cli], ['architecture://proj' + query]]


def spelled(name, transport, cli=(), query=''):
    """*name* (overview or surface) on *transport*; overview's URI is the retired architecture:// alias."""
    if transport == 'cli':
        return [name, 'proj', *cli]
    return [('architecture' if name == 'overview' else name) + '://proj' + query]


@pytest.fixture
def project(tmp_path, monkeypatch):
    pygit2 = pytest.importorskip('pygit2')
    monkeypatch.chdir(tmp_path)
    root = tmp_path / 'proj'
    root.mkdir()
    repo = pygit2.init_repository(str(root))
    (root / 'a.py').write_text('import os\n', encoding='utf-8')
    (root / 'b.py').write_text('import a\n', encoding='utf-8')
    repo.index.add_all()
    repo.index.write()
    sig = pygit2.Signature('fixture', 'fixture@example.invalid')
    oid = repo.create_commit('HEAD', sig, sig, 'fixture', repo.index.write_tree(), [])
    repo.references.create('refs/tags/base+%26=é', oid)
    (root / 'a.py').write_text('import b\n', encoding='utf-8')
    return root


def equal_answers(left, right):
    left, right = copy.deepcopy(left), copy.deepcopy(right)
    if 'execution' in left:
        assert left['execution']['command'].startswith('reveal architecture ')
        assert right['execution']['command'].startswith('reveal architecture://')
        del left['execution']['command']
        del right['execution']['command']
    for answer in (left, right):
        meta = answer.get('meta', {})
        if 'warnings' in meta:
            meta['warnings'] = [warning for warning in meta['warnings']
                                if warning.get('code') != 'retired_spelling']
    assert left == right


@pytest.mark.parametrize('cli,controls,identity', [
    ([], {}, 'overview'),
    (['--limit', '0'], {'limit': 0}, 'overview'),
    (['--limit', '2', '--imports', 'off'], {'limit': 2, 'imports': 'off'}, 'overview'),
    (['--against', 'HEAD'], {'against': 'HEAD'}, 'overview_diff'),
    (['--against', 'HEAD', '--limit', '0'], {'against': 'HEAD', 'limit': 0}, 'overview_diff'),
    (['--against', 'base+%26=é'], {'against': 'base+%26=é'}, 'overview_diff'),
])
@pytest.mark.parametrize('provenance', [False, True])
def test_exact_json_parity_of_the_subcommand_and_the_api(project, cli, controls, identity, provenance):
    flags = ['--provenance'] if provenance else []
    a = run('overview', 'proj', *cli, '--format', 'json', *flags)
    assert a.returncode == 0, a.stderr
    left = json.loads(a.stdout)
    assert left['type'] == identity
    if provenance:
        assert left['execution']['command'] == ' '.join(['reveal', 'overview', 'proj', *cli, '--format', 'json', *flags])
        left.pop('execution')
    assert left == api.query('overview', 'proj', **controls)
    assert 'has no effect' not in a.stderr and 'deprecated' not in a.stderr


@pytest.mark.until_cut
@pytest.mark.parametrize('cli,query,identity', [
    ([], '', 'overview'),
    (['--top', '0'], '?top=0', 'overview'),
    (['--top', '2', '--no-imports'], '?top=2&no_imports=true', 'overview'),
    (['--against', 'HEAD'], '?against=HEAD', 'overview_diff'),
    (['--against', 'HEAD', '--top', '0'], '?against=HEAD&top=0', 'overview_diff'),
    (['--against', 'base+%26=é'], '?against=base%2B%2526%3D%C3%A9', 'overview_diff'),
])
@pytest.mark.parametrize('provenance', [False, True])
def test_exact_json_parity(project, cli, query, identity, provenance):
    flags = ['--provenance'] if provenance else []
    a = run('architecture', 'proj', *cli, '--format', 'json', *flags)
    b = run('architecture://proj' + query, '--format', 'json', *flags)
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
    left, right = json.loads(a.stdout), json.loads(b.stdout)
    assert left['type'] == right['type'] == identity
    if provenance:
        assert left['execution']['command'] == ' '.join(
            ['reveal', 'architecture', 'proj', *cli, '--format', 'json', *flags])
        assert right['execution']['command'] == ' '.join(
            ['reveal', 'architecture://proj' + query, '--format', 'json', *flags])
    equal_answers(left, right)
    assert 'has no effect' not in a.stderr + b.stderr


@pytest.mark.parametrize('mode', ['ordinary', 'diff'])
def test_text_and_artifact_agree_with_the_json_answer(project, mode):
    cli = ['--against', 'HEAD'] if mode == 'diff' else []
    a = run('overview', 'proj', *cli, '--output', 'json=a.json')
    text = run('overview', 'proj', *cli)
    assert a.returncode == text.returncode == 0, (a.stderr, text.stderr)
    assert a.stdout == text.stdout
    artifact = json.loads((project.parent / 'a.json').read_text(encoding='utf-8'))
    assert artifact['type'] == ('overview_diff' if cli else 'overview')
    assert artifact == json.loads(run('overview', 'proj', *cli, '--format', 'json').stdout)


@pytest.mark.until_cut
@pytest.mark.parametrize('mode', ['', '?against=HEAD'])
def test_text_and_artifact_parity(project, mode):
    cli = ['--against', 'HEAD'] if mode else []
    a = run('architecture', 'proj', *cli, '--also-json', 'a.json')
    b = run('architecture://proj' + mode, '--also-json', 'b.json')
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
    assert a.stdout == b.stdout
    equal_answers(json.loads((project.parent / 'a.json').read_text(encoding='utf-8')),
                  json.loads((project.parent / 'b.json').read_text(encoding='utf-8')))


@pytest.mark.parametrize('cli', [
    ['--against', ''],
    ['--against', 'HEAD', '--limit', '-1'],
    ['--against', 'HEAD', '--imports', 'off'],  # the comparison reads no imports control
    ['--against', 'HEAD', '--imports', 'on'],
    ['--against', 'no-such-ref'],
], ids=lambda cli: ' '.join(cli))
def test_invalid_diff_keeps_resolved_identity_on_the_subcommand(project, cli):
    result = run('overview', 'proj', *cli, '--format', 'json')
    assert result.returncode == 2, result.stderr
    answer = json.loads(result.stdout)
    assert answer['type'] == 'overview_diff'
    assert answer['error']


@pytest.mark.until_cut
@pytest.mark.parametrize('query,cli', [
    ('against=', ['--against', '']),
    ('against', None),
    ('against=%FF', None),
    ('against=HEAD&top=-1', ['--against', 'HEAD', '--top', '-1']),
    ('against=HEAD&no_imports=false', None),
    ('against=HEAD&no_imports=true', ['--against', 'HEAD', '--no-imports']),
    ('against=HEAD&verbose=true', None),  # verbose=false is the default, not a given control (BACK-2701)
    ('against=no-such-ref', ['--against', 'no-such-ref']),
])
def test_invalid_diff_keeps_resolved_identity(project, query, cli):
    cases = [['architecture://proj?' + query]]
    if cli is not None:
        cases.append(['architecture', 'proj', *cli])
    for args in cases:
        result = run(*args, '--format', 'json')
        assert result.returncode == 2, result.stderr
        answer = json.loads(result.stdout)
        assert answer['type'] == 'overview_diff'
        assert answer['error']


@pytest.mark.parametrize('kind', ['missing', 'nonrepo'])
def test_diff_request_rejection_before_analysis_on_the_subcommand(project, kind):
    path = 'missing' if kind == 'missing' else '.'
    result = run('overview', path, '--against', 'HEAD', '--format', 'json')
    assert result.returncode == 2
    assert json.loads(result.stdout)['type'] == 'overview_diff'


def test_all_is_satisfied_quietly_on_the_comparison(project):
    """--all on an answer with no cap to lift is satisfied quietly: exit 0, no note, the same answer (COMMAND_MODEL
    "Applicability"; BACK-2656 note #23). Its retired spelling --verbose binds as the all control and is refused as
    unread on the comparison until the cut (test_diff_request_rejection_before_analysis)."""
    plain = run('overview', 'proj', '--against', 'HEAD', '--format', 'json')
    expanded = run('overview', 'proj', '--against', 'HEAD', '--all', '--format', 'json')
    assert plain.returncode == expanded.returncode == 0, (plain.stderr, expanded.stderr)
    answer = json.loads(expanded.stdout)
    assert answer['type'] == 'overview_diff'
    assert not any(w.get('code') == 'retired_spelling' for w in answer['meta'].get('warnings', []))
    assert 'deprecated' not in expanded.stderr
    assert answer == json.loads(plain.stdout)


@pytest.mark.until_cut
@pytest.mark.parametrize('spelling', ['cli', 'uri'])
@pytest.mark.parametrize('kind', ['missing', 'nonrepo', 'verbose'])
def test_diff_request_rejection_before_analysis(project, spelling, kind):
    path = 'missing' if kind == 'missing' else '.' if kind == 'nonrepo' else 'proj'
    argv = ['architecture', path, '--against', 'HEAD'] if spelling == 'cli' else [f'architecture://{path}?against=HEAD']
    if kind == 'verbose':
        argv.append('--verbose')
    result = run(*argv, '--format', 'json')
    assert result.returncode == 2
    assert json.loads(result.stdout)['type'] == 'overview_diff'


@pytest.mark.parametrize('noun', NOUNS)
@pytest.mark.parametrize('mode', ['ordinary', 'diff'])
@pytest.mark.parametrize('kind', ['raised', 'wrong', 'empty', 'bare', 'postwrong', 'postempty'])
def test_required_answer_and_projection_failures(project, monkeypatch, noun, mode, kind):
    from reveal.utils.results import ResultBuilder
    identity = 'overview_diff' if mode == 'diff' else 'overview'
    if kind.startswith('post'):
        monkeypatch.setattr(OverviewAdapter, 'post_process', staticmethod(
            lambda result, args: {} if kind == 'postempty' else
            ResultBuilder.create('wrong', 'proj')), raising=False)
    elif kind == 'raised':
        def failure(self, **kwargs):
            raise OSError('required input inaccessible')
        monkeypatch.setattr(OverviewAdapter, 'get_structure', failure)
    else:
        payload = {} if kind == 'empty' else {'error': 'missing evidence'} if kind == 'bare' else ResultBuilder.create('wrong', 'proj')
        monkeypatch.setattr(OverviewAdapter, 'get_structure', lambda self, **kw: payload)
    cli = ['--against', 'HEAD'] if mode == 'diff' else []
    query = '?against=HEAD' if mode == 'diff' else ''
    for argv in forms(noun, cli, query):
        result = run(*argv, '--format', 'json', '--fail-on', 'none')
        assert result.returncode == 3, result.stderr
        assert json.loads(result.stdout)['type'] == identity


@pytest.mark.parametrize('noun', NOUNS)
@pytest.mark.parametrize('kind', ['scope', 'imports', 'parse'])
def test_ordinary_missing_evidence_survives_projection(project, monkeypatch, noun, kind):
    if kind == 'scope':
        def fail(*args, **kwargs):
            raise OSError('scope unavailable')
        monkeypatch.setattr('reveal.adapters.overview.scope_dict_for_path', fail)
    elif kind == 'imports':
        from reveal.analyzers.imports import service
        build = service.analyze
        def lost(scope, **kwargs):
            built = build(scope, **kwargs)
            built.analysis.files_lost.append(scope.root / 'a.py')
            return built
        monkeypatch.setattr(service, 'analyze', lost)
    else:
        (project / 'broken.py').write_text('from missing import (\n', encoding='utf-8')
    for argv in forms(noun):
        result = run(*argv, '--format', 'json', '--fields', 'map')
        assert result.returncode == 3, result.stderr


@pytest.mark.parametrize('filename', [
    'literal%26,é&=.py',
    pytest.param('literal?%26,é.py', marks=pytest.mark.skipif(
        sys.platform == 'win32', reason='Windows filenames cannot contain question marks')),
])
def test_regular_file_answers_alike_on_the_subcommand_and_the_api(project, filename):
    target = project / filename
    target.write_text('import os\n', encoding='utf-8')
    a = run('overview', str(target), '--format', 'json')
    assert a.returncode == 0, a.stderr
    assert json.loads(a.stdout) == api.query('overview', str(target))


@pytest.mark.until_cut
@pytest.mark.parametrize('filename', [
    'literal%26,é&=.py',
    pytest.param('literal?%26,é.py', marks=pytest.mark.skipif(
        sys.platform == 'win32', reason='Windows filenames cannot contain question marks')),
])
def test_regular_file_and_encoded_resource(project, filename):
    target = project / filename
    target.write_text('import os\n', encoding='utf-8')
    a = run('architecture', str(target), '--format', 'json')
    b = run('architecture://' + quote(str(target), safe='/'), '--format', 'json')
    assert a.returncode == b.returncode == 0
    equal_answers(json.loads(a.stdout), json.loads(b.stdout))


def test_comparison_guard_rejects_dropped_diagnostic():
    with pytest.raises(AssertionError):
        equal_answers({'meta': {'errors': [{'message': 'lost'}]}}, {'meta': {'errors': []}})


@pytest.mark.parametrize('mode', ['ordinary', 'diff'])
def test_invalid_request_text_and_artifact_failure_on_the_subcommand(project, mode):
    cli = ['--against', 'no-such-ref'] if mode == 'diff' else ['--limit', '-1']
    result = run('overview', 'proj', *cli)
    assert result.returncode == 2
    assert 'Traceback' not in result.stderr
    cli = ['--against', 'HEAD'] if mode == 'diff' else []
    result = run('overview', 'proj', *cli, '--output', f'json={project}')
    assert result.returncode == 3
    assert 'artifact failed' in result.stderr
    result = run('overview', 'proj', *cli, '--format', 'json', '--output', f'json={project}')
    assert result.returncode == 3
    answer = json.loads(result.stdout)
    assert answer['type'].startswith('overview')
    assert answer['meta']['output_errors'][0]['code'] == 'artifact_write_failed'
    assert result.stderr.count('Requested JSON artifact failed') == 1


@pytest.mark.until_cut
@pytest.mark.parametrize('mode', ['ordinary', 'diff'])
def test_invalid_request_text_and_artifact_failure(project, mode):
    cli = ['--against', 'no-such-ref'] if mode == 'diff' else ['--top', '-1']
    result = run('architecture', 'proj', *cli)
    assert result.returncode == 2
    assert 'Traceback' not in result.stderr
    cli = ['--against', 'HEAD'] if mode == 'diff' else []
    result = run('architecture', 'proj', *cli, '--also-json', str(project))
    assert result.returncode == 3
    assert 'artifact failed' in result.stderr
    result = run('architecture', 'proj', *cli, '--format', 'json', '--also-json', str(project))
    assert result.returncode == 3
    answer = json.loads(result.stdout)
    assert answer['type'].startswith('overview')
    assert answer['meta']['output_errors'][0]['code'] == 'artifact_write_failed'
    assert result.stderr.count('Requested JSON artifact failed') == 1


@pytest.mark.parametrize('noun', NOUNS)
@pytest.mark.parametrize('kind', ['operational', 'dependency', 'corrupt'])
def test_git_operational_failures_are_required_analysis(project, monkeypatch, noun, kind):
    from reveal.diff import architecture_diff
    pygit2 = pytest.importorskip('pygit2')
    exc = {'operational': OSError('git unreadable'), 'dependency': ImportError('pygit2 unavailable'),
           'corrupt': pygit2.GitError('corrupt object') }[kind]
    def fail(path):
        raise exc
    monkeypatch.setattr(architecture_diff, '_open_repo', fail)
    for argv in forms(noun, ['--against', 'HEAD'], '?against=HEAD'):
        result = run(*argv, '--format', 'json')
        assert result.returncode == 3
        assert json.loads(result.stdout)['type'] == 'overview_diff'


def test_all_is_the_uncapped_map_on_the_subcommand_and_the_api(project):
    a = run('overview', 'proj', '--all', '--format', 'json')
    assert a.returncode == 0, a.stderr
    assert json.loads(a.stdout) == api.query('overview', 'proj', all=True)
    assert json.loads(a.stdout) == json.loads(run('overview', 'proj', '--limit', '0', '--format', 'json').stdout)


@pytest.mark.until_cut
@pytest.mark.parametrize('flag', ['--verbose'])
def test_ordinary_global_controls_have_exact_parity(project, flag):
    a = run('architecture', 'proj', flag, '--format', 'json')
    b = run('architecture://proj', flag, '--format', 'json')
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
    equal_answers(json.loads(a.stdout), json.loads(b.stdout))


@pytest.mark.parametrize('flags,controls', [([], {}), (['--exclude', 'b.py'], {'exclude': 'b.py'}),
                                            (['--respect-gitignore=off'], {'respect_gitignore': 'off'})])
def test_diff_actual_scope_and_fast_proof_on_the_subcommand_and_the_api(project, flags, controls):
    # Dirty contents exercise snapshots; a restored tree exercises the unchanged proof.
    for dirty in (True, False):
        if not dirty:
            (project / 'a.py').write_text('import os\n', encoding='utf-8')
        a = run('overview', 'proj', '--against', 'HEAD', '--format', 'json', *flags)
        assert a.returncode == 0, a.stderr
        left = json.loads(a.stdout)
        assert left == api.query('overview', 'proj', against='HEAD', **controls)
        assert left['analysis']['complete']
        if not flags and not dirty:
            assert left['analysis']['basis'] == 'identical_tree'


@pytest.mark.until_cut
@pytest.mark.parametrize('flags', [[], ['--exclude', 'b.py'], ['--no-gitignore']])
def test_diff_actual_scope_and_fast_proof(project, flags):
    # Dirty contents exercise snapshots; a restored tree exercises the unchanged proof.
    for dirty in (True, False):
        if not dirty:
            (project / 'a.py').write_text('import os\n', encoding='utf-8')
        a = run('architecture', 'proj', '--against', 'HEAD', '--format', 'json', *flags)
        b = run('architecture://proj?against=HEAD', '--format', 'json', *flags)
        assert a.returncode == b.returncode == 0
        left, right = json.loads(a.stdout), json.loads(b.stdout)
        equal_answers(left, right)
        assert left['analysis']['complete']
        if not flags and not dirty:
            assert left['analysis']['basis'] == 'identical_tree'


def test_all_expands_the_map_on_the_subcommand(project):
    for number in range(6):
        folder = project / f'component{number}'
        folder.mkdir()
        (folder / 'value.py').write_text('VALUE=1\n', encoding='utf-8')
    ordinary = run('overview', 'proj', '--format', 'json')
    expanded = run('overview', 'proj', '--all', '--format', 'json')
    assert ordinary.returncode == expanded.returncode == 0
    assert json.loads(ordinary.stdout)['map']['components']['returned'] == 5
    assert json.loads(expanded.stdout)['map']['components']['returned'] == 7


@pytest.mark.until_cut
def test_all_expands_the_map_alike_on_both_forms(project):
    for number in range(6):
        folder = project / f'component{number}'
        folder.mkdir()
        (folder / 'value.py').write_text('VALUE=1\n', encoding='utf-8')
    ordinary = run('architecture://proj', '--format', 'json')
    expanded = run('architecture://proj', '--all', '--format', 'json')
    assert ordinary.returncode == expanded.returncode == 0
    assert json.loads(ordinary.stdout)['map']['components']['returned'] == 5
    assert json.loads(expanded.stdout)['map']['components']['returned'] == 7
    # BACK-2654 item 1c: the subcommand takes the global --all as the URI form does (it used to exit 2)
    typed = run('architecture', 'proj', '--all', '--format', 'json')
    assert typed.returncode == 0, typed.stderr
    equal_answers(json.loads(typed.stdout), json.loads(expanded.stdout))


@pytest.mark.parametrize('transport', TRANSPORTS)
@pytest.mark.parametrize('mode', ['ordinary', 'diff'])
def test_runtime_artifact_failure_preserves_primary_json(project, monkeypatch, mode, transport):
    def fail(*args, **kwargs):
        raise OSError('requested artifact failed')
    monkeypatch.setattr('reveal.utils.json_utils.write_also_json', fail)
    argv = spelled('overview', transport, ['--against', 'HEAD'] if mode == 'diff' else [],
                   '?against=HEAD' if mode == 'diff' else '')
    result = run(*argv, '--format', 'json')
    assert result.returncode == 3, result.stderr
    assert json.loads(result.stdout)['meta']['output_errors']


@pytest.mark.parametrize('noun', NOUNS)
@pytest.mark.parametrize('mode', ['ordinary', 'diff'])
@pytest.mark.parametrize('incomplete,artifact_failure,expected', [
    (False, False, 0), (True, False, 3), (False, True, 3),
])
def test_closed_pipe_preserves_independent_failures(project, noun, mode, incomplete, artifact_failure, expected):
    import os
    import subprocess
    if incomplete:
        (project / 'broken.py').write_text('from missing import (\n', encoding='utf-8')
    argv = [sys.executable, '-m', 'reveal', noun, 'proj']
    if mode == 'diff':
        argv.extend(['--against', 'HEAD'])
    if artifact_failure:
        argv.extend(['--output', f'json={project}'] if noun == 'overview' else ['--also-json', str(project)])
    with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          env=os.environ.copy()) as process:
        process.stdout.close()
        code = process.wait(timeout=30)
        errors = process.stderr.read().decode('utf-8', errors='replace')
    assert code == expected, errors
    assert 'Traceback' not in errors


@pytest.mark.parametrize('noun', NOUNS)
@pytest.mark.parametrize('incomplete', [False, True])
def test_postprocess_cannot_drop_required_comparison_proof(project, monkeypatch, noun, incomplete):
    if incomplete:
        (project / 'broken.py').write_text('from missing import (\n', encoding='utf-8')
    def project_answer(result, args):
        return {key: value for key, value in result.items() if key != 'analysis'}
    monkeypatch.setattr(OverviewAdapter, 'post_process', staticmethod(project_answer), raising=False)
    for argv in forms(noun, ['--against', 'HEAD'], '?against=HEAD'):
        result = run(*argv, '--format', 'json')
        assert result.returncode == 3, result.stderr
        assert json.loads(result.stdout)['type'] == 'overview_diff'


@pytest.mark.parametrize('noun', NOUNS)
@pytest.mark.parametrize('incomplete', [False, True])
def test_fields_projection_retains_preanalysis_facts(project, noun, incomplete):
    if incomplete:
        (project / 'broken.py').write_text('from missing import (\n', encoding='utf-8')
    for argv in forms(noun, ['--against', 'HEAD'], '?against=HEAD'):
        result = run(*argv, '--format', 'json', '--fields', 'deltas')
        assert result.returncode == (3 if incomplete else 0), result.stderr


@pytest.mark.parametrize('transport', TRANSPORTS)
@pytest.mark.parametrize('name,identity', [
    ('overview', 'overview'), ('overview', 'overview_diff'), ('surface', 'surface_scan'),
])
@pytest.mark.parametrize('phase', ['analysis', 'postprocess'])
@pytest.mark.parametrize('field', ['errors', 'warnings'])
@pytest.mark.parametrize('bad', [None, 7, ['unusable'], [{'type': 'retained', 'code': 'retained', 'message': 'valid diagnostic'}, 'unusable']])
def test_malformed_trust_frame_is_canonical_failure(project, monkeypatch, transport, name, identity, phase, field, bad):
    from reveal.adapters.surface import SurfaceAdapter
    from reveal.utils.results import ResultBuilder
    owner = OverviewAdapter if name == 'overview' else SurfaceAdapter
    result = ResultBuilder.create(identity, 'proj',
                                  data={'analysis': {'complete': True}} if identity == 'overview_diff' else {})
    # Simulate a malformed plugin answer after construction, not a builder rejection.
    result['meta'] = {field: bad}
    if phase == 'analysis':
        monkeypatch.setattr(owner, 'get_structure', lambda self, **kwargs: result)
    else:
        monkeypatch.setattr(owner, 'post_process', staticmethod(lambda before, args: result), raising=False)
    diff = identity == 'overview_diff'
    answer = run(*spelled(name, transport, ['--against', 'HEAD'] if diff else [], '?against=HEAD' if diff else ''),
                 '--format', 'json')
    assert answer.returncode == 3, answer.stderr
    payload = json.loads(answer.stdout)
    assert payload['type'] == identity
    assert any(e.get('code') == 'invalid_adapter_answer' for e in payload['meta']['errors'])
    if isinstance(bad, list) and bad and isinstance(bad[0], dict):
        assert bad[0] in payload['meta'][field]


@pytest.mark.parametrize('noun', NOUNS)
@pytest.mark.parametrize('keep_proof,expected', [(False, 3), (True, 2)])
@pytest.mark.parametrize('copy_result', [False, True])
def test_postprocess_usage_cannot_hide_lost_required_proof(project, monkeypatch, noun, keep_proof, expected, copy_result):
    def process(result, args):
        if copy_result:
            result = copy.deepcopy(result)
        if not keep_proof:
            result.pop('analysis')
        result['error'] = 'invalid entry'
        result['meta'] = {'errors': [{'code': 'invalid_request', 'message': 'invalid entry'}]}
        return result
    monkeypatch.setattr(OverviewAdapter, 'post_process', staticmethod(process), raising=False)
    for argv in forms(noun, ['--against', 'HEAD'], '?against=HEAD'):
        answer = run(*argv, '--format', 'json')
        assert answer.returncode == expected, answer.stderr


@pytest.mark.parametrize('mode', ['ordinary', 'diff', 'surface'])
@pytest.mark.parametrize('phase', ['analysis', 'postprocess'])
@pytest.mark.parametrize('bad_type', [[], {}])
@pytest.mark.parametrize('transport', TRANSPORTS)
@pytest.mark.parametrize('format', ['json', 'text'])
def test_malformed_consumed_warning_type_is_required_failure(project, monkeypatch, mode, phase, bad_type, transport, format):
    from reveal.adapters.surface import SurfaceAdapter
    name = 'surface' if mode == 'surface' else 'overview'
    owner = SurfaceAdapter if mode == 'surface' else OverviewAdapter
    def inject(result):
        result.setdefault('meta', {}).setdefault('warnings', []).append(
            {'type': bad_type, 'message': 'retain malformed diagnostic detail'})
        return result
    original = owner.get_structure
    if phase == 'analysis':
        def answer(self, **kwargs):
            return inject(original(self, **kwargs))
        monkeypatch.setattr(owner, 'get_structure', answer)
    else:
        monkeypatch.setattr(owner, 'post_process', staticmethod(
            lambda result, args: inject(result)), raising=False)
    argv = spelled(name, transport, ['--against', 'HEAD'] if mode == 'diff' else [],
                   '?against=HEAD' if mode == 'diff' else '')
    result = run(*argv, '--format', format)
    assert result.returncode == 3, result.stderr
    assert 'Traceback' not in result.stderr
    if format == 'json':
        payload = json.loads(result.stdout)
        assert any('retain malformed diagnostic detail' in e.get('message', '') for e in payload['meta']['errors'])
        assert all(isinstance(w.get('type'), str) and w['type'] for w in payload['meta']['warnings'])
        assert any(e.get('code') == 'invalid_adapter_answer' for e in payload['meta']['errors'])


@pytest.mark.parametrize('transport', TRANSPORTS)
@pytest.mark.parametrize('name', ['overview', 'surface'])
@pytest.mark.parametrize('warning', [{'type': 'unknown_custom_warning', 'message': 'valid detail'},
                                   {'code': 'custom_code', 'message': 'valid detail'}])
def test_unknown_string_warning_is_valid_but_absent_type_is_failure(project, monkeypatch, transport, name, warning):
    from reveal.adapters.surface import SurfaceAdapter
    owner = OverviewAdapter if name == 'overview' else SurfaceAdapter
    original = owner.get_structure
    def answer(self, **kwargs):
        result = original(self, **kwargs)
        result.setdefault('meta', {}).setdefault('warnings', []).append(warning)
        return result
    monkeypatch.setattr(owner, 'get_structure', answer)
    result = run(*spelled(name, transport), '--format', 'json')
    assert result.returncode == (0 if 'type' in warning else 3)
    payload = json.loads(result.stdout)
    if 'type' in warning:
        assert warning in payload['meta']['warnings']
    else:
        assert warning not in payload['meta']['warnings']
        assert any('valid detail' in e.get('message', '') for e in payload['meta']['errors'])


@pytest.mark.parametrize('name,identity', [
    ('overview', 'overview'), ('overview', 'overview_diff'), ('surface', 'surface_scan'),
])
@pytest.mark.parametrize('transport', TRANSPORTS)
def test_inaccessible_resource_is_canonical_analysis_failure(project, monkeypatch, name, identity, transport):
    from pathlib import Path
    stat = Path.stat
    def inaccessible(self, *args, **kwargs):
        if str(self) in ('proj', str(project)):
            raise PermissionError('injected resource access failure')
        return stat(self, *args, **kwargs)
    monkeypatch.setattr(Path, 'stat', inaccessible)
    diff = identity == 'overview_diff'
    argv = spelled(name, transport, ['--against', 'HEAD'] if diff else [], '?against=HEAD' if diff else '')
    result = run(*argv, '--format', 'json')
    assert result.returncode == 3, result.stderr
    payload = json.loads(result.stdout)
    assert payload['type'] == identity
    assert payload['meta']['errors'][0]['code'] == 'analysis'
    assert 'injected resource access failure' in payload['error']


def test_legacy_subcommand_still_publishes_outer_scope(project, monkeypatch):
    from reveal.cli.commands.check import create_check_parser
    from reveal.cli.routing import subcommand
    from reveal.utils.exclusions import scope_matcher
    original = subcommand.dispatch_scope
    calls = []
    def scope(target, excludes):
        calls.append((target, excludes))
        return original(target, excludes)
    monkeypatch.setattr(subcommand, 'dispatch_scope', scope)
    parser = create_check_parser()
    def legacy_runner(args):
        matcher = scope_matcher(project)
        assert matcher is not None
        assert matcher('b.py', False)
        assert not matcher('a.py', False)
    subcommand.dispatch_subcommand('check', parser, legacy_runner,
                                  parser.parse_args(['proj', '--exclude', 'b.py']))
    assert calls == [('proj', ['b.py'])]


def test_declared_subcommand_establishes_scope_once(project, monkeypatch):
    from reveal.cli.routing import subcommand
    from reveal.utils import exclusions
    original = exclusions.dispatch_scope
    calls = []
    def scope(target, excludes):
        calls.append(target)
        return original(target, excludes)
    monkeypatch.setattr(subcommand, 'dispatch_scope', scope)
    monkeypatch.setattr(exclusions, 'dispatch_scope', scope)
    result = run('overview', 'proj', '--format', 'json')
    assert result.returncode == 0
    assert calls == ['proj']
