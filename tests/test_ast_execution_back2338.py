"""Qualified AST queries preserve owner evidence through the existing answer."""

import json
import subprocess
import sys

import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.adapters.ast.adapter import AstAdapter
from reveal.adapters.ast.analysis import StructureList
from reveal.errors import NotApplicableError


@pytest.fixture
def root(tmp_path):
    (tmp_path / 'app.py').write_text(
        'def alpha():\n    return 1\n\ndef beta():\n    return 2\n', encoding='utf-8')
    return tmp_path


def run(root, *flags):
    return _run_reveal_direct('ast', root, *flags)


@pytest.mark.parametrize('query', ['name~=[', 'decorator~=(', 'name!~(', 'name~=' + 'a' * 300])
@pytest.mark.parametrize('output', ['text', 'json'])
def test_invalid_query_is_usage_with_useful_diagnostic(root, query, output):
    result = run(root, '--where', query, '--format', output)
    assert result.returncode == 2
    assert 'regex' in result.stderr.lower() or 'regular expression' in result.stderr.lower()
    if output == 'json':
        answer = json.loads(result.stdout)
        assert answer['error']
        assert answer['meta']['errors'][0]['code'] == 'invalid_request'
    else:
        assert 'Results:' not in result.stdout


def test_real_cli_invalid_query_and_declared_sibling_agree(root):
    for noun, flags in [('ast', ['--where', 'name~=[']), ('imports', ['--lazy', 'bogus'])]:
        result = subprocess.run(
            [sys.executable, '-m', 'reveal', noun, str(root), *flags, '--format', 'json'],
            capture_output=True, text=True, encoding='utf-8', timeout=30)
        assert result.returncode == 2
        assert json.loads(result.stdout)['error']
        assert 'Traceback' not in result.stderr


def test_python_api_keeps_validation_exception(root):
    with pytest.raises(ValueError, match='Invalid regular expression'):
        api.query('ast', str(root), where='name~=[')


def _query_uri(root, query):
    return _run_reveal_direct(f'ast://{root}?{query}', '--format', 'json')


@pytest.mark.until_cut
@pytest.mark.parametrize('query', ['name~=[', 'decorator~=(', 'name!~(', 'name~=' + 'a' * 300,
                                   'show=dict-heatmap&name~=[', 'show=dict-schemas&name~=['])
def test_invalid_query_string_is_usage_with_useful_diagnostic(root, query):
    result = _query_uri(root, query)
    assert result.returncode == 2
    assert 'regex' in result.stderr.lower() or 'regular expression' in result.stderr.lower()
    assert json.loads(result.stdout)['meta']['errors'][0]['code'] == 'invalid_request'


@pytest.mark.until_cut
@pytest.mark.parametrize('query', ['name=absent', 'name=a*&limit=1', 'typo_key=unused', 'show=dict-heatmap',
                                   'show=dict-schemas'])
def test_completed_query_strings_stay_successful(root, query):
    result = _query_uri(root, query)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['results'] is not None


@pytest.mark.parametrize('options', [[], ['--fields', 'results'], ['--limit', '0']])
def test_required_parse_loss_survives_projection(root, options):
    (root / 'broken.py').write_text('def broken(:\n', encoding='utf-8')
    result = run(root, '--format', 'json', *options)
    assert result.returncode == 3
    answer = json.loads(result.stdout)
    assert answer['results']


@pytest.mark.parametrize('error', [ValueError('ANALYSIS_VALUE_ERROR'), RuntimeError('ANALYSIS_FAILURE')])
def test_runtime_error_is_required_failure_not_usage(root, monkeypatch, error):
    def fail(self, **kwargs):
        raise error
    monkeypatch.setattr(AstAdapter, 'get_structure', fail)
    result = run(root, '--format', 'json')
    assert result.returncode == 3
    assert json.loads(result.stdout)['error'] == str(error)


def test_ordinary_missing_resource_is_usage(root):
    result = run(root / 'absent', '--format', 'json')
    assert result.returncode == 2
    assert 'Path not found' in json.loads(result.stdout)['error']


# reveal_type=missing left this list: a complete search with no occurrence exits 2 (plan rule 9, BACK-2613 Q6;
# tests/test_ast_type_execution_back2342.py).
@pytest.mark.parametrize('flags', [
    ['--where', 'name=absent'], ['--where', 'name=a*', '--limit', '1'], ['--where', 'typo_key=unused'],
    ['--view', 'dict-heatmap'], ['--view', 'dict-schemas']])
def test_completed_empty_cut_warning_and_legacy_modes_stay_successful(root, flags):
    result = run(root, *flags, '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['results'] is not None


def test_required_loss_from_owner_is_not_any_meta_error(root, monkeypatch):
    original = AstAdapter._collect_structures
    def partial(self):
        structures = original(self)
        assert isinstance(structures, StructureList)
        structures.skipped.append(('lost.py', 'PermissionError: unreadable'))
        return structures
    monkeypatch.setattr(AstAdapter, '_collect_structures', partial)
    result = run(root, '--format', 'json')
    assert result.returncode == 3
    assert json.loads(result.stdout)['results']


def test_decline_stays_nonerror(root, monkeypatch):
    def decline(self, **kwargs):
        raise NotApplicableError('not relevant')
    monkeypatch.setattr(AstAdapter, 'get_structure', decline)
    result = run(root, '--format', 'json')
    assert result.returncode == 0
    assert json.loads(result.stdout)['applicable'] is False


@pytest.mark.until_cut
def test_legacy_sibling_failure_keeps_legacy_exit(root):
    result = _run_reveal_direct(f'stats://{root / "absent"}', '--format', 'json')
    assert result.returncode == 1
    assert json.loads(result.stdout)['error']


def test_requested_artifact_failure_still_outranks_complete_analysis(root):
    result = run(root, '--output', f'json={root}')
    assert result.returncode == 3
    assert 'alpha' in result.stdout
    assert 'Error' in result.stderr


@pytest.mark.parametrize('query,qualified', [
    ('show=dict-heatmap', True), ('show=dict-schemas', True), ('reveal_type=x', True),
    ('reveal_type%3Dx', True), (' show=dict-heatmap ', True),
])
def test_mode_selector_matches_actual_constructor_semantics(root, query, qualified):
    adapter = AstAdapter(str(root), query)
    expected_type = ('ast_' + adapter.show_mode.replace('-', '_')
                     if adapter.show_mode in ('dict-heatmap', 'dict-schemas')
                     else 'ast_reveal_type' if adapter.reveal_type_var else 'ast_query')
    assert AstAdapter.uri_result_type(f'{root}?{query}') == expected_type
    assert (AstAdapter.uri_execution_facts(f'{root}?{query}') is not None) is qualified


@pytest.mark.parametrize('query', ['show=&reveal_type=', 'show&reveal_type', 'show=dict%2Dheatmap',
                                   'show=dict-schemas&reveal_type=x'])
def test_an_invalid_mode_is_refused_when_it_binds(root, query):
    """BACK-2613: a view outside its choices (empty, an undecoded spelling), a bare valueless view or variable, and two
    answer selections are invalid requests when they bind; they used to answer the default listing."""
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError):
        AstAdapter(str(root), query)


@pytest.mark.parametrize('query', ['show=dict-heatmap&show=functions', 'show=functions&show=dict-heatmap',
                                   'reveal_type=x&reveal_type=', 'reveal_type=&reveal_type=x'])
def test_a_mode_given_twice_with_different_values_is_an_invalid_request(root, query):
    """BACK-2654 rule 1: a setting given twice with different values is rejected when it binds (it was last-wins);
    the pre-construction selector only names the failed answer's type."""
    with pytest.raises(ValueError, match='given twice with different values'):
        AstAdapter(str(root), query)


def test_metadata_error_alone_is_not_required_loss(root, monkeypatch):
    original = AstAdapter.get_structure
    def answer(self, **kwargs):
        result = original(self, **kwargs)
        result['meta']['errors'].append({'code': 'optional_detail', 'message': 'optional evidence unavailable'})
        return result
    monkeypatch.setattr(AstAdapter, 'get_structure', answer)
    result = run(root, '--format', 'json')
    assert result.returncode == 0
    assert json.loads(result.stdout)['meta']['errors']


def test_returned_required_failure_survives_field_projection(root, monkeypatch):
    original = AstAdapter.get_structure
    def failed(self, **kwargs):
        result = original(self, **kwargs)
        result['error'] = 'required analysis failed'
        return result
    monkeypatch.setattr(AstAdapter, 'get_structure', failed)
    result = run(root, '--format', 'json', '--fields', 'results')
    assert result.returncode == 3
    assert json.loads(result.stdout)['results']


def test_renderer_failure_is_requested_output_failure(root, monkeypatch):
    from reveal.adapters.ast.renderer import AstRenderer
    def failed(*args, **kwargs):
        raise RuntimeError('RENDER_FAILED')
    monkeypatch.setattr(AstRenderer, 'render_structure', failed)
    result = run(root)
    assert result.returncode == 3
    assert 'Requested output failed: RENDER_FAILED' in result.stderr


def test_stat_permission_failure_is_analysis_not_absence(root, monkeypatch):
    from pathlib import Path
    original = Path.stat
    def denied(self, *args, **kwargs):
        if self == root:
            raise PermissionError('SOURCE_STAT_DENIED')
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Path, 'stat', denied)
    result = run(root, '--format', 'json')
    assert result.returncode == 3
    assert 'SOURCE_STAT_DENIED' in json.loads(result.stdout)['error']


def test_full_source_read_loss_differs_from_filtered_empty_and_partial(tmp_path, monkeypatch):
    import builtins
    from pathlib import Path
    from reveal.utils.results import AnalysisCompleteness
    blocked = tmp_path / 'blocked.py'
    blocked.write_text('def hidden(): pass\n', encoding='utf-8')
    original = builtins.open
    def denied(file, *args, **kwargs):
        if isinstance(file, (str, Path)) and Path(file) == blocked:
            raise PermissionError('SOURCE_READ_DENIED')
        return original(file, *args, **kwargs)
    monkeypatch.setattr(builtins, 'open', denied)
    failed = run(tmp_path, '--format', 'json')
    assert failed.returncode == 3
    result = json.loads(failed.stdout)
    assert result['total_files'] == 0
    assert AstAdapter.execution_facts(result).completeness is AnalysisCompleteness.FAILED
    (tmp_path / 'healthy.py').write_text('def present(): pass\n', encoding='utf-8')
    partial = run(tmp_path, '--where', 'name=absent', '--format', 'json')
    assert partial.returncode == 3
    result = json.loads(partial.stdout)
    assert result['total_files'] == 1 and result['results'] == []
    assert AstAdapter.execution_facts(result).completeness is AnalysisCompleteness.INCOMPLETE


def test_file_with_no_definitions_counts_as_scanned(tmp_path):
    """BACK-2894: a valid code file with no functions/classes still counts in total_files / Files scanned."""
    empty = tmp_path / 'constants.py'
    empty.write_text('# only a comment and constant\nVALUE = 42\n', encoding='utf-8')
    res_json = run(tmp_path, '--format', 'json')
    assert res_json.returncode == 0, res_json.stderr
    data = json.loads(res_json.stdout)
    assert data['total_files'] == 1 and data['total_results'] == 0
    res_text = run(tmp_path)
    assert res_text.returncode == 0 and 'Files scanned: 1' in res_text.stdout
    # Outline fast path (name=...) also counts the file as scanned.
    res_outline = run(tmp_path, '--where', 'name=missing', '--format', 'json')
    assert res_outline.returncode == 0
    assert json.loads(res_outline.stdout)['total_files'] == 1


@pytest.mark.parametrize('malformed', [
    {}, {'results': []}, {'total_files': 0, 'total_results': 0, 'displayed_results': 0, 'results': None},
    {'total_files': -1, 'total_results': 0, 'displayed_results': 0, 'results': []},
    {'total_files': 1, 'total_results': 0, 'displayed_results': 1, 'results': [{}]},
])
def test_malformed_success_cannot_be_clean_empty(root, monkeypatch, malformed):
    from reveal.utils.results import ResultBuilder
    monkeypatch.setattr(AstAdapter, 'get_structure', lambda self, **kwargs:
                        ResultBuilder.create('ast_query', self.path, data=malformed))
    result = run(root, '--format', 'json')
    assert result.returncode == 3
    assert json.loads(result.stdout)['error']


def test_runtime_invalid_request_code_does_not_reclassify_analysis(root, monkeypatch):
    from reveal.utils.results import ResultBuilder
    monkeypatch.setattr(AstAdapter, 'get_structure', lambda self, **kwargs:
                        ResultBuilder.create('ast_query', self.path, error='body failed',
                                             errors=[{'code': 'invalid_request', 'message': 'body failed'}]))
    result = run(root, '--format', 'json')
    assert result.returncode == 3


def test_nul_resource_is_structured_usage(root):
    result = run(f'{root}\x00invalid', '--format', 'json')
    assert result.returncode == 2
    assert json.loads(result.stdout)['error'] == 'Resource path must not contain NUL'
    assert 'Traceback' not in result.stderr


@pytest.mark.until_cut
def test_nul_resource_is_structured_usage_from_library_transport(root):
    from contextlib import redirect_stderr, redirect_stdout
    from io import StringIO
    from reveal.cli.defaults import _default_args
    from reveal.cli.routing.uri import handle_uri
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err), pytest.raises(SystemExit) as failure:
        handle_uri(f'ast://{root}\x00invalid', None, _default_args(format='json'))
    assert failure.value.code == 2
    assert json.loads(out.getvalue())['error']
    assert 'Traceback' not in err.getvalue()


def test_non_nul_preparation_valueerror_is_required_failure(root, monkeypatch):
    def failed(*args):
        raise ValueError('SCOPE_PREPARATION_FAILED')
    monkeypatch.setattr('reveal.utils.exclusions.dispatch_scope', failed)
    result = run(root, '--format', 'json')
    assert result.returncode == 3
    assert json.loads(result.stdout)['error'] == 'SCOPE_PREPARATION_FAILED'


def test_missing_path_diagnostic_serializes_backslash_spelling():
    result = run('missing_back2338\\absent.py', '--format', 'json')
    assert result.returncode == 2
    answer = json.loads(result.stdout)
    assert answer['error'] == 'Path not found: missing_back2338/absent.py'


@pytest.mark.parametrize('mode', ['dict-heatmap', 'dict-schemas'])
@pytest.mark.parametrize('failure', ['missing', 'validation'])
def test_dict_preconstruction_failure_retains_operation_identity(root, mode, failure):
    path = root / 'absent' if failure == 'missing' else root
    bad = ['--where', 'name~=['] if failure == 'validation' else []
    response = run(path, '--view', mode, *bad, '--format', 'json')
    assert response.returncode == 2
    answer = json.loads(response.stdout)
    assert answer['type'] == 'ast_' + mode.replace('-', '_')
    assert answer['error']
