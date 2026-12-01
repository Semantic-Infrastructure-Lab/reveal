"""BACK-2850: an average over nothing is not a score.

``reveal metrics`` on a directory that analyzed no file (empty, gitignored, no analyzer, or every row
filtered out by --where) printed ``Quality: 0.0/100`` and ``Complexity: 0.00 (avg)``, and its JSON
summary said ``avg_quality_score: 0`` and ``avg_complexity: 0``: the worst possible score, with no
measurement behind it (plan section 1, honest criterion 2). A tree whose files declare no function
said ``Complexity: 0.00`` the same way. The average is null (JSON) and ``n/a`` (text), naming why.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal.utils.path_utils import to_posix

pytestmark = pytest.mark.component


def _metrics(*args):
    out = _run_reveal_direct('metrics', *args, '--format', 'json')
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)['summary']


def _text(*args):
    out = _run_reveal_direct('metrics', *args)
    assert out.returncode == 0, out.stderr
    return out.stdout


@pytest.fixture
def empty_dir(tmp_path):
    root = tmp_path / 'empty'
    root.mkdir()
    return to_posix(root.resolve())


@pytest.fixture
def unanalyzable_dir(tmp_path):
    root = tmp_path / 'notes'
    root.mkdir()
    (root / 'readme.txt').write_text('plain text, no analyzer\n', encoding='utf-8')
    return to_posix(root.resolve())


@pytest.fixture
def code_dir(tmp_path):
    root = tmp_path / 'code'
    root.mkdir()
    (root / 'a.py').write_text('def f(x):\n    if x:\n        return 1\n    return 2\n', encoding='utf-8')
    return to_posix(root.resolve())


@pytest.fixture
def no_function_dir(tmp_path):
    root = tmp_path / 'constants'
    root.mkdir()
    (root / 'values.py').write_text('A = 1\nB = 2\n', encoding='utf-8')
    return to_posix(root.resolve())


@pytest.mark.parametrize('fixture', ['empty_dir', 'unanalyzable_dir'])
def test_no_analyzed_file_has_no_average(request, fixture):
    summary = _metrics(request.getfixturevalue(fixture))
    assert summary['total_files'] == 0
    assert summary['avg_quality_score'] is None
    assert summary['avg_complexity'] is None


@pytest.mark.parametrize('fixture', ['empty_dir', 'unanalyzable_dir'])
def test_no_analyzed_file_prints_no_score(request, fixture):
    text = _text(request.getfixturevalue(fixture))
    assert 'Quality:    n/a (no files)' in text
    assert 'Complexity: n/a (no functions)' in text
    assert '0.0/100' not in text and '0.00 (avg)' not in text


def test_where_that_keeps_no_file_has_no_average(code_dir):
    summary = _metrics(code_dir, '--where', 'lines>100000')
    assert summary['total_files'] == 0
    assert summary['avg_quality_score'] is None and summary['avg_complexity'] is None


def test_files_without_functions_have_no_complexity_average(no_function_dir):
    summary = _metrics(no_function_dir)
    assert summary['total_files'] == 1 and summary['total_functions'] == 0
    assert summary['avg_complexity'] is None
    assert isinstance(summary['avg_quality_score'], (int, float))
    assert 'Complexity: n/a (no functions)' in _text(no_function_dir)


def test_measured_population_keeps_its_numbers(code_dir):
    """Positive control: with a function analyzed, both averages are numbers and print as before."""
    summary = _metrics(code_dir)
    assert summary['total_files'] == 1 and summary['total_functions'] == 1
    assert summary['avg_complexity'] > 0
    assert 0 < summary['avg_quality_score'] <= 100
    text = _text(code_dir)
    assert f"Complexity: {summary['avg_complexity']:.2f} (avg)" in text
    assert f"Quality:    {summary['avg_quality_score']:.1f}/100" in text
