"""A value option given blank, or twice with two different values, is an invalid request on every parser (BACK-3241,
BACK-3246).

``reveal check . --select B --select S`` kept the last and hid a finding, exit 0; with RANGE unset,
``reveal check . --changed "$RANGE"`` checked the whole tree; ``reveal a.py --grep "$TERM"`` printed the outline. The main
parser and the declared nouns refused some of these, each by its own list.

Every value option of every parser is tried, from the parser's own actions, so a new option or command is covered without
being listed. ``WAITING`` holds the cells a ruling has not settled; it must stay true, so a settled cell leaves it.
"""
import json

import pytest

from conftest import _run_reveal_in
from option_cells import options, samples, takes_value

from reveal.cli.invocation import COMMANDS
from reveal.cli.parser import create_argument_parser

pytestmark = [pytest.mark.cli, pytest.mark.expects_refusal]  # a retired option's row may answer first

# (command, option, what is given) -> the ruling it waits for (Rn: b06-options O1, section 5). '*' is every command.
WAITING = {
    ('check', '--select', 'twice'): 'R1', ('check', '--ignore', 'twice'): 'R1', ('health', '--select', 'twice'): 'R1',
    ('main', '--grep', 'space'): 'R5', ('main', '--name', 'space'): 'R5',
    ('*', '--fields', 'empty'): 'R6', ('*', '--fields', 'space'): 'R6',
    # Not in that list: 0.136 published "an empty --ignore still ignores nothing" (BACK-2886).
    ('*', '--ignore', 'empty'): 'BACK-2886', ('*', '--ignore', 'space'): 'BACK-2886',
}
# What each command is given to read, one request per kind of file the main parser's options are for.
TARGETS = {'main': [['a.py'], ['r.md'], ['n.conf'], ['.']], 'check': [['check', '.']], 'health': [['health', 'n.conf']]}
NOUNS = sorted(name for name, spec in COMMANDS.items() if spec.declared_adapter and name not in ('diff', 'help'))
# They write files or download, so their parsers are read and not run.
NOT_RUN = sorted(name for name, spec in COMMANDS.items() if not spec.declared_adapter and name not in TARGETS)


def _parser(command):
    return create_argument_parser('test') if command == 'main' else COMMANDS[command].load()[0]


def _cells(commands):
    """(command, option, given, words) of every value option: '', ' ' and two different valid values. A repeatable option
    takes several values, and one with a single valid word cannot be given two."""
    for command in commands:
        for spelling, action in options(_parser(command)):
            if not takes_value(action):
                continue
            yield command, spelling, 'empty', [f'{spelling}=']
            yield command, spelling, 'space', [f'{spelling}= ']
            values = samples(action)
            if len(values) == 2 and 'append' not in type(action).__name__.lower() and not getattr(action, 'repeatable', False):
                yield command, spelling, 'twice', [f'{spelling}={value}' for value in values]


def _params(commands):
    return [pytest.param(*cell, id=f'{cell[0]}-{" ".join(cell[3])}-{cell[2]}') for cell in _cells(commands)]


@pytest.fixture(scope='module')
def tree(tmp_path_factory):
    root = tmp_path_factory.mktemp('values')
    (root / 'a.py').write_text('def f(x):\n    try:\n        return x\n    except:\n        return None\n', encoding='utf-8')
    (root / 'r.md').write_text('---\ntitle: T\n---\n# H\n\n[a](http://x.com)\n', encoding='utf-8')
    (root / 'n.conf').write_text('server { listen 80; server_name x.com; }\n', encoding='utf-8')
    return root


def _waits(command, option, given):
    return WAITING.get((command, option, given)) or WAITING.get(('*', option, given))


@pytest.mark.parametrize('command,option,given,words', _params(TARGETS))
def test_a_blank_or_second_value_is_refused(tree, command, option, given, words):
    exits = {' '.join(request): _run_reveal_in(tree, *request, *words).returncode for request in TARGETS[command]}
    if _waits(command, option, given):
        assert option == '--fields' or 0 in exits.values() or 1 in exits.values(), f'{words} is refused now: take it out of WAITING'
    else:
        assert set(exits.values()) == {2}, exits


@pytest.mark.parametrize('command,option,given,words', _params(NOUNS))
def test_a_declared_noun_refuses_it_too(tree, command, option, given, words):
    """The nouns' binder refused all but one of these before, in its own words: the rule is the same on every command."""
    if not _waits(command, option, given):
        run = _run_reveal_in(tree, command, '.', *words)
        assert run.returncode == 2, (run.returncode, run.stdout[:200])


@pytest.mark.parametrize('command', NOT_RUN)
def test_a_command_not_run_here_has_the_same_parser_rule(command, capsys):
    parser = _parser(command)
    parsers = [parser] + [sub for action in parser._actions if isinstance(action.choices, dict) for sub in action.choices.values()]
    tried = 0
    for one in parsers:
        required = ['x' for action in one._actions if not action.option_strings and action.nargs is None and one is not parser]
        for spelling, action in options(one):
            if takes_value(action) and not _waits(command, spelling, 'empty'):
                tried += 1
                with pytest.raises(SystemExit) as refused:
                    one.parse_args([*required, f'{spelling}='])
                assert refused.value.code == 2 and f'{spelling} needs a value' in capsys.readouterr().err
    assert tried


@pytest.mark.parametrize('words,answer', [
    (['check', '.', '--severity', 'low', '--severity', 'low'], 1), (['check', '.', '--exclude', 'x', '--exclude', 'a.py'], 0),
    (['a.py', '--grep', 'f', '--grep', 'f'], 0), (['a.py', '--grep', '[ ]'], 0), (['check', '.', '--profile', 'security'], 0),
], ids=str)
def test_equal_values_are_one_and_a_repeatable_option_adds(tree, words, answer):
    assert _run_reveal_in(tree, *words).returncode == answer


def test_the_refusal_names_both_values_or_the_metavar(tree):
    twice = _run_reveal_in(tree, 'check', '.', '--profile', 'security', '--profile', 'maintenance')
    assert '--profile security and --profile maintenance; give it once' in twice.stderr
    blank = _run_reveal_in(tree, 'check', '.', '--changed', '')
    assert '--changed needs a value: --changed RANGE' in blank.stderr


@pytest.mark.parametrize('words', [['check', '.', '--profile='], ['a.py', '--sort='], ['health', 'n.conf', '--expiring-within=']], ids=' '.join)
def test_json_answers_with_the_invalid_request_document(tree, words):
    run = _run_reveal_in(tree, *words, '--format', 'json')
    document = json.loads(run.stdout)
    assert run.returncode == 2 and [error['code'] for error in document['meta']['errors']] == ['invalid_request']
    assert 'needs a value' in document['error']


def test_the_python_api_and_mcp_refuse_a_blank_search(tree, monkeypatch):
    from reveal import api, mcp_server
    from reveal.errors import RequestValidationError
    monkeypatch.chdir(tree)
    with pytest.raises(RequestValidationError, match='--grep needs a value'):
        api.analyze('a.py', grep='')
    assert '--grep needs a value' in str(mcp_server.reveal_grep('.', ''))  # it printed the directory tree
