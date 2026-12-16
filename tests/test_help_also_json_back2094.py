"""BACK-2094: a command's --help lists --also-json only when the command writes it.

`reveal health` inherits the global output options, so its help listed
--also-json (with text saying it works with `check` and declared adapter commands only)
while it rejected it with exit 2. Whether a command takes the option is one declaration,
which the rejection and the help both read.
"""

import pytest

from conftest import _run_reveal_direct
from reveal.cli.invocation import COMMANDS, RETIREMENTS

HONORING = ('check',)


def _help(*command):
    result = _run_reveal_direct(*command, '--help')
    assert result.returncode == 0, result.stderr
    return result.stdout


def _assert_help_does_not_list_the_option(name):
    assert '--also-json' not in _help(name), f'reveal {name} --help advertises an option it rejects'


def test_help_of_a_rejecting_command_does_not_list_the_option():
    _assert_help_does_not_list_the_option('health')


@pytest.mark.parametrize('name', HONORING)
def test_help_of_a_command_that_writes_it_lists_the_current_spelling(name):
    """check (the one non-declared command that writes the artifact) refuses --also-json since the cut (its
    flag:--also-json row is at the error stage), so its help lists only the replacement, --output json=PATH
    (BACK-2961)."""
    text = _help(name)
    assert '--also-json' not in text
    assert '--output FORMAT[=PATH]' in text and 'json=PATH' in text


def test_a_declared_noun_hides_it_from_help():
    assert '--also-json' not in _help('overview')


def test_the_main_help_hides_it():
    assert '--also-json' not in _run_reveal_direct('--help').stdout


def test_one_declaration_decides_help_and_rejection():
    """No command's help lists the option: a declared noun hides it as a retired flag (BACK-2755), and since the cut
    the row is at the error stage, so check hides it too (BACK-2961). While the row only noted, a command listed it
    exactly when its spec said it writes it."""
    assert RETIREMENTS['flag:--also-json'].stage == 'error'
    for name in COMMANDS:
        retired = RETIREMENTS.get(f'subcommand:{name}')
        if retired is not None and retired.stage == 'error':  # refused: it has no help to read
            continue
        assert '--also-json' not in _help(name), f'reveal {name}: help lists a removed option'
