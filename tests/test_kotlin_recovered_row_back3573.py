"""A Kotlin function found in a parse error has no measures: nothing measured it."""
import json

import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.cli


@pytest.mark.parametrize('request_', [('damaged.kt',), ('ast', 'damaged.kt', '--kind', 'function')], ids=['outline', 'ast'])
def test_a_recovered_function_has_no_measure_it_was_not_given(tmp_path, monkeypatch, request_):
    """Its row wrote ``nesting_depth: 0`` and ``complexity: 0`` by hand, a false zero beside measured ones (BACK-3573)."""
    (tmp_path / 'damaged.kt').write_text('fun healthy(a: Int): Int { if (a > 1) { return 1 }; return 2 }\n\nfun damaged(\n',
                                         encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    answer = json.loads(_run_reveal_direct(*request_, '--format', 'json').stdout)
    rows = {row['name']: row for row in answer.get('results') or answer['structure']['functions']}
    assert (rows['healthy']['nesting_depth'], rows['healthy']['complexity']) == (1, 2)  # what was measured stays
    assert 'nesting_depth' not in rows['damaged']
    if request_[0] != 'ast':  # ast gives every function its keyword estimate
        assert 'complexity' not in rows['damaged']


HEALTHY = 'fun healthy(a: Int): Int { if (a > 1) { return 1 }; return 2 }\n\n'
DAMAGED, REPAIRED = 'fun damaged(\n', 'fun damaged(a: Int): Int { if (a > 1) { return 1 }; return 2 }\n'


def _answer(tmp_path, monkeypatch, files, *request_):
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return _run_reveal_direct(*request_)


def test_metrics_leaves_a_recovered_function_out_of_its_complexity(tmp_path, monkeypatch):
    """It was averaged at the keyword estimate, 1: the simplest code there is, for code that was not read."""
    answer = json.loads(_answer(tmp_path, monkeypatch, {'damaged.kt': HEALTHY + DAMAGED}, 'metrics', 'damaged.kt', '--format', 'json').stdout)
    row = answer['files'][0]
    assert row['complexity'] == {'average': 2.0, 'max': 2, 'min': 2}
    assert row['elements']['functions'] == 2  # it is a function still


@pytest.mark.parametrize('old, new, expected', [
    (DAMAGED, REPAIRED, (None, 2, None)), (REPAIRED, DAMAGED, (2, None, None)),
    ('fun damaged(): Int { return 2 }\n', REPAIRED, (1, 2, 1)),
], ids=['repaired', 'damaged', 'control: both measured'])
def test_diff_has_no_number_for_a_side_that_was_not_measured(tmp_path, monkeypatch, old, new, expected):
    """It said ``complexity_before: 0`` and a delta of 2 beside a ``left`` row with no ``complexity``."""
    files = {'old.kt': HEALTHY + old, 'new.kt': HEALTHY + new}
    row, = json.loads(_answer(tmp_path, monkeypatch, files, 'diff', 'old.kt', 'new.kt', '--format', 'json').stdout)['diff']['functions']
    assert (row['change'], row['complexity_before'], row['complexity_after'], row['complexity_delta']) == ('modified', *expected)
    assert row['changes']['complexity'] == dict(zip(('old', 'new', 'delta'), expected))


@pytest.mark.parametrize('old, new, line', [(DAMAGED, REPAIRED, 'Complexity: ? → 2'), (REPAIRED, DAMAGED, 'Complexity: 2 → ?'),
                                            ('', DAMAGED, '[NEW - 1 line, complexity ?]')], ids=['repaired', 'damaged', 'new'])
def test_diff_text_says_the_measure_is_unknown(tmp_path, monkeypatch, old, new, line):
    result = _answer(tmp_path, monkeypatch, {'old.kt': HEALTHY + old, 'new.kt': HEALTHY + new}, 'diff', 'old.kt', 'new.kt')
    assert line in [printed.strip() for printed in result.stdout.splitlines()], result.stdout


def test_diff_of_a_language_that_measures_no_complexity_has_none(tmp_path, monkeypatch):
    """A batch file's label: 0, 0 and no change, for a complexity nobody measured."""
    files = {'old.bat': ':build\necho 1\nexit /b\n', 'new.bat': ':build\necho 1\nif x==x echo 2\necho 3\nexit /b\n'}
    row, = json.loads(_answer(tmp_path, monkeypatch, files, 'diff', 'old.bat', 'new.bat', '--format', 'json').stdout)['diff']['functions']
    assert (row['complexity_before'], row['complexity_after'], row['complexity_delta']) == (None, None, None)
    assert set(row['changes']) == {'line_count'} and row['changes']['line_count']['delta'] == 2
