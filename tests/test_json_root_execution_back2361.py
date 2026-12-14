"""JSON roots and ordinary queries use owner facts; introspection stays legacy."""
import builtins
import io
import json
import os
from pathlib import Path, PureWindowsPath

import pytest

from conftest import _run_reveal_direct as run
from reveal import api
from reveal.adapters.json import JsonAdapter
from reveal.cli.defaults import _default_args
from reveal.errors import PathNotFoundError, RequestValidationError
from reveal.cli.routing.uri import _uri_execution_facts, resolve_uri
from reveal.utils.results import AnalysisCompleteness, FailureCause

pytestmark = pytest.mark.component


@pytest.fixture
def files(tmp_path):
    for name, text in {
        'good.json': '[{"name":"alpha","score":2},{"name":"beta","score":1}]\n',
        'empty.json': '[]\n', 'null.json': 'null\n', 'bad.json': '{"items":[1,}\n',
        'object.json': '{"items":[1,2],"scalar":7}\n',
    }.items():
        (tmp_path / name).write_text(text, encoding='utf-8')
    return tmp_path


def uri(path):
    return 'json://' + path.as_posix()


@pytest.mark.parametrize('name,code,state,cause', [
    ('good.json', 0, AnalysisCompleteness.COMPLETE, None),
    ('empty.json', 0, AnalysisCompleteness.COMPLETE, None),
    ('null.json', 0, AnalysisCompleteness.COMPLETE, None),
    ('bad.json', 3, AnalysisCompleteness.FAILED, FailureCause.ANALYSIS),
    ('missing.json', 2, AnalysisCompleteness.NOT_STARTED, FailureCause.INVALID_REQUEST),
    ('.', 2, AnalysisCompleteness.NOT_STARTED, FailureCause.INVALID_REQUEST),
], ids=['healthy', 'empty', 'null', 'parse-loss', 'missing', 'directory'])
def test_actual_root_answer_identity_exit_and_owner_facts(files, name, code, state, cause):
    target = files / name
    result = run(uri(target), '--format', 'json')
    answer = json.loads(result.stdout)
    assert result.returncode == code, result.stderr
    assert answer['type'] == 'json_value'
    resolved = resolve_uri(uri(target), _default_args(format='json'))
    assert resolved.execution_facts is not None
    assert resolved.execution_facts.completeness is state
    assert resolved.execution_facts.failures == (frozenset({cause}) if cause else frozenset())
    if name == 'good.json':
        assert answer['value'] == [{'name': 'alpha', 'score': 2}, {'name': 'beta', 'score': 1}]
    elif name in ('empty.json', 'null.json'):
        assert answer['value'] == ([] if name == 'empty.json' else None)
    else:
        assert answer['error'] and result.stderr.count('Error (json://)') == 1


def test_bare_root_is_directory_misuse_not_source_failure(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = run('json://', '--format', 'json')
    answer = json.loads(result.stdout)
    assert result.returncode == 2 and answer['type'] == 'json_value'
    assert 'needs a JSON file, not a directory' in answer['error']


def test_actual_required_open_loss_repairs_and_keeps_sibling_and_api(files, monkeypatch):
    source = files / 'good.json'
    sibling_request = (uri(files / 'object.json'), '--view', 'keys', '--format', 'json')
    sibling = run(*sibling_request)
    assert sibling.returncode == 0 and json.loads(sibling.stdout)['type'] == 'json_keys'
    clean = api.query(uri(source))
    original = builtins.open
    reached = []

    def denied(file, *args, **kwargs):
        if isinstance(file, (str, os.PathLike)) and Path(file) == source:
            reached.append(file)
            raise PermissionError(13, 'JSON_ROOT_REQUIRED_READ_DENIED', source.as_posix())
        return original(file, *args, **kwargs)

    with monkeypatch.context() as context:
        context.setattr(builtins, 'open', denied)
        failed = run(uri(source), '--format', 'json')
        answer = json.loads(failed.stdout)
        assert reached
        assert failed.returncode == 3 and answer['type'] == 'json_value'
        assert 'JSON_ROOT_REQUIRED_READ_DENIED' in answer['error']
        with pytest.raises(PermissionError, match='JSON_ROOT_REQUIRED_READ_DENIED'):
            api.query(uri(source))
        other = run(*sibling_request)
        assert (other.returncode, other.stdout, other.stderr) == (sibling.returncode, sibling.stdout, sibling.stderr)
    assert api.query(uri(source)) == clean
    source.write_text('[{"name":"fresh","score":3}]\n', encoding='utf-8')
    assert api.query(uri(source))['value'] == [{'name': 'fresh', 'score': 3}]
    assert json.loads(run(uri(source), '--format', 'json').stdout)['value'][0]['name'] == 'fresh'


def test_api_exceptions_and_canonical_errors(files):
    with pytest.raises(FileNotFoundError, match='Path not found: ') as missing:  # the CLI's refusal (BACK-2788)
        api.query(uri(files / 'missing.json'))
    assert isinstance(missing.value, PathNotFoundError)
    with pytest.raises(ValueError, match='not valid JSON'):
        api.query(uri(files / 'bad.json'))
    with pytest.raises(ValueError, match='needs a JSON file'):
        api.query(uri(files))
    with pytest.raises(ValueError, match='non-negative'):
        api.query(uri(files / 'good.json') + '?limit=-1')
    with pytest.raises(RequestValidationError, match='Key not found: absent'):  # the CLI's exit 2 (BACK-2788)
        api.query(uri(files / 'object.json') + '/absent')


@pytest.mark.parametrize('suffix,code,result_type', [
    ('?limit=-1', 2, 'json_value'), ('/absent', 2, 'json_value'),
    ('/items[0:1]', 0, 'json_value'), ('?', 0, 'json_value'),
])
def test_ordinary_and_inspection_queries_qualify(files, suffix, code, result_type):
    result = run(uri(files / 'object.json') + suffix, '--format', 'json')
    assert result.returncode == code
    assert json.loads(result.stdout)['type'] == result_type
    facts = resolve_uri(uri(files / 'object.json') + suffix, _default_args(format='json')).execution_facts
    assert facts is not None


@pytest.mark.parametrize('flags,result_type', [
    (('--limit', '1'), 'json_value'), (('--view', 'keys'), 'json_keys'),
])
def test_ordinary_and_inspection_flags_qualify(files, flags, result_type):
    result = run(uri(files / 'object.json'), *flags, '--format', 'json')
    assert result.returncode == 0
    assert json.loads(result.stdout)['type'] == result_type


@pytest.mark.until_cut
@pytest.mark.parametrize('suffix,result_type', [('?limit=1', 'json_value'), ('?keys', 'json_keys')])
def test_ordinary_and_inspection_query_strings_qualify(files, suffix, result_type):
    result = run(uri(files / 'object.json') + suffix, '--format', 'json')
    assert result.returncode == 0
    assert json.loads(result.stdout)['type'] == result_type
    facts = resolve_uri(uri(files / 'object.json') + suffix, _default_args(format='json')).execution_facts
    assert facts is not None


def test_queries_keep_source_before_control_validation(files):
    result = run(uri(files / 'bad.json') + '?limit=-1', '--format', 'json')
    assert result.returncode == 3
    assert 'not valid JSON' in json.loads(result.stdout)['error']
    assert 'non-negative' not in result.stderr


def test_missing_legacy_resource_has_only_the_accepted_diagnostic_delta(files):
    result = run(uri(files / 'missing.json'), '--view', 'keys', '--format', 'json')
    answer = json.loads(result.stdout)
    assert result.returncode == 2 and answer['type'] == 'json_keys'  # selected view identity survives a missing path
    assert answer['error'] == 'Path not found: ' + (files / 'missing.json').as_posix()
    assert answer['meta']['errors'][0]['code'] == 'invalid_request'


def test_admission_uses_resource_syntax_before_any_content_load(files, monkeypatch):
    from reveal.adapters.json import adapter as owner

    def unexpected(*args, **kwargs):
        pytest.fail('admission attempted to load source content')

    monkeypatch.setattr(owner, 'load_json', unexpected)
    args = _default_args()
    assert callable(_uri_execution_facts(JsonAdapter, (files / 'missing.json').as_posix(), None, args))
    for resource in ('missing.json?keys', 'missing.json?schema', 'missing.json?gron&data-only'):
        assert callable(_uri_execution_facts(JsonAdapter, resource, None, args))
    for resource in ('missing.json?limit=-1', 'missing.json/a', 'missing.json/[0:1]', 'missing.json?'):
        assert callable(_uri_execution_facts(JsonAdapter, resource, None, args))
    for flag in ('stdin', 'batch', 'check'):
        assert _uri_execution_facts(JsonAdapter, 'missing.json', None, _default_args(**{flag: True})) is None
    assert _uri_execution_facts(JsonAdapter, 'missing.json', 'scalar', args) is None


def test_element_remains_legacy_and_stdin_batches_exit_like_the_request(files, monkeypatch):
    from reveal.adapters.json.renderer import JsonRenderer
    from reveal.cli.routing.uri import resolve_adapter
    element = resolve_adapter(JsonAdapter, JsonRenderer, 'json',
                              (files / 'object.json').as_posix(), 'scalar', _default_args())
    # The JSON renderer has no element route: the element is refused, not dropped (BACK-2522).
    assert element.result['meta']['errors'][0]['code'] == 'invalid_request'
    assert "json://<file>[/key]" in element.result["error"]  # the schema syntax line (BACK-2713)
    # api.query's element is the CLI's positional element: refused the same way; the URI names it (BACK-2687).
    with pytest.raises(RequestValidationError, match=r"json:// takes no positional element \('scalar'\)"):
        api.query(uri(files / 'object.json'), 'scalar')
    assert api.query(uri(files / 'object.json') + '/scalar')['value'] == 7
    # Both batch forms exit as the direct request does, a source failure (COMMAND_MODEL 'Transports', BACK-2325).
    for options, code in ((['--stdin'], 3), (['--stdin', '--batch'], 3)):
        with monkeypatch.context() as context:
            context.setattr('sys.stdin', io.StringIO(uri(files / 'bad.json') + '\n'))
            failed = run(*options, '--format', 'json')
        assert failed.returncode == code
        assert 'not valid JSON' in failed.stdout + failed.stderr


def test_requested_output_failure_preserves_json_primary(files):
    failed = run(uri(files / 'good.json'), '--output', 'json=' + files.as_posix())
    assert failed.returncode == 3 and 'Requested JSON artifact failed' in failed.stderr
    assert 'alpha' in failed.stdout
    primary = run(uri(files / 'good.json'), '--format', 'json', '--output', 'json=' + files.as_posix())
    assert primary.returncode == 3
    answer = json.loads(primary.stdout)
    assert answer['type'] == 'json_value'
    assert 'alpha' in primary.stdout
    assert answer['meta']['output_errors'][0]['code'] == 'artifact_write_failed'
    assert primary.stderr.count('Requested JSON artifact failed') == 1


def test_resource_resolver_serializes_the_file_before_legacy_missing_diagnostic(monkeypatch):
    from reveal.adapters.json import adapter as owner
    monkeypatch.setattr(owner, 'split_path', lambda resource: (
        PureWindowsPath(r'C:\project\missing.json'), '/key'))
    assert JsonAdapter.resource_path(r'C:\project\missing.json/key') == 'C:/project/missing.json'


def test_navigation_constructor_error_reports_the_underlying_file(files):
    request = uri(files / 'object.json') + '/items?limit=-1'
    result = run(request, '--format', 'json')
    answer = json.loads(result.stdout)
    assert result.returncode == 2 and answer['type'] == 'json_value'
    assert answer['source'] == (files / 'object.json').as_posix()
    assert answer['source_type'] == 'file'
    assert answer['error'] == "limit must be a non-negative integer: '-1'"
    assert answer['meta']['errors'][0]['code'] == 'invalid_request'
