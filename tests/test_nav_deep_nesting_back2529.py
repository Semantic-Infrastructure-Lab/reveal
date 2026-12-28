"""Element flags on deeply nested code answer, as they do on shallow code (BACK-2536).

The walks behind them recursed once or more per syntax level, so a function with a few hundred nested calls
(common in generated parsers) exhausted Python's recursion limit: a traceback at first, then an honest exit 3
(BACK-2529). They run on ``core.drive_visits`` now, whose stack is a list. A walk that still recurses keeps the
exit-3 diagnostic, which the last tests drive with a handler that raises.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import nav_handlers

pytestmark = pytest.mark.component

DEEP = 3000
FLAGS = ['--view boundary', '--inputs', '--outputs', '--varflow=x', '--view flow', '--view exits',
         '--view effects --state', '--keys x']


def _nested_python(path, depth):
    path.write_text('def f(a):\n    x = ' + 'g(' * depth + 'a' + ')' * depth + '\n    return x\n',
                    encoding='utf-8')
    return path


def _nested_js(path, depth):
    path.write_text('function f(a) {\n  var x;\n  x = ' + 'g(' * depth + 'a' + ')' * depth
                    + ';\n  return x;\n}\n', encoding='utf-8')
    return path


@pytest.mark.parametrize('flag', FLAGS)
@pytest.mark.parametrize('lang', ['py', 'js'])
def test_deep_nesting_answers_what_shallow_nesting_does(tmp_path, flag, lang):
    make = _nested_python if lang == 'py' else _nested_js
    answers = []
    for depth in (3, DEEP):
        source = make(tmp_path / f'nested.{lang}', depth)
        result = _run_reveal_direct(str(source), 'f', *flag.split(), '--format', 'json')
        assert result.returncode == 0, (depth, result.stderr[-500:])
        answers.append(json.loads(result.stdout)['findings'])
    shallow, deep = answers
    assert deep == shallow


def _recursing(_ctx):
    raise RecursionError('maximum recursion depth exceeded')


@pytest.fixture
def too_deep(monkeypatch, tmp_path):
    """A flow handler that exhausts the interpreter's stack, as a walk that still recurses would."""
    monkeypatch.setitem(nav_handlers.ELEMENT_HANDLERS, 'flow', _recursing)
    return _nested_python(tmp_path / 'f.py', 3)


@pytest.mark.parametrize('fmt', ['text', 'json'])
def test_a_walk_that_still_recurses_is_an_analysis_failure_not_a_traceback(too_deep, fmt):
    result = _run_reveal_direct(str(too_deep), 'f', '--view', 'flow', '--format', fmt)
    assert result.returncode == 3, (result.returncode, result.stderr[-500:])
    assert 'Traceback' not in result.stderr and 'RecursionError' not in result.stderr
    assert '--view flow' in result.stderr and "'f'" in result.stderr and 'nested' in result.stderr
    if fmt == 'text':
        assert result.stdout == ''
    else:  # the failure's document, with nothing of the walk in it (BACK-3163)
        document = json.loads(result.stdout)
        assert document['type'] == 'element_view' and 'nested' in document['error'] and 'flow' not in document


def test_mcp_nav_reports_that_failure_publicly(too_deep):
    pytest.importorskip('mcp')
    from reveal.mcp_server import _ToolFailure, reveal_nav

    answer = reveal_nav(path=str(too_deep), element='f', view='flow')
    assert isinstance(answer, _ToolFailure) and answer.public, answer
    assert 'nested' in str(answer) and 'Traceback' not in str(answer)
