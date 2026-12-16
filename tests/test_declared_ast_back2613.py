"""AST binds controls without losing repeated legacy filters or typed literal values."""
import json

import pytest

from conftest import _run_reveal_in, without_retirement_notes


@pytest.fixture
def tree(tmp_path):
    (tmp_path / 'a.py').write_text('def a(x):\n    return x\n\ndef longer(x):\n    if x:\n        return x + 1\n    return 0\n', encoding='utf-8')
    return tmp_path


def answer(tree, *argv):
    result = _run_reveal_in(tree, *argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return without_retirement_notes(json.loads(result.stdout))  # ?type= is noted (BACK-2654)


def test_declared_cli_and_api_preserve_two_bounds(tree):
    from reveal.api import query
    cli = answer(tree, 'ast', 'a.py', '--where', 'lines>1', '--where', 'lines<4', '--sort', '-lines')
    api = query('ast', str(tree / 'a.py'), where=['lines>1', 'lines<4'], sort='-lines')
    assert [r['name'] for r in cli['results']] == [r['name'] for r in api['results']] == ['a']


def test_kind_and_view_bind_to_existing_analysis_on_cli_and_api(tree):
    from reveal.api import query
    a = answer(tree, 'ast', 'a.py', '--kind', 'function')
    assert a['total_results'] == 2
    assert query('ast', str(tree / 'a.py'), kind='function')['total_results'] == 2
    a = answer(tree, 'ast', 'a.py', '--view', 'dict-heatmap')
    assert a['type'] == 'ast_dict_heatmap'
    assert query('ast', str(tree / 'a.py'), view='dict-heatmap')['type'] == 'ast_dict_heatmap'


@pytest.mark.parametrize('flags', [['--limit', '-1'], ['--offset', '-1'], ['--where', 'lines>bad']])
def test_invalid_requests_reject_before_analysis(tree, flags):
    result = _run_reveal_in(tree, 'ast', 'a.py', *flags, '--format', 'json')
    assert result.returncode == 2
    assert json.loads(result.stdout)['error']


def test_zero_limit_is_every_row(tree):
    # Caps row (BACK-2654): limit=0 is no cap; it used to be an empty page
    from reveal.api import query
    a = answer(tree, 'ast', 'a.py', '--limit', '0')
    assert len(a['results']) == 2 and a['total_results'] == 2
    assert len(query('ast', str(tree / 'a.py'), limit=0)['results']) == 2


def test_kind_joins_canonical_constraints(tree):
    canonical = answer(tree, 'ast', 'a.py', '--kind', 'function', '--where', 'kind!=class', '--where', 'kind!=import')
    assert canonical['total_results'] == 2


def test_where_keeps_a_regex_plus(tree):
    assert answer(tree, 'ast', 'a.py', '--where', 'name~=^a+$')['total_results'] == 1


def test_repeated_where_and_per_call_controls_are_isolated(tree):
    from reveal.api import query
    path = str(tree / 'a.py')
    assert query('ast', path, where=['lines>1', 'lines<4'])['total_results'] == 1
    assert query('ast', path, where=[])['total_results'] == 2
    assert query('ast', path, where=['lines>1', 'lines<4'])['total_results'] == 1
    with pytest.raises(TypeError, match="unsupported control 'nonexistent_control'; supported controls: --where"):
        query('ast', path, nonexistent_control=True)  # rule 7's one message (BACK-2654), still a TypeError to the caller


def test_semantic_predicate_is_validated(tree):
    from reveal.api import query
    with pytest.raises(ValueError, match="complexity is a number, and 'not-a-number' is not"):
        query('ast', str(tree / 'a.py'), where=['complexity>not-a-number', 'name=a'])


def _many(tree):
    path = tree / 'many.py'
    path.write_text(''.join(f'def item_{i}():\n    return {i}\n\n' for i in range(250)), encoding='utf-8')
    return path


def test_global_all_reaches_the_declared_limit(tree):
    from reveal.api import query
    path = _many(tree)
    assert len(answer(tree, 'ast', str(path))['results']) < 250  # the default cap, which --all lifts
    cli = answer(tree, 'ast', str(path), '--all')
    assert len(cli['results']) == 250
    assert len(query('ast', str(path), limit=0)['results']) == 250
