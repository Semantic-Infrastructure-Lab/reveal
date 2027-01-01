"""A blank positional is an invalid request on every command, not the default target (BACK-3540).

``reveal imports "$DIR"`` with DIR unset scanned the current folder, exit 0, while ``reveal check ""`` exited 2. A lone
space exited 2 only because nothing had that name: Windows drops it and would read the current folder, so the fixture
holds a folder named with a space, which gives every platform something to answer from.

Every command that takes a positional is tried, from its own parser, so a new command is covered without being listed.
"""
import json
import subprocess
import sys

import pytest

from conftest import _run_reveal_in
from reveal import api, mcp_server
from reveal.cli.invocation import COMMANDS
from reveal.cli.parser import create_argument_parser
from reveal.errors import RequestValidationError

pytestmark = pytest.mark.cli

BLANKS = [pytest.param('', id='empty'), pytest.param(' ', id='space'), pytest.param('\t', id='tab')]
# What a command needs beside its target before it answers at all, so the refusal seen is the target's.
QUESTION = {'calls': ['--callers', 'f']}


def _positionals(command):
    parser = create_argument_parser('test') if command == 'main' else COMMANDS[command].load()[0]
    return [action for action in parser._actions if not action.option_strings]


# `dev`'s one positional is a subcommand word, which argparse checks against its choices; `offline` takes none.
TARGETED = sorted(name for name in COMMANDS if any(action.choices is None for action in _positionals(name)))
OPTIONAL = [name for name in TARGETED if COMMANDS[name].declared_adapter and _positionals(name)[0].nargs == '?']


@pytest.fixture(scope='module')
def tree(tmp_path_factory):
    root = tmp_path_factory.mktemp('blank')
    (root / 'a.py').write_text('import os\n\n\ndef f():\n    return os.sep\n', encoding='utf-8')
    subprocess.run(['git', 'init', '-q', str(root)], check=True, timeout=60)
    if sys.platform != 'win32':
        (root / ' ').mkdir()
        (root / ' ' / 'b.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    return root


def _word(command):
    action = _positionals(command)[0]
    return (action.metavar or action.dest).upper()


def test_the_nouns_are_covered():
    assert {'imports', 'git', 'env', 'check', 'health', 'diff'} <= set(TARGETED)
    assert {'imports', 'overview', 'env', 'claude'} <= set(OPTIONAL)


@pytest.mark.parametrize('blank', BLANKS)
@pytest.mark.parametrize('command', TARGETED)
def test_a_blank_target_is_refused(tree, command, blank):
    run = _run_reveal_in(tree, command, blank, *QUESTION.get(command, []), '--format', 'json')
    assert run.returncode == 2, run.stdout[:300]
    answer = json.loads(run.stdout)
    assert [error['code'] for error in answer['meta']['errors']] == ['invalid_request']
    assert answer['error'] == f'{_word(command)} is blank: give it a value'


@pytest.mark.parametrize('command', OPTIONAL)
def test_control_a_target_left_out_is_still_the_default(tree, command):
    run = _run_reveal_in(tree, command, *QUESTION.get(command, []), '--format', 'json')
    assert 'is blank' not in run.stdout + run.stderr
    if command not in ('claude', 'codex', 'patches'):  # what they read is the machine's own, or tests
        assert run.returncode == 0, run.stderr[:300]


@pytest.mark.parametrize('blank', BLANKS)
@pytest.mark.parametrize('sides', [lambda blank: [blank, 'a.py'], lambda blank: ['a.py', blank]], ids=['left', 'right'])
def test_either_side_of_a_diff(tree, sides, blank):
    run = _run_reveal_in(tree, 'diff', *sides(blank))
    assert run.returncode == 2 and 'is blank: give it a value' in run.stderr, run.stderr


@pytest.mark.parametrize('blank', BLANKS)
def test_check_does_not_fall_back_to_the_folder_a_range_defaults_to(tree, blank):
    run = _run_reveal_in(tree, 'check', blank, '--changed', 'HEAD')
    assert run.returncode == 2 and 'PATH is blank' in run.stderr, run.stderr


@pytest.mark.parametrize('blank', BLANKS)
@pytest.mark.parametrize('rest', [[], ['f'], ['--grep', 'f']], ids=['outline', 'element', 'grep'])
def test_a_path_read(tree, rest, blank):
    run = _run_reveal_in(tree, blank, *rest)
    assert run.returncode == 2 and 'PATH is blank' in run.stderr, run.stdout[:300] + run.stderr[-300:]


@pytest.mark.parametrize('blank', BLANKS)
@pytest.mark.parametrize('options', [[], ['--view', 'boundary'], ['--format', 'json']], ids=['read', 'view', 'json'])
def test_a_blank_element_is_refused_and_not_the_outline(tree, options, blank):
    """``reveal a.py "$NAME"`` with NAME unset printed the whole outline, exit 0."""
    run = _run_reveal_in(tree, 'a.py', blank, *options)
    assert run.returncode == 2, run.stdout[:300]
    if options[-1:] == ['json']:
        answer = json.loads(run.stdout)
        assert answer['error'] == 'ELEMENT is blank: give it a value'
        assert [error['code'] for error in answer['meta']['errors']] == ['invalid_request']
    else:
        assert 'ELEMENT is blank: give it a value' in run.stderr and run.stdout == ''


@pytest.mark.parametrize('blank', BLANKS)
def test_a_blank_element_in_python_and_mcp(tree, monkeypatch, blank):
    monkeypatch.chdir(tree)
    with pytest.raises(RequestValidationError, match='ELEMENT is blank: give it a value'):
        api.element('a.py', blank)
    assert 'ELEMENT is blank: give it a value' in mcp_server.reveal_element('a.py', blank)


def test_control_an_element_left_out_is_the_outline_and_a_named_one_is_read(tree):
    outline, read = _run_reveal_in(tree, 'a.py'), _run_reveal_in(tree, 'a.py', 'f')
    assert (outline.returncode, read.returncode) == (0, 0)
    assert 'Functions (1)' in outline.stdout and 'return os.sep' in read.stdout


@pytest.mark.parametrize('blank', BLANKS)
def test_the_python_api_and_mcp(tree, monkeypatch, blank):
    monkeypatch.chdir(tree)
    for ask in (lambda: api.query('imports', blank), lambda: api.query('env', blank), lambda: api.analyze(blank),
                lambda: api.element(blank, 'f'), lambda: api.check(blank)):
        with pytest.raises(RequestValidationError, match='is blank: give it a value'):
            ask()
    assert 'PATH is blank' in mcp_server.reveal_run(['imports', blank])
    assert mcp_server.reveal_structure(blank).startswith('[reveal error: ')  # a tool may look for the path first


@pytest.mark.parametrize('uri', ['git://', 'env://', 'help://'])
def test_control_a_uri_that_names_no_resource_is_its_default(tree, uri):
    """``env://`` is every variable: nothing was given blank there."""
    run = _run_reveal_in(tree, uri)
    assert run.returncode == 0, run.stderr[:300]


def test_control_a_folder_named_with_a_space_is_reached_by_its_path(tree):
    if sys.platform == 'win32':
        pytest.skip('Windows has no folder named with a lone space')
    run = _run_reveal_in(tree, 'ast', './ ', '--format', 'json')
    assert run.returncode == 0 and 'b.py' in run.stdout, run.stderr[:300]
