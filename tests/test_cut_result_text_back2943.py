"""BACK-2943: a filter that can never match, and messages that name what was typed."""
import pytest

from conftest import _run_reveal_direct


@pytest.fixture
def tree(tmp_path):
    (tmp_path / 'a.py').write_text('def f():\n    pass\n', encoding='utf-8')
    return str(tmp_path)


@pytest.mark.parametrize('term', ['lines>x', 'lines=abc', 'complexity<abc', 'functions>=many', 'lines.total>x',
                                  'quality=good'])
def test_metrics_refuses_a_number_field_compared_with_a_word(tree, term):
    """It answered "Files: 0", exit 0: a silent zero ast already refuses (BACK-2531)."""
    result = _run_reveal_direct('metrics', tree, '--where', term)
    assert result.returncode == 2, result.stdout
    assert 'is a number' in result.stderr and 'help://metrics' in result.stderr


@pytest.mark.parametrize('term', ['lines>0', 'lines=2', 'lines=1..5', 'file~=a', 'file=a.py', 'complexity>0.5'])
def test_metrics_still_answers_a_valid_filter(tree, term):
    assert _run_reveal_direct('metrics', tree, '--where', term).returncode == 0


def test_the_ast_refusal_names_the_field_that_was_typed(tree):
    stderr = _run_reveal_direct('ast', tree, '--where', 'nesting_depth<x').stderr
    assert "'nesting_depth'" in stderr and "'depth'" not in stderr


def test_the_output_sink_refusal_names_no_scheme_uri_form(tree):
    stderr = _run_reveal_direct(f'{tree}/a.py', '--output', f'json={tree}/o.json').stderr
    assert 'analysis commands' in stderr and 'scheme://' not in stderr


def test_the_rules_page_says_how_to_see_internal_rules():
    assert '--where internal=true' in _run_reveal_direct('help://rules').stdout
