"""Qualified navigation rejections stay distinct from supported empty answers."""
import json
from dataclasses import replace
from pathlib import Path

import pytest

from conftest import _run_reveal_direct, invalid_request_document, refused_without_answer
from test_conformance_matrix import EXPECTED, LANGUAGES, _sample_path

pytestmark = pytest.mark.component

SQL = Path(__file__).parent / 'fixtures' / 'formats' / 'sql' / 'sample.sql'
STRUCTURAL_VIEWS = {'flow': ('--view', 'flow'), 'if': ('--view', 'flow', '--kind', 'if'),
                    'try': ('--view', 'flow', '--kind', 'try'), 'loop': ('--view', 'flow', '--kind', 'loop'),
                    'in-loops': ('--view', 'effects', '--in-loops')}
SUPPORT_VIEWS = {'exits': ('--view', 'exits'), 'if': STRUCTURAL_VIEWS['if'], 'loop': STRUCTURAL_VIEWS['loop']}


@pytest.fixture
def python_file(tmp_path):
    path = tmp_path / 'example.py'
    path.write_text('def work(a):\n    value = a + 1\n', encoding='utf-8')
    return path


@pytest.mark.parametrize('view', SUPPORT_VIEWS)
@pytest.mark.parametrize('fmt', ('text', 'json'))
def test_structure_only_analysis_is_rejected_instead_of_empty_success(view, fmt):
    result = _run_reveal_direct(SQL, ':1-30', *SUPPORT_VIEWS[view], '--format', fmt)
    assert result.returncode == 2, (result.stdout, result.stderr)
    assert refused_without_answer(result, fmt)  # JSON: the refusal's document (BACK-2756)
    assert 'structure-only' in result.stderr
    assert 'sql' in result.stderr.lower()
    assert 'reveal' in result.stderr


@pytest.mark.parametrize('view', STRUCTURAL_VIEWS)
@pytest.mark.parametrize('depth', ('0', '-1'))
@pytest.mark.parametrize('fmt', ('text', 'json'))
def test_explicit_nonpositive_structural_depth_is_rejected(python_file, view, depth, fmt):
    result = _run_reveal_direct(python_file, 'work', *STRUCTURAL_VIEWS[view], '--nesting-depth', depth,
                                '--format', fmt)
    assert result.returncode == 2, (result.stdout, result.stderr)
    assert refused_without_answer(result, fmt)  # JSON: the refusal's document (BACK-2756)
    assert 'nesting-depth' in result.stderr
    assert 'positive' in result.stderr


@pytest.mark.parametrize('language', [*LANGUAGES, 'tsx'])
def test_conformance_navigation_remains_supported(language):
    path = (_sample_path(language) if language != 'tsx' else
            Path(__file__).parent / 'fixtures' / 'smoke' / 'tsx' / 'sample.tsx')
    entry = EXPECTED[language]['entry_function'] if language != 'tsx' else 'processOrder'
    expected = EXPECTED[language]['exits'] if language != 'tsx' else [
        {'kind': 'RETURN', 'line': 16}, {'kind': 'RETURN', 'line': 18}]
    result = _run_reveal_direct(path, entry, '--view', 'exits', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert [{'kind': row['kind'], 'line': row['line']}
            for row in json.loads(result.stdout)['findings']] == expected


@pytest.mark.parametrize('view', SUPPORT_VIEWS)
def test_supported_empty_analysis_stays_successful(python_file, view):
    result = _run_reveal_direct(python_file, 'work', *SUPPORT_VIEWS[view], '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['findings'] == []


@pytest.mark.parametrize('profile', ('missing', 'untested'))
def test_unknown_measurement_is_not_a_structure_only_denial(python_file, monkeypatch, profile):
    from reveal import capabilities
    if profile == 'missing':
        monkeypatch.delitem(capabilities.CAPABILITIES, 'PythonAnalyzer')
    else:
        original = capabilities.CAPABILITIES['PythonAnalyzer']
        monkeypatch.setitem(capabilities.CAPABILITIES, 'PythonAnalyzer',
                            replace(original, conformance_level=capabilities.CONFORMANCE_UNTESTED))
    result = _run_reveal_direct(python_file, 'work', '--view', 'exits', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['findings'] == []


def test_depth_on_an_analysis_that_does_not_read_it_is_refused(python_file):
    """BACK-2627 E7: the exits view reads no depth, so a depth beside it is an invalid request naming it (it was
    ignored)."""
    result = _run_reveal_direct(python_file, 'work', '--view', 'exits', '--nesting-depth', '2', '--format', 'json')
    assert result.returncode == 2 and 'depth' in result.stderr and 'not read by this answer' in result.stderr


def test_two_view_values_are_refused_naming_both(python_file):
    result = _run_reveal_direct(python_file, 'work', '--view', 'exits', '--view', 'flow', '--nesting-depth', '0',
                                '--format', 'json')
    assert result.returncode == 2
    assert 'given twice with different values' in result.stderr
    assert '--view exits' in result.stderr and '--view flow' in result.stderr


@pytest.mark.until_cut
def test_two_views_are_refused_naming_both(python_file):
    """BACK-2627 E6/D2: --exits and --loopmap are two values of the one view control (exits won by dispatch order)."""
    result = _run_reveal_direct(python_file, 'work', '--exits', '--loopmap', '--depth', '0', '--format', 'json')
    assert result.returncode == 2
    assert 'conflicting spellings' in result.stderr and '--exits' in result.stderr and '--loopmap' in result.stderr


def test_default_structural_depth_is_still_three(python_file):
    result = _run_reveal_direct(python_file, 'work', '--view', 'flow', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['meta']['depth'] == 3


@pytest.mark.parametrize('flag', ('--scope', '--around'))
def test_structure_only_line_navigation_is_not_an_analysis_denial(flag):
    result = _run_reveal_direct(SQL, ':3', flag, '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['meta']['flag'] == flag.removeprefix('--')


def test_file_and_markdown_outline_keep_their_depth_policy(tmp_path, python_file):
    result = _run_reveal_direct(python_file, '--outline', '--depth', '0')
    assert result.returncode == 0, result.stderr
    doc = tmp_path / 'guide.md'
    doc.write_text('# Setup\n\n## Details\n\ntext\n', encoding='utf-8')
    result = _run_reveal_direct(doc, 'Setup', '--outline', '--depth', '0')
    assert result.returncode == 0, result.stderr
    assert 'Setup' in result.stdout
    assert '+1 subheadings' in result.stdout


def test_mcp_navigation_reports_unsupported_analysis():
    from reveal.mcp_server import reveal_nav
    result = reveal_nav(str(SQL), ':1-30', view='exits')
    assert 'structure-only' in result
    assert 'No return/exit paths' not in result


def test_registered_mcp_marks_unsupported_analysis_as_error(tmp_path, python_file):
    pytest.importorskip('mcp')
    from test_mcp_expected_errors_back1992 import _run, _text

    async def scenario(session):
        rejected = await session.call_tool('reveal_nav', {
            'path': str(SQL.resolve()), 'element': ':1-30', 'view': 'exits',
        })
        assert rejected.is_error
        assert 'structure-only' in _text(rejected)
        empty = await session.call_tool('reveal_nav', {
            'path': str(python_file), 'element': 'work', 'view': 'exits',
        })
        assert not empty.is_error
        assert 'No exits recorded in this selection.' in _text(empty)

    _run(tmp_path, scenario)


def test_other_explicit_structure_only_profile_rejects_analysis(tmp_path):
    path = tmp_path / 'page.html'
    path.write_text('<html><body><p>Example</p></body></html>\n', encoding='utf-8')
    result = _run_reveal_direct(path, ':1-1', '--view', 'exits', '--format', 'json')
    assert result.returncode == 2, (result.stdout, result.stderr)
    assert invalid_request_document(result) is not None  # the refusal's document, no answer (BACK-2756)
    assert 'structure-only' in result.stderr


def test_structure_only_file_outline_still_answers():
    result = _run_reveal_direct(SQL, '--outline')
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip()


def test_navigation_validation_retains_typed_request_origin():
    from reveal.errors import NavRequestValidationError, RequestValidationError
    error = NavRequestValidationError('unsupported navigation')
    assert isinstance(error, RequestValidationError)
    assert isinstance(error, ValueError)
    assert str(error) == 'unsupported navigation'


@pytest.mark.parametrize('error_type', ('exit', 'value', 'request'))
def test_capture_does_not_reclassify_legacy_failure_origins(error_type):
    from reveal.errors import RequestValidationError
    from reveal.mcp_server import _run_and_capture, _ToolFailure

    def failed():
        if error_type == 'exit':
            raise SystemExit(2)
        if error_type == 'request':
            raise RequestValidationError('unrelated request diagnostic')
        raise ValueError('private parser detail')

    result = _run_and_capture(failed)
    if error_type == 'exit':
        assert type(result) is str
        assert 'exited with code 2' in result
    else:
        assert isinstance(result, _ToolFailure)
        assert result.public is False


def test_directory_depth_zero_is_not_structural_nav_validation(tmp_path, python_file):
    result = _run_reveal_direct(tmp_path, '--depth', '0')
    assert result.returncode == 0, result.stderr
    assert 'positive integer' not in result.stderr
