"""JSON request errors keep operation identity and use owner execution facts."""
import builtins
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run
from reveal import api
from reveal.adapters.json import JsonAdapter
from reveal.cli.defaults import _default_args
from reveal.cli.routing.uri import resolve_uri
from reveal.errors import RequestValidationError
from reveal.utils.results import FailureCause

pytestmark = pytest.mark.component


@pytest.fixture
def source(tmp_path):
    path = tmp_path / 'data.json'
    path.write_text('{"items":[{"n":2},{"n":1}],"scalar":7}', encoding='utf-8')
    return path


def uri(path, suffix=''):
    return 'json://' + path.as_posix() + suffix


def _assert_invalid_request(response):
    assert response.returncode == 2, (response.stdout, response.stderr)
    answer = json.loads(response.stdout)
    assert answer['type'] == 'json_value' and answer['error']
    assert response.stderr.count('Error (json://)') == 1
    assert 'Traceback' not in response.stderr
    return answer


@pytest.mark.parametrize('suffix', ['/absent', '/items[99]', '/scalar/child', '/items[-:]'])
def test_invalid_request_is_two_with_canonical_identity(source, suffix):
    _assert_invalid_request(run(uri(source, suffix), '--format', 'json'))
    resolved = resolve_uri(uri(source, suffix), _default_args())
    assert resolved.execution_facts.failures == frozenset({FailureCause.INVALID_REQUEST})
    assert resolved.public_diagnostic


@pytest.mark.parametrize('selector,flags', [
    ('', ['--where', 'unknown']), ('', ['--limit', '-1']), ('', ['--offset', 'bad']), ('/items', ['--where', 'n~=[']),
])
def test_invalid_flag_request_is_two_with_canonical_identity(source, selector, flags):
    answer = _assert_invalid_request(run(uri(source, selector), *flags, '--format', 'json'))
    assert answer['meta']['errors'][0]['code'] == 'invalid_request'


@pytest.mark.until_cut
@pytest.mark.parametrize('suffix', ['?unknown', '?limit=-1', '?offset=bad', '/items?n~=['])
def test_invalid_query_string_is_two_with_canonical_identity(source, suffix):
    _assert_invalid_request(run(uri(source, suffix), '--format', 'json'))
    resolved = resolve_uri(uri(source, suffix), _default_args())
    assert resolved.execution_facts.failures == frozenset({FailureCause.INVALID_REQUEST})
    assert resolved.public_diagnostic


def test_python_api_raises_canonical_errors_and_typed_validation(source):
    from failed_answers import refused_query
    for suffix in ('/absent', '/items[99]'):
        result = refused_query(uri(source, suffix))  # the CLI's exit 2: the API raises its message (BACK-2788)
        assert result['type'] == 'json_value' and result['error']
        assert result['meta']['errors'][0]['code'] == 'invalid_request'
    for selector, keywords in (('', {'limit': -1}), ('', {'offset': 'bad'}), ('/items', {'where': 'n~=['}),
                               ('/items[-:]', {})):
        with pytest.raises(RequestValidationError):
            api.query(uri(source, selector), **keywords)
    with pytest.raises(RequestValidationError, match='Unknown query: unknown'):
        api.query(uri(source), where='unknown')


@pytest.mark.until_cut
def test_python_api_refuses_invalid_query_strings(source):
    from failed_answers import refused_query
    result = refused_query(uri(source, '?unknown'))
    assert result['meta']['errors'][0]['code'] == 'invalid_request'
    for suffix in ('?limit=-1', '?offset=bad', '/items?n~=['):
        with pytest.raises(RequestValidationError):
            api.query(uri(source, suffix))


def _assert_source_failure_precedes(source, request, flags=(), keywords=None):
    source.write_text('{PRIVATE_SOURCE_PARSE', encoding='utf-8')
    response = run(request, *flags, '--format', 'json')
    assert response.returncode == 3
    answer = json.loads(response.stdout)
    assert answer['type'] == 'json_value' and 'not valid JSON' in answer['error']
    assert 'non-negative' not in response.stderr
    with pytest.raises(ValueError) as raised:
        api.query(request, **(keywords or {}))
    assert not isinstance(raised.value, RequestValidationError)


@pytest.mark.parametrize('selector,flags,keywords', [
    ('/absent', [], {}), ('', ['--limit', '-1'], {'limit': -1}),
    ('/items', ['--sort', 'n', '--limit', '1'], {'sort': 'n', 'limit': 1}),
])
def test_required_source_failure_precedes_controls_and_navigation(source, selector, flags, keywords):
    _assert_source_failure_precedes(source, uri(source, selector), flags, keywords)


@pytest.mark.until_cut
@pytest.mark.parametrize('suffix', ['?limit=-1', '/items?sort=n&limit=1'])
def test_required_source_failure_precedes_query_string_controls(source, suffix):
    _assert_source_failure_precedes(source, uri(source, suffix))


def test_selector_validation_precedes_content_and_preflight_only_resolves_file(source):
    assert JsonAdapter.resource_path(str(source) + '/items[-:]') == source.as_posix()
    source.write_text('{INVALID', encoding='utf-8')
    response = run(uri(source, '/items[-:]'), '--format', 'json')
    assert response.returncode == 2 and 'slice' in json.loads(response.stdout)['error'].lower()
    assert 'not valid JSON' not in response.stderr
    # Inspection uses the same selector validation and usage exit.
    inspected = run(uri(source, '/items[-:]'), '--view', 'keys', '--format', 'json')
    assert inspected.returncode == 2 and 'Traceback' not in inspected.stderr
    assert 'slice' in json.loads(inspected.stdout)['error'].lower()


@pytest.mark.until_cut
def test_query_string_inspection_uses_the_same_selector_validation(source):
    source.write_text('{INVALID', encoding='utf-8')
    legacy = run(uri(source, '/items[-:]?keys'), '--format', 'json')
    assert legacy.returncode == 2 and 'Traceback' not in legacy.stderr
    assert 'slice' in json.loads(legacy.stdout)['error'].lower()


def _assert_read_loss_repair_and_fresh_calls(source, monkeypatch, request, flags=(), keywords=None):
    original = builtins.open
    reached = []

    def denied(file, *args, **kwargs):
        if isinstance(file, (str, Path)) and Path(file) == source:
            reached.append(file)
            raise PermissionError(13, 'PUBLIC_QUERY_READ_DENIED', str(file))
        return original(file, *args, **kwargs)

    with monkeypatch.context() as context:
        context.setattr(builtins, 'open', denied)
        response = run(request, *flags, '--format', 'json')
        assert reached and response.returncode == 3
        assert 'PUBLIC_QUERY_READ_DENIED' in response.stdout + response.stderr
    good = run(request, *flags, '--format', 'json')
    answer = json.loads(good.stdout)
    assert good.returncode == 0 and answer['value'] == [{'n': 1}]
    assert answer['total_matches'] == 2 and answer['displayed_results'] == 1
    assert answer['meta']['warnings'][0]['type'] == 'truncated'
    source.write_text('{"items":[{"n":9}]}', encoding='utf-8')
    assert api.query(request, **(keywords or {}))['value'] == [{'n': 9}]
    source.unlink()
    assert run(request, *flags, '--format', 'json').returncode == 2


def test_read_loss_repair_and_fresh_calls(source, monkeypatch):
    _assert_read_loss_repair_and_fresh_calls(source, monkeypatch, uri(source, '/items'),
                                             ['--sort', 'n', '--limit', '1'], {'sort': 'n', 'limit': 1})


@pytest.mark.until_cut
def test_query_string_read_loss_repair_and_fresh_calls(source, monkeypatch):
    _assert_read_loss_repair_and_fresh_calls(source, monkeypatch, uri(source, '/items?sort=n&limit=1'))


def _assert_complete(source, value, uncapped, no_match):
    source.write_text(json.dumps(value), encoding='utf-8')
    response = run(*uncapped, '--format', 'json')
    assert response.returncode == 0 and json.loads(response.stdout)['value'] == value
    source.write_text('[{"n":1}]', encoding='utf-8')
    response = run(*no_match, '--format', 'json')
    assert response.returncode == 0 and json.loads(response.stdout)['value'] == []


@pytest.mark.parametrize('value', [[], {}, None, 7])
def test_empty_null_scalar_and_no_match_are_complete(source, value):
    _assert_complete(source, value, [uri(source), '--limit', '0'], [uri(source), '--where', 'n=2'])


@pytest.mark.until_cut
@pytest.mark.parametrize('value', [[], {}, None, 7])
def test_empty_and_no_match_query_strings_are_complete(source, value):
    _assert_complete(source, value, [uri(source, '?limit=0')], [uri(source, '?n=2')])


@pytest.mark.parametrize('forgery', ['malformed', 'postprocess', 'postprocess_inplace', 'prior_failure'])
def test_repair_and_postprocessing_cannot_manufacture_request_rejection(source, monkeypatch, forgery):
    def rejection():
        return {'type': 'json_value', 'source': source.as_posix(), 'source_type': 'file',
                'contract_version': '1.1', 'error': 'FORGED_REQUEST',
                'meta': {'errors': [{'code': 'invalid_request', 'message': 'FORGED_REQUEST'}]}}

    if forgery == 'malformed':
        result = rejection()
        result['scope'] = []
        monkeypatch.setattr(JsonAdapter, 'get_structure', lambda self, **kw: result)
    else:
        if forgery == 'prior_failure':
            failed = rejection()
            failed['meta'] = {'errors': [{'code': 'analysis_failed', 'message': 'PRIVATE_ANALYSIS'}]}
            monkeypatch.setattr(JsonAdapter, 'get_structure', lambda self, **kw: failed)
        def processed(self, result, args):
            forged = rejection()
            if forgery == 'postprocess_inplace':
                result.clear()
                result.update(forged)
                return result
            return forged
        monkeypatch.setattr(JsonAdapter, 'post_process', processed)
    response = run(uri(source, '/items'), '--format', 'json')
    assert response.returncode == 3
    answer = json.loads(response.stdout)
    assert any(e['code'] == 'invalid_adapter_answer' for e in answer['meta']['errors'])
    assert resolve_uri(uri(source, '/items'), _default_args()).public_diagnostic is None


def test_missing_required_value_is_not_an_empty_success(source, monkeypatch):
    original = JsonAdapter.get_structure

    def missing(self, **kwargs):
        result = original(self, **kwargs)
        result.pop('value')
        return result

    monkeypatch.setattr(JsonAdapter, 'get_structure', missing)
    response = run(uri(source, '/items'), '--format', 'json')
    assert response.returncode == 3
    assert any(e['code'] == 'invalid_adapter_answer'
               for e in json.loads(response.stdout)['meta']['errors'])


def test_qualified_introspection_and_ordinary_warnings_keep_meaning(source):
    for flags, result_type in [(['keys'], 'json_keys'), (['schema'], 'json_schema'), (['flatten'], 'json_flatten'),
                               (['type'], 'json_type'), (['length'], 'json_length'),
                               (['flatten', '--detail', 'raw'], 'json_flatten')]:
        response = run(uri(source), '--view', *flags, '--format', 'json')
        assert response.returncode == 0, response.stderr
        assert json.loads(response.stdout)['type'] == result_type
    # An array control the selected view does not read is refused, not dropped (BACK-2656).
    response = run(uri(source), '--view', 'keys', '--limit', '1', '--format', 'json')
    assert response.returncode == 2 and "control 'limit' is not read by this answer" in response.stderr
    response = run(uri(source, '/items'), '--where', 'missing=1', '--format', 'json')
    answer = json.loads(response.stdout)
    assert response.returncode == 0 and answer['value'] == []
    assert answer['meta']['warnings'][0]['type'] == 'unknown_filter_field'


@pytest.mark.until_cut
def test_query_string_introspection_and_ordinary_warnings_keep_meaning(source):
    for suffix, result_type in [('?keys', 'json_keys'), ('?schema', 'json_schema'),
                                ('?flatten', 'json_flatten'), ('?type', 'json_type'),
                                ('?length', 'json_length'), ('?gron&data-only', None)]:
        response = run(uri(source, suffix), '--format', 'json')
        assert response.returncode == 0
        answer = json.loads(response.stdout)
        assert isinstance(answer, list) if result_type is None else answer['type'] == result_type
        assert resolve_uri(uri(source, suffix), _default_args()).execution_facts is not None
    # An array control the legacy selector's answer does not read is refused, not dropped (BACK-2656).
    response = run(uri(source, '?keys&limit=1'), '--format', 'json')
    assert response.returncode == 2 and "control 'limit' is not read by this answer" in response.stderr
    response = run(uri(source, '/items?missing=1'), '--format', 'json')
    answer = json.loads(response.stdout)
    assert response.returncode == 0 and answer['value'] == []
    assert answer['meta']['warnings'][0]['type'] == 'unknown_filter_field'


def test_projection_cannot_drop_failure_and_requested_output_failure_wins(source, tmp_path):
    response = run(uri(source, '/absent'), '--fields', 'type', '--format', 'json')
    assert response.returncode == 2
    assert json.loads(response.stdout)['type'] == 'json_value'
    response = run(uri(source, '/items'), '--output', 'json=' + tmp_path.as_posix())
    assert response.returncode == 3 and 'Requested JSON artifact failed' in response.stderr
