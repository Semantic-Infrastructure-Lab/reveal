"""Query warnings agree with applied single-file controls and real AST fields."""
import json

import pytest

from conftest import _run_reveal_direct as run
from reveal import api
from reveal.adapters.stats.adapter import MetricsAdapter
from reveal.rendering.adapters.ast import _suggest_filter_correction


@pytest.fixture
def source(tmp_path):
    path = tmp_path / 'sample.py'
    path.write_text('def answer():\n    return 42\n', encoding='utf-8')
    return path


def warnings(answer, kind):
    return [item for item in answer.get('meta', {}).get('warnings', []) if item['type'] == kind]


def _cli_document(*request):
    result = run(*request, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _assert_unknown_sort_warned(answer):
    [warning] = warnings(answer, 'unknown_sort_field')
    assert warning['field'] == 'typo'
    assert warnings(answer, 'sort_failed') == []
    assert answer['summary']['total_files'] == 1
    assert len(answer['files']) == 1


@pytest.mark.parametrize('entry', ['native', 'api', 'cli'])
def test_single_file_unknown_sort_warns_without_changing_answer(source, entry):
    if entry == 'native':
        answer = MetricsAdapter(str(source), 'sort=typo').get_structure()
    elif entry == 'api':
        answer = api.query('metrics', str(source), sort='typo')
    else:
        answer = _cli_document('metrics', str(source), '--sort', 'typo')
    _assert_unknown_sort_warned(answer)


@pytest.mark.until_cut
@pytest.mark.parametrize('entry', ['api', 'cli'])
def test_query_string_unknown_sort_warns_without_changing_answer(source, entry):
    uri = f'metrics://{source}?sort=typo'
    _assert_unknown_sort_warned(api.query(uri) if entry == 'api' else _cli_document(uri))


def _assert_text_warns_once(*request):
    result = run(*request)
    assert result.returncode == 0, result.stderr
    assert result.stdout.count("sort field 'typo'") == 1


def test_single_file_unknown_sort_text_warns_once(source):
    _assert_text_warns_once('metrics', str(source), '--sort', 'typo')


@pytest.mark.until_cut
def test_query_string_unknown_sort_text_warns_once(source):
    _assert_text_warns_once(f'metrics://{source}?sort=typo')


def test_single_file_summary_retains_warning(source):
    answer = MetricsAdapter(str(source), 'sort=typo&summary_only=true').get_structure()
    assert 'files' not in answer
    assert len(warnings(answer, 'unknown_sort_field')) == 1


@pytest.mark.parametrize('query', ['', 'sort=lines', 'sort=-complexity', 'sort=lines.total',
                                   'sort=typo&lines>99999'])
def test_valid_single_file_sorts_and_empty_results_keep_existing_policy(source, query):
    answer = MetricsAdapter(str(source), query).get_structure()
    assert warnings(answer, 'unknown_sort_field') == []
    assert warnings(answer, 'sort_failed') == []


def test_real_method_field_is_not_corrected_as_a_shorthand(capsys):
    _suggest_filter_correction('method==False AND name==absent')
    assert capsys.readouterr().out == ''


def test_plural_method_shorthand_and_unknown_field_hints_remain(capsys):
    _suggest_filter_correction('methods==True')
    assert '--kind method' in capsys.readouterr().out  # the canonical spelling (BACK-2654, BACK-2613: the flag)
    _suggest_filter_correction('methdo==False')
    assert "'methdo' is not a recognized filter key" in capsys.readouterr().out


def _rust_source(tmp_path):
    path = tmp_path / 'sample.rs'
    path.write_text('mod util { pub fn helper() {} }\nstruct Thing;\nimpl Thing { pub fn run(&self) {} }\n', encoding='utf-8')
    return path


def _assert_method_field_is_honest(non_methods, absent, methods):
    assert [row['name'] for row in non_methods['results']] == ['helper']
    assert absent.returncode == 0, absent.stderr
    assert 'No matches found.' in absent.stdout
    assert "'method' is not a valid filter" not in absent.stdout
    assert "'method' is not a recognized filter" not in absent.stdout
    assert [row['name'] for row in methods['results']] == ['run']


def test_actual_ast_zero_result_keeps_valid_method_field_hint_honest(tmp_path):
    path = _rust_source(tmp_path)
    _assert_method_field_is_honest(
        api.query('ast', str(path), where='method=false'),
        run('ast', str(path), '--where', 'method=false', '--where', 'name=absent'),
        api.query('ast', str(path), kind='method'))


@pytest.mark.until_cut
def test_query_string_method_field_hint_is_honest(tmp_path):
    path = _rust_source(tmp_path)
    _assert_method_field_is_honest(
        api.query(f'ast://{path}?method=false'),
        run(f'ast://{path}?method=false&name=absent'),
        api.query(f'ast://{path}?type=method'))
