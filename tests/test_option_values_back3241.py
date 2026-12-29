"""A value option given blank, or twice with two different values, is an invalid request on every parser (BACK-3241,
BACK-3246).

``reveal check . --select B --select S`` kept the last and hid a finding, exit 0; with RANGE unset,
``reveal check . --changed "$RANGE"`` checked the whole tree; ``reveal a.py --grep "$TERM"`` printed the outline. The main
parser and the declared nouns refused some of these, each by its own list.

Every value option of every parser is tried, from the parser's own actions, so a new option or command is covered without
being listed. ``WAITING`` holds the cells a ruling has not settled; it must stay true, so a settled cell leaves it.
A rule selection is not a setting: ``--select`` and ``--ignore`` given again add to it, as ``--exclude`` does (R1).
"""
import json

import pytest

from conftest import _run_reveal_in
from option_cells import options, samples, takes_value

from reveal.cli.invocation import COMMANDS
from reveal.cli.parser import create_argument_parser

pytestmark = [pytest.mark.cli, pytest.mark.expects_refusal]  # a retired option's row may answer first

# (command, option, what is given) -> why it answers. '*' is every command.
WAITING = {
    # 0.136 published "an empty --ignore still ignores nothing" (BACK-2886).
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
        assert 0 in exits.values() or 1 in exits.values(), f'{words} is refused now: take it out of WAITING'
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


def _found(tree, *words):
    run = _run_reveal_in(tree, 'check', 'a.py', *words, '--format', 'json')
    assert run.returncode in (0, 1), run.stderr
    return run.returncode, sorted(d['rule_code'] for d in json.loads(run.stdout)['detections'])


@pytest.mark.parametrize('repeated,joined', [
    (['--select', 'B', '--select', 'S'], ['--select', 'B,S']), (['--select', 'S', '--select', 'B'], ['--select', 'S,B']),
    (['--ignore', 'B', '--ignore', 'S'], ['--ignore', 'B,S']), (['--ignore', 'S', '--ignore', 'B'], ['--ignore', 'S,B']),
    (['--ignore', 'B', '--ignore', ''], ['--ignore', 'B']), (['--ignore', '', '--ignore', 'S'], ['--ignore', 'S']),
], ids=' '.join)
def test_a_repeated_rule_selection_combines(tree, repeated, joined):
    """The last one won: ``--select B --select S`` ran S alone and exited 0 on a file with a B finding."""
    assert _found(tree, *repeated) == _found(tree, *joined)


@pytest.mark.parametrize('command', ['check', 'health'])
def test_every_parser_with_a_rule_selection_combines_it(command):
    parsed = _parser(command).parse_args(['--select', 'B', '--select', 'S,C'])
    assert parsed.select == 'B,S,C'


def test_the_fixture_has_a_finding_a_selection_can_lose(tree):
    code, rules = _found(tree, '--select', 'B')
    assert code == 1 and rules and _found(tree, '--select', 'S') == (0, [])


@pytest.mark.parametrize('words', [['calls', '.', '--callers', 'f', '--fields=,'], ['ast', 'a.py', '--fields=, ,', '--format', 'json'],
                                   ['.', '--ext=,'], ['.', '--files', '--ext= , ']], ids=' '.join)
def test_a_list_of_nothing_is_blank(tree, words):
    run = _run_reveal_in(tree, *words)
    assert run.returncode == 2 and 'needs a value' in run.stdout + run.stderr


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


@pytest.mark.parametrize('blank', ['', ' '])
def test_the_python_api_and_mcp_refuse_a_blank_search(tree, monkeypatch, blank):
    from reveal import api, mcp_server
    from reveal.errors import RequestValidationError
    monkeypatch.chdir(tree)
    with pytest.raises(RequestValidationError, match='--grep needs a value'):
        api.analyze('a.py', grep=blank)
    assert '--grep needs a value' in str(mcp_server.reveal_grep('.', blank))  # it printed the directory tree
