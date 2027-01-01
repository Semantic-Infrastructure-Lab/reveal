"""A JSON value is answered down to the documented depth, 900, whatever reads it and whatever its file is called (BACK-3315).

The walks that quote a file's name in text, and that take its mark off an answer of the Python API, called themselves for each
level: ``reveal.query`` raised a bare ``RecursionError`` from 497 nested arrays on, the command exited 3 for a file with a
control character in its name, and an MCP server that had met one such name refused every deep file after it.
"""
import sys
import threading

import pytest

import reveal
from conftest import _run_reveal_direct
from reveal.utils import shown_names

pytestmark = pytest.mark.cli

# 899 levels each, the most below the limit that pairs reach too (449 of them, and one array around).
SHAPES = {
    'arrays': '[1,' * 899 + '"end"' + ']' * 899,
    'objects': '{"a":' * 899 + '"end"' + '}' * 899,
    'arrays of objects': '[' + '[{"a":' * 449 + '"end"' + '}]' * 449 + ']',
}
HOSTILE = pytest.param('esc\x1b.json', marks=pytest.mark.skipif(sys.platform == 'win32', reason='Windows refuses the name'))
LEADING_QUOTE = pytest.param('"q.json', marks=pytest.mark.skipif(sys.platform == 'win32', reason='Windows refuses the name'))


def on_an_empty_stack(ask):
    """``ask()`` with the stack a command has: a thread begins with none of the test runner's frames."""
    answers = []

    def run():
        try:
            answers.append(ask())
        except BaseException as error:  # handed to the test, which raises it
            answers.append(error)
    thread = threading.Thread(target=run)
    thread.start()
    thread.join()
    if isinstance(answers[0], BaseException):
        raise answers[0]
    return answers[0]


def depth(value):
    """How many containers are around the innermost text, which is ``end``."""
    levels = 0
    while isinstance(value, (dict, list)):
        value, levels = (value['a'] if isinstance(value, dict) else value[-1]), levels + 1
    assert value == 'end'
    return levels


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize('shape', list(SHAPES))
@pytest.mark.parametrize('name', ['plain.json', HOSTILE])
def test_the_python_api_answers_a_deep_value(folder, name, shape):
    (folder / name).write_text(SHAPES[shape], encoding='utf-8')
    assert depth(on_an_empty_stack(lambda: reveal.query('json', name))['value']) == 899


@pytest.mark.parametrize('shape', list(SHAPES))
@pytest.mark.parametrize('name', ['plain.json', HOSTILE, LEADING_QUOTE])
def test_text_prints_a_deep_value_whatever_the_file_is_called(folder, name, shape):
    (folder / name).write_text(SHAPES[shape], encoding='utf-8')
    run = on_an_empty_stack(lambda: _run_reveal_direct('json', name))
    assert run.returncode == 0, run.stderr
    assert '"end"' in run.stdout and run.stdout.count('[\n') + run.stdout.count('{\n') == 899
    assert '\x1b' not in run.stdout


@pytest.mark.parametrize('shape', list(SHAPES))
@pytest.mark.skipif(sys.platform == 'win32', reason='Windows refuses the name')
def test_an_mcp_server_answers_a_deep_file_and_the_plain_one_after_it(folder, shape):
    from reveal import mcp_server
    for name in ('esc\x1b.json', 'plain.json'):
        (folder / name).write_text(SHAPES[shape], encoding='utf-8')
        answer = on_an_empty_stack(lambda: mcp_server.reveal_run(['json', name]))
        assert '"end"' in answer and 'recursion' not in answer, answer[:300]


@pytest.mark.skipif(sys.platform == 'win32', reason='Windows refuses the name')
def test_no_name_of_an_earlier_request_is_looked_for_in_a_later_one(folder):
    """An answer of a request that met no such name is the renderer's as it was made, not a copy of it."""
    from reveal import mcp_server
    (folder / 'esc\x1b.json').write_text('{"a": 1}', encoding='utf-8')
    assert r'"esc\033.json"' in mcp_server.reveal_run(['json', 'esc\x1b.json'])
    answer = {'file': 'plain.json', 'value': [1, {'a': 2}]}
    assert shown_names.shown_names(answer) is answer


def test_control_one_level_past_the_limit_is_refused_in_reveal_s_words(folder):
    from reveal.errors import InputParseError
    (folder / 'plain.json').write_text('[' * 901 + ']' * 901, encoding='utf-8')
    with pytest.raises(InputParseError, match='nested too deep'):
        on_an_empty_stack(lambda: reveal.query('json', 'plain.json'))
