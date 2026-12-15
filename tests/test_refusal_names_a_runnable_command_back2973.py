"""What a retired spelling is told to use runs as printed (COMMAND_MODEL "Retirement notes"; BACK-2973, BACK-2974).

After the cut the refusal is the whole migration guide, so each test runs the command it names.
"""
import ast
import re
import shlex

import pytest

from conftest import _run_reveal_in
from reveal.cli import invocation
from reveal.cli.invocation import RETIREMENTS

DIRECTORY = 'project Ω & x'
ENCODED = 'project%20%CE%A9%20%26%20x'


@pytest.fixture
def tree(tmp_path):
    (tmp_path / DIRECTORY).mkdir()
    (tmp_path / DIRECTORY / 'a.py').write_text('def main():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'literal%20name').mkdir()
    (tmp_path / 'literal%20name' / 'b.py').write_text('x = 1\n', encoding='utf-8')
    return tmp_path


def _named(text):
    """The argv of the command a note or refusal says to use."""
    return shlex.split(re.search(r'; use (reveal .*)\.$', text.strip().splitlines()[-1]).group(1))[1:]


@pytest.mark.expects_refusal
@pytest.mark.parametrize('scheme', ['ast', 'calls', 'contracts', 'imports', 'markdown', 'metrics', 'overview', 'pack',
                                    'patches', 'surface'])
def test_the_refusal_of_an_encoded_path_names_a_command_that_answers(tree, monkeypatch, scheme):
    monkeypatch.setattr(invocation, 'REQUEST_STAGE', 'error')
    question = '?callers=main' if scheme == 'calls' else ''  # calls answers nothing without one
    refused = _run_reveal_in(tree, f'{scheme}://{ENCODED}{question}')
    assert refused.returncode == 2, refused.stderr
    argv = _named(refused.stderr)
    assert argv == [scheme, DIRECTORY, *(['--callers', 'main'] if question else [])]
    answer = _run_reveal_in(tree, *argv)
    assert answer.returncode == 0, (argv, answer.stderr)


def test_the_calls_example_quotes_its_path(tree):
    refused = _run_reveal_in(tree, 'calls', DIRECTORY)
    assert refused.returncode == 2
    example = next(line for line in refused.stderr.splitlines() if 'Example: ' in line).partition('reveal ')[2]
    assert shlex.split(example) == ['calls', DIRECTORY, '--callers', 'my_function']


@pytest.mark.expects_refusal
def test_an_existing_literal_percent_path_is_named_as_it_is(tree, monkeypatch):
    """Control: the raw spelling names a real directory, so it is the resource and is not decoded."""
    monkeypatch.setattr(invocation, 'REQUEST_STAGE', 'error')
    assert _named(_run_reveal_in(tree, 'overview://literal%20name').stderr) == ['overview', 'literal%20name']


@pytest.mark.expects_refusal
def test_a_path_that_does_not_exist_is_named_as_typed(tree, monkeypatch):
    monkeypatch.setattr(invocation, 'REQUEST_STAGE', 'error')
    assert _named(_run_reveal_in(tree, 'overview://no%20such').stderr) == ['overview', 'no%20such']


@pytest.mark.until_cut
def test_the_python_note_names_the_decoded_path(tree, monkeypatch):
    from reveal import api
    monkeypatch.chdir(tree)
    notes = [w['replacement'] for w in api.query(f'overview://{ENCODED}')['meta']['warnings']
             if w.get('code') == 'retired_spelling']
    assert [ast.literal_eval(note.removeprefix('api.query')) for note in notes] == [('overview', DIRECTORY)]


def _flags_of_its_own_noun(key, row):
    """(noun, flags) a row recommends for its own noun; a replacement that names another command is judged by its rows."""
    noun = key.partition(':')[2].partition('.')[0] if '.' in key else ''
    return noun, ([] if 'reveal ' in row.replacement else re.findall(r'(?<![\w-])--[a-z][a-z-]*', row.replacement))


def test_no_replacement_names_a_flag_that_itself_retires():
    retiring = {}
    for key, row in RETIREMENTS.items():
        noun, flags = _flags_of_its_own_noun(key, row)
        for flag in flags:
            rows = {f'flag:{flag}', f'flag:{noun}.{flag}', f'param:{noun}.{flag[2:]}'} & set(RETIREMENTS)
            rows = {name for name in rows if RETIREMENTS[name].stage != 'phase7' and name != key}
            if rows:
                retiring[key] = sorted(rows)
    assert retiring == {}
