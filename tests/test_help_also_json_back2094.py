"""BACK-2094: a command's --help lists --also-json only when the command writes it.

`reveal health` and `reveal review` inherit the global output options, so their help listed
--also-json (with text saying it works with `check` and declared adapter commands only)
while both rejected it with exit 2. Whether a command takes the option is one declaration,
which the rejection and the help both read.
"""

import pytest

from conftest import _run_reveal_direct
from reveal.cli.invocation import COMMANDS, RETIREMENTS

REJECTING = ('health', 'review')
HONORING = ('check',)


def _help(*command):
    result = _run_reveal_direct(*command, '--help')
    assert result.returncode == 0, result.stderr
    return result.stdout


def _assert_help_does_not_list_the_option(name):
    assert '--also-json' not in _help(name), f'reveal {name} --help advertises an option it rejects'


def test_help_of_a_rejecting_command_does_not_list_the_option():
    _assert_help_does_not_list_the_option('health')


@pytest.mark.until_cut
def test_help_of_the_retiring_rejecting_command_does_not_list_the_option():
    _assert_help_does_not_list_the_option('review')


@pytest.mark.until_cut
@pytest.mark.parametrize('name', REJECTING)
def test_rejection_is_unchanged(name, tmp_path):
    (tmp_path / 'm.py').write_text('X = 1\n', encoding='utf-8')
    result = _run_reveal_direct(name, tmp_path, '--also-json', tmp_path / 'out.json')
    assert result.returncode == 2
    assert f'--also-json is not supported by reveal {name}' in result.stderr
    assert not (tmp_path / 'out.json').exists()


@pytest.mark.parametrize('name', HONORING)
def test_help_of_a_command_that_writes_it_still_lists_it(name):
    """Negative control: check (the one non-declared command that writes the artifact) keeps the
    option and its text."""
    text = _help(name)
    assert '--also-json PATH' in text
    assert 'A write that fails exits 3' in text


def test_a_declared_noun_hides_it_from_help():
    assert '--also-json' not in _help('overview')


@pytest.mark.until_cut
def test_a_declared_noun_hides_it_from_help_and_still_writes_it(tmp_path):
    """Moved from HONORING (BACK-2755): --also-json has a note-stage row (flag:--also-json, replaced by
    --output json=PATH), and a declared noun's usage and --help list only canonical flags, so overview's
    help no longer lists it; the flag still writes the artifact, with its note."""
    assert '--also-json' not in _help('overview')
    (tmp_path / 'm.py').write_text('X = 1\n', encoding='utf-8')
    result = _run_reveal_direct('overview', tmp_path, '--also-json', tmp_path / 'out.json')
    assert result.returncode == 0, result.stderr
    assert (tmp_path / 'out.json').exists() and 'use --output json=PATH' in result.stderr


def test_the_main_help_hides_it():
    assert '--also-json' not in _run_reveal_direct('--help').stdout


@pytest.mark.until_cut
def test_the_main_help_hides_it_as_retired_while_help_all_lists_it():
    """BACK-2931: plain reveal --help hides retired flags (--also-json -> --output json=PATH),
    matching declared nouns; --help-all / full_help keeps listing it until the cut."""
    assert '--also-json' not in _run_reveal_direct('--help').stdout
    assert '--also-json PATH' in _run_reveal_direct('--help-all').stdout


def test_one_declaration_decides_help_and_rejection():
    """Every command's help lists the option exactly when its spec says it writes it, except a declared noun, whose
    help hides it as a note-stage legacy flag (BACK-2755)."""
    for name, spec in COMMANDS.items():
        retired = RETIREMENTS.get(f'subcommand:{name}')
        if retired is not None and retired.stage == 'error':  # refused: it has no help to read
            continue
        listed = '--also-json' in _help(name)
        expected = spec.also_json and not spec.declared_adapter
        assert listed == expected, f'reveal {name}: help lists the option={listed}, expected {expected}'
