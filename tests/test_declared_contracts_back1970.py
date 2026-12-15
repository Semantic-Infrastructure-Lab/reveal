"""The contracts spellings share binding, producer evidence and requested output."""
import copy
import json
import os
import subprocess
import sys
from urllib.parse import quote

import pytest

from conftest import _run_reveal_direct as run
from conftest import is_request_note, without_request_notes
from reveal.adapters.contracts import ContractsAdapter


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = tmp_path / 'proj'
    root.mkdir()
    (root/'contract.py').write_text(
        'from abc import ABC, abstractmethod\nclass Contract(ABC):\n'
        ' @abstractmethod\n def go(self): pass\n' +
        ''.join(f'class Impl{i}(Contract):\n def go(self): return {i}\n' for i in range(8)),
        encoding='utf-8')
    (root/'contract.go').write_text('package p\ntype GoContract interface { Go() }\n', encoding='utf-8')
    return root


# The two transports of one request: the subcommand, and the retiring contracts:// URI until the cut.
TRANSPORTS = ['cli', pytest.param('uri', marks=pytest.mark.until_cut)]


def _target(transport, target='proj'):
    return ['contracts', target] if transport == 'cli' else ['contracts://' + target]


def equal_answers(left, right):
    left, right = copy.deepcopy(left), without_request_notes(right)  # the URI request's own note (BACK-2716)
    if 'execution' in left:
        del left['execution']['command']
        del right['execution']['command']
    assert left == right


@pytest.mark.parametrize('cli,cap', [
    ([], 5), (['--abstract-only'], 5), (['--implementations', 'off'], 5), (['--implementations-limit', '0'], 0),
    (['--implementations-limit', '3.0'], 3), (['--implementations-limit', '20'], 20),
])
@pytest.mark.parametrize('provenance', [False, True])
def test_ordered_polyglot_implementers_and_provenance(project, cli, cap, provenance):
    flags = ['--provenance'] if provenance else []
    argv = ['contracts', 'proj', *cli, '--format', 'json', *flags]
    result = run(*argv)
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    assert answer['type'] == 'contracts' and answer['impls_cap'] == cap
    assert sorted(answer['by_language']) == ['go', 'python']
    if provenance:
        assert answer['execution']['command'] == ' '.join(['reveal', *argv])
    assert 'has no effect' not in result.stderr and not answer['meta']['warnings']
    if '--implementations' not in cli:
        implementations = answer['by_language']['python']['abcs'][0]['implementations']
        assert [row['name'] for row in implementations] == [f'Impl{i}' for i in range(8)]


@pytest.mark.until_cut
@pytest.mark.parametrize('cli,query,cap', [
    ([], '', 5), (['--abstract-only'], '?abstract_only=true', 5),
    (['--implementations', 'off'], '?implementations=off', 5),
    (['--implementations-limit', '0'], '?implementations_limit=0', 0), (['--implementations-limit', '3.0'], '?implementations_limit=3.0', 3),
    (['--implementations-limit', '20'], '?implementations_limit=20', 20),
])
@pytest.mark.parametrize('provenance', [False, True])
def test_exact_json_parity_including_ordered_polyglot_implementers(project, cli, query, cap, provenance):
    flags = ['--provenance'] if provenance else []
    left_argv = ['contracts', 'proj', *cli, '--format', 'json', *flags]
    right_argv = ['contracts://proj'+query, '--format', 'json', *flags]
    a, b = run(*left_argv), run(*right_argv)
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
    left, right = json.loads(a.stdout), json.loads(b.stdout)
    assert left['type'] == right['type'] == 'contracts'
    assert left['impls_cap'] == right['impls_cap'] == cap
    if provenance:
        assert left['execution']['command'] == ' '.join(['reveal', *left_argv])
        assert right['execution']['command'] == ' '.join(['reveal', *right_argv])
    equal_answers(left, right)
    assert 'has no effect' not in a.stderr+b.stderr
    if '--implementations' not in cli:
        assert len(left['by_language']['python']['abcs'][0]['implementations']) == 8


@pytest.mark.parametrize('cli,cut', [([], True), (['--implementations-limit', '3.0'], True),
                                    (['--implementations-limit', '0'], False)])
def test_text_caps_and_human_artifacts_keep_full_arrays(project, cli, cut):
    a = run('contracts', 'proj', *cli, '--output', 'json=a.json')
    assert a.returncode == 0, a.stderr
    assert ('more' in a.stdout) is cut
    saved = json.loads((project.parent/'a.json').read_text(encoding='utf-8'))
    assert len(saved['by_language']['python']['abcs'][0]['implementations']) == 8
    assert saved == json.loads(run('contracts', 'proj', *cli, '--format', 'json').stdout)


@pytest.mark.until_cut
@pytest.mark.parametrize('cli,query,cut', [([], '', True), (['--implementations-limit', '3.0'], '?implementations_limit=3.0', True),
                                          (['--implementations-limit', '0'], '?implementations_limit=0', False)])
def test_text_caps_and_human_artifacts_keep_full_arrays_on_both_spellings(project, cli, query, cut):
    a = run('contracts', 'proj', *cli, '--also-json', 'a.json')
    b = run('contracts://proj'+query, '--also-json', 'b.json')
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
    assert a.stdout == b.stdout
    assert ('more' in a.stdout) is cut
    left = json.loads((project.parent/'a.json').read_text(encoding='utf-8'))
    right = json.loads((project.parent/'b.json').read_text(encoding='utf-8'))
    equal_answers(left, right)
    assert len(left['by_language']['python']['abcs'][0]['implementations']) == 8


@pytest.mark.parametrize('cli', [['--implementations-limit', '-1'], ['--implementations-limit', '1.5'],
                                 ['--implementations-limit', '1e3'], ['--implementations-limit', 'true'],
                                 ['--implementations', 'garbage']])
def test_resolved_parameter_rejection_is_canonical_usage(project, cli):
    result = run('contracts', 'proj', *cli, '--format', 'json')
    assert result.returncode == 2, result.stderr
    answer = json.loads(result.stdout)
    assert answer['type'] == 'contracts' and answer['error']


@pytest.mark.until_cut
@pytest.mark.parametrize('query,cli', [
    ('implementations_limit=-1', ['--implementations-limit', '-1']), ('implementations_limit=1.5', ['--implementations-limit', '1.5']),
    ('implementations_limit=1e3', ['--implementations-limit', '1e3']), ('implementations_limit=true', ['--implementations-limit', 'true']),
    ('implementations_limit', None), ('abstract_only=garbage', None), ('implementations=garbage', None),
])
def test_uri_parameter_rejection_is_canonical_usage(project, query, cli):
    requests = [['contracts://proj?'+query]]
    if cli is not None:
        requests.append(['contracts', 'proj', *cli])
    for argv in requests:
        result = run(*argv, '--format', 'json')
        assert result.returncode == 2, result.stderr
        answer = json.loads(result.stdout)
        assert answer['type'] == 'contracts' and answer['error']


def test_parser_rejection_has_usage_and_empty_stdout(project):
    result = run('contracts', 'proj', '--implementations-limit')
    assert result.returncode == 2 and result.stdout == ''
    assert 'usage:' in result.stderr


@pytest.mark.parametrize('value', ['on', 'true', '1'])
def test_explicit_boolean_controls_match_default(project, value):
    a = run('contracts', 'proj', '--format', 'json')
    b = run('contracts', 'proj', '--implementations', value, '--format', 'json')
    assert a.returncode == b.returncode == 0, a.stderr + b.stderr
    assert json.loads(a.stdout) == json.loads(b.stdout)


@pytest.mark.until_cut
@pytest.mark.parametrize('query', ['abstract_only=false', 'abstract_only=0', 'implementations=true', 'implementations=1'])
def test_explicit_uri_boolean_controls_match_default(project, query):
    a = run('contracts', 'proj', '--format', 'json')
    b = run('contracts://proj?'+query, '--format', 'json')
    assert a.returncode == b.returncode == 0
    equal_answers(json.loads(a.stdout), json.loads(b.stdout))


@pytest.mark.parametrize('filename', ['literal%26,é&=.py', pytest.param('literal?%26,é.py', marks=
    pytest.mark.skipif(sys.platform == 'win32', reason='Windows filenames cannot contain question marks'))])
def test_regular_file_resource_with_uri_metacharacters(project, filename):
    target = project/filename
    target.write_text('from abc import ABC\nclass Contract(ABC): pass\n', encoding='utf-8')
    a = run('contracts', str(target), '--format', 'json')
    assert a.returncode == 0, a.stderr
    assert json.loads(a.stdout)['total_contracts'] == 1


@pytest.mark.until_cut
@pytest.mark.parametrize('filename', ['literal%26,é&=.py', pytest.param('literal?%26,é.py', marks=
    pytest.mark.skipif(sys.platform == 'win32', reason='Windows filenames cannot contain question marks'))])
def test_encoded_regular_file_resource(project, filename):
    target = project/filename
    target.write_text('from abc import ABC\nclass Contract(ABC): pass\n', encoding='utf-8')
    a = run('contracts', str(target), '--format', 'json')
    b = run('contracts://'+quote(str(target), safe='/'), '--format', 'json')
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
    equal_answers(json.loads(a.stdout), json.loads(b.stdout))
    assert json.loads(a.stdout)['total_contracts'] == 1


def test_literal_percent_directory_is_the_path_as_typed(project):
    literal, decoded = project.parent/'literal%26', project.parent/'literal&'
    literal.mkdir()
    decoded.mkdir()
    (literal/'contract.py').write_text('from abc import ABC\nclass Contract(ABC): pass\n', encoding='utf-8')
    a = run('contracts', str(literal), '--format', 'json')
    assert a.returncode == 0, a.stderr
    assert json.loads(a.stdout)['total_contracts'] == 1
    assert json.loads(run('contracts', str(decoded), '--format', 'json').stdout)['total_contracts'] == 0


@pytest.mark.until_cut
def test_literal_percent_resource_has_existing_path_precedence(project):
    literal, decoded = project.parent/'literal%26', project.parent/'literal&'
    literal.mkdir()
    decoded.mkdir()
    (literal/'contract.py').write_text('from abc import ABC\nclass Contract(ABC): pass\n', encoding='utf-8')
    a = run('contracts', str(literal), '--format', 'json')
    b = run('contracts://'+str(literal), '--format', 'json')
    assert a.returncode == b.returncode == 0
    equal_answers(json.loads(a.stdout), json.loads(b.stdout))
    assert json.loads(a.stdout)['total_contracts'] == 1


@pytest.mark.parametrize('flags,total', [([], 2), (['--exclude', 'contract.go'], 1), (['--respect-gitignore=off'], 3)])
def test_real_scope_and_gitignore(project, flags, total):
    (project/'.gitignore').write_text('ignored.py\n', encoding='utf-8')
    (project/'ignored.py').write_text('from abc import ABC\nclass Ignored(ABC): pass\n', encoding='utf-8')
    a = run('contracts', 'proj', '--format', 'json', *flags)
    assert a.returncode == 0, a.stderr
    assert json.loads(a.stdout)['total_contracts'] == total


@pytest.mark.until_cut
@pytest.mark.parametrize('flags', [[], ['--exclude', 'contract.go'], ['--no-gitignore']])
def test_real_scope_and_gitignore_parity(project, flags):
    (project/'.gitignore').write_text('ignored.py\n', encoding='utf-8')
    (project/'ignored.py').write_text('from abc import ABC\nclass Ignored(ABC): pass\n', encoding='utf-8')
    a = run('contracts', 'proj', '--format', 'json', *flags)
    b = run('contracts://proj', '--format', 'json', *flags)
    assert a.returncode == b.returncode == 0
    equal_answers(json.loads(a.stdout), json.loads(b.stdout))
    assert json.loads(a.stdout)['total_contracts'] == (3 if '--no-gitignore' in flags else 1 if '--exclude' in flags else 2)


@pytest.mark.parametrize('kind', ['clean', 'empty', 'unsupported'])
def test_default_resource_and_disclosed_empty_inventory_are_complete(project, monkeypatch, kind):
    if kind != 'clean':
        for file in project.iterdir():
            file.unlink()
    if kind == 'unsupported':
        (project/'source.lua').write_text('local value = 1\n', encoding='utf-8')
    monkeypatch.chdir(project)
    a = run('contracts', '--format', 'json', '--fail-on', 'none')
    b = run('contracts', '.', '--format', 'json', '--fail-on', 'none')
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
    assert json.loads(a.stdout) == json.loads(b.stdout)
    assert json.loads(a.stdout)['total_contracts'] == (2 if kind == 'clean' else 0)


@pytest.mark.until_cut
@pytest.mark.parametrize('kind', ['clean', 'empty', 'unsupported'])
def test_default_uri_resource_and_disclosed_empty_inventory_are_complete(project, monkeypatch, kind):
    if kind != 'clean':
        for file in project.iterdir():
            file.unlink()
    if kind == 'unsupported':
        (project/'source.lua').write_text('local value = 1\n', encoding='utf-8')
    monkeypatch.chdir(project)
    a = run('contracts', '--format', 'json', '--fail-on', 'none')
    b = run('contracts://', '--format', 'json', '--fail-on', 'none')
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
    equal_answers(json.loads(a.stdout), json.loads(b.stdout))
    assert json.loads(a.stdout)['total_contracts'] == (2 if kind == 'clean' else 0)


@pytest.mark.parametrize('transport', TRANSPORTS)
@pytest.mark.parametrize('kind', ['recovered', 'shared', 'native', 'allfailed'])
def test_required_producer_evidence_survives_fields_projection(project, monkeypatch, kind, transport):
    from reveal.adapters.ast import analysis, nav_surface_common
    if kind == 'recovered':
        (project/'broken.py').write_text('def broken(:\n', encoding='utf-8')
    else:
        def fail(*args, **kwargs):
            raise OSError('exact required producer failure')
        if kind in ('shared', 'allfailed'):
            monkeypatch.setattr(analysis, 'create_element_dict', fail)
        if kind in ('native', 'allfailed'):
            monkeypatch.setattr(nav_surface_common, 'get_tree', fail)
    argv = _target(transport)
    full = run(*argv, '--format', 'json', '--fail-on', 'none')
    assert full.returncode == 3, full.stderr
    answer = json.loads(full.stdout)
    assert answer['type'] == 'contracts'
    assert answer.get('recovered_files') if kind == 'recovered' else answer['meta']['errors']
    projected = run(*argv, '--format', 'json', '--fields', 'total_contracts', '--fail-on', 'none')
    assert projected.returncode == 3


@pytest.mark.parametrize('transport', TRANSPORTS)
@pytest.mark.parametrize('kind', ['raised', 'wrong', 'empty', 'bare', 'postwrong', 'postempty'])
def test_required_answer_failures_keep_identity(project, monkeypatch, kind, transport):
    from reveal.utils.results import ResultBuilder
    if kind.startswith('post'):
        monkeypatch.setattr(ContractsAdapter, 'post_process', staticmethod(
            lambda result, args: {} if kind == 'postempty' else ResultBuilder.create('wrong', 'proj')), raising=False)
    elif kind == 'raised':
        def fail(self, **kwargs):
            raise OSError('required contracts unavailable')
        monkeypatch.setattr(ContractsAdapter, 'get_structure', fail)
    else:
        payload = {} if kind == 'empty' else {'error': 'missing evidence'} if kind == 'bare' else ResultBuilder.create('wrong', 'proj')
        monkeypatch.setattr(ContractsAdapter, 'get_structure', lambda self, **kwargs: payload)
    result = run(*_target(transport), '--format', 'json', '--fail-on', 'none')
    assert result.returncode == 3, result.stderr
    assert json.loads(result.stdout)['type'] == 'contracts'


@pytest.mark.parametrize('sink', [['--output', 'json={}'], pytest.param(['--also-json', '{}'], marks=pytest.mark.until_cut)])
@pytest.mark.parametrize('spelling', TRANSPORTS)
def test_artifact_failure_preserves_json_primary(project, spelling, sink):
    argv = _target(spelling)
    sink = [word.format(project) for word in sink]
    result = run(*argv, *sink)
    assert result.returncode == 3 and 'artifact failed' in result.stderr
    result = run(*argv, '--format', 'json', *sink)
    assert result.returncode == 3
    answer = json.loads(result.stdout)
    assert answer['total_contracts'] == 2
    assert answer['meta']['output_errors'][0]['code'] == 'artifact_write_failed'
    assert result.stderr.count('Requested JSON artifact failed') == 1


def test_runtime_artifact_failure_keeps_parseable_primary(project, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError('runtime artifact failure')
    monkeypatch.setattr('reveal.utils.json_utils.write_also_json', fail)
    result = run('contracts', 'proj', '--format', 'json')
    assert result.returncode == 3
    assert json.loads(result.stdout)['meta']['output_errors'][0]['code'] == 'artifact_write_failed'


def test_renderer_failure_is_required_output(project, monkeypatch):
    from reveal.rendering.adapters.contracts import ContractsRenderer
    def fail(*args, **kwargs):
        raise OSError('requested text unavailable')
    monkeypatch.setattr(ContractsRenderer, 'render_structure', fail)
    result = run('contracts', 'proj')
    assert result.returncode == 3 and 'requested text unavailable' in result.stderr


@pytest.mark.parametrize('incomplete,artifact_failure,expected', [(False, False, 0), (True, False, 3), (False, True, 3)])
def test_closed_stdout_preserves_independent_failure(project, incomplete, artifact_failure, expected):
    if incomplete:
        (project/'broken.py').write_text('def broken(:\n', encoding='utf-8')
    argv = [sys.executable, '-m', 'reveal', 'contracts', 'proj']
    if artifact_failure:
        argv.extend(['--output', f'json={project}'])
    with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=os.environ.copy()) as process:
        process.stdout.close()
        code = process.wait(timeout=30)
        errors = process.stderr.read().decode('utf-8', errors='replace')
    assert code == expected, errors
    assert 'Traceback' not in errors


def test_legacy_stdin_batch_remains_outside_declared_policy(project, monkeypatch):
    from io import StringIO
    monkeypatch.setattr(sys, 'stdin', StringIO('contracts://proj\n'))
    result = run('--stdin', '--batch', '--format', 'json', '--fail-on', 'none')
    assert result.returncode == 2 and '--fail-on' in result.stderr


def test_exact_comparison_detects_dropped_diagnostic():
    with pytest.raises(AssertionError):
        equal_answers({'meta': {'errors': [{'message': 'retain'}]}}, {'meta': {'errors': []}})


@pytest.mark.parametrize('spelling', TRANSPORTS)
@pytest.mark.parametrize('position', ['before', 'after'])
def test_none_policy_supported_on_each_side_of_resolved_request(project, spelling, position):
    argv = _target(spelling)
    argv = ['--fail-on', 'none', *argv] if position == 'before' else [*argv, '--fail-on', 'none']
    result = run(*argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['total_contracts'] == 2


@pytest.mark.parametrize('transport', TRANSPORTS)
def test_missing_resource_is_structured_usage_in_both_forms(project, transport):
    result = run(*_target(transport, 'absent'), '--format', 'json')
    assert result.returncode == 2, result.stderr
    answer = json.loads(result.stdout)
    assert answer['type'] == 'contracts' and 'absent' in answer['error']


def test_stdin_command_line_reports_partial_input_like_the_request(project, monkeypatch):
    """A recovered parse is partial input: the command line read from stdin exits 3, as the direct request does;
    ``--batch`` aggregates URI lines only, so a command line is run without it."""
    from io import StringIO
    (project/'broken.py').write_text('def broken(:\n', encoding='utf-8')
    direct = run('contracts', 'proj', '--format', 'json')
    assert direct.returncode == 3
    monkeypatch.setattr(sys, 'stdin', StringIO('contracts proj\n'))
    result = run('--stdin', '--format', 'json')
    assert result.returncode == 3
    assert json.loads(result.stdout)['recovered_files'] == json.loads(direct.stdout)['recovered_files']


@pytest.mark.until_cut
def test_stdin_batch_reports_partial_input_like_the_request(project, monkeypatch):
    """A recovered parse is partial input: the batch entry says so and the batch exits 3, as the
    direct request does (COMMAND_MODEL 'Transports', BACK-2325; was legacy 'success', exit 0)."""
    from io import StringIO
    (project/'broken.py').write_text('def broken(:\n', encoding='utf-8')
    assert run('contracts://proj', '--format', 'json').returncode == 3
    monkeypatch.setattr(sys, 'stdin', StringIO('contracts://proj\n'))
    result = run('--stdin', '--batch', '--format', 'json')
    assert result.returncode == 3
    entry, = json.loads(result.stdout)['results']
    assert entry['status'] == 'incomplete' and entry['exit_code'] == 3
    assert entry['data']['recovered_files']


@pytest.mark.parametrize('transport', TRANSPORTS)
def test_harmless_warning_does_not_make_completed_scan_fail(project, monkeypatch, transport):
    original = ContractsAdapter.get_structure
    def observed(self, **kwargs):
        result = original(self, **kwargs)
        result['meta']['warnings'].append({'type': 'informational', 'message': 'harmless observation'})
        return result
    monkeypatch.setattr(ContractsAdapter, 'get_structure', observed)
    result = run(*_target(transport), '--format', 'json', '--fail-on', 'none')
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    # the URI request's own note rides beside it (BACK-2716); the subcommand says none
    assert sum(map(is_request_note, answer['meta']['warnings'])) == (transport == 'uri')
    assert without_request_notes(answer)['meta']['warnings'][-1]['message'] == 'harmless observation'


@pytest.mark.parametrize('transport', TRANSPORTS)
def test_inaccessible_contracts_resource_is_canonical_analysis_failure(project, monkeypatch, transport):
    from pathlib import Path
    stat = Path.stat
    def inaccessible(self, *args, **kwargs):
        if str(self) in ('proj', str(project)):
            raise PermissionError('injected contracts access failure')
        return stat(self, *args, **kwargs)
    monkeypatch.setattr(Path, 'stat', inaccessible)
    result = run(*_target(transport), '--format', 'json')
    assert result.returncode == 3, result.stderr
    answer = json.loads(result.stdout)
    assert answer['type'] == 'contracts'
    assert answer['meta']['errors'][0]['code'] == 'analysis'
    assert 'injected contracts access failure' in answer['error']


@pytest.mark.parametrize('provenance', [False, True])
def test_flat_single_language_answer_and_arrays(project, provenance):
    (project/'contract.go').unlink()
    flags = ['--provenance'] if provenance else []
    argv = ['contracts', 'proj', '--format', 'json', *flags]
    result = run(*argv)
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    assert 'by_language' not in answer
    assert [row['name'] for row in answer['abcs'][0]['implementations']] == [f'Impl{i}' for i in range(8)]
    if provenance:
        assert answer['execution']['command'] == ' '.join(['reveal', *argv])


@pytest.mark.until_cut
@pytest.mark.parametrize('provenance', [False, True])
def test_flat_single_language_exact_parity_and_arrays(project, provenance):
    (project/'contract.go').unlink()
    flags = ['--provenance'] if provenance else []
    left_argv = ['contracts', 'proj', '--format', 'json', *flags]
    right_argv = ['contracts://proj', '--format', 'json', *flags]
    a, b = run(*left_argv), run(*right_argv)
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
    left, right = json.loads(a.stdout), json.loads(b.stdout)
    assert 'by_language' not in left and 'by_language' not in right
    assert len(left['abcs'][0]['implementations']) == 8
    if provenance:
        assert left['execution']['command'] == ' '.join(['reveal', *left_argv])
        assert right['execution']['command'] == ' '.join(['reveal', *right_argv])
    equal_answers(left, right)
