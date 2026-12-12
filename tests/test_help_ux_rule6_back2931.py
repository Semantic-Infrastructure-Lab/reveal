"""BACK-2931: Help UX — hide retired flags on root --help and show noun options before
compact Shared options on every declared subcommand's --help (COMMAND_MODEL Rule 6)."""

import pytest

from conftest import _run_reveal_direct
from reveal.cli.invocation import COMMANDS
from reveal.cli.routing.declared import create_declared_parser

DECLARED = sorted(name for name, spec in COMMANDS.items() if spec.declared_adapter)


def test_root_help_hides_retired_flags_and_typed_format():
    result = _run_reveal_direct('--help')
    assert result.returncode == 0, result.stderr
    help_text = result.stdout
    for flag in ('--also-json', '--no-breadcrumbs', '--no-fallback', '--no-gitignore', '--verbose', '--hotspots'):
        assert flag not in help_text, f'plain reveal --help still advertises retired {flag}'
    assert '--format {text,json,grep}' in help_text
    assert 'Handled before argparse' not in help_text


@pytest.mark.parametrize('noun', DECLARED)
def test_declared_subcommand_help_shows_noun_options_before_shared_options(noun):
    text = create_declared_parser(noun).format_help()
    assert '\nShared options:\n' in text, f'reveal {noun} --help missing Shared options group'
    options_idx = text.index('\noptions:\n')
    shared_idx = text.index('\nShared options:\n')
    assert options_idx < shared_idx, f'reveal {noun} --help must list noun options before Shared options'
    shared_block = text[shared_idx:]
    assert '--format' in shared_block and '--output' in shared_block and '--perf' in shared_block
    assert 'Handled before argparse' not in text


@pytest.mark.parametrize('noun,own_flag', [
    ('calls', '--callers'),
    ('imports', '--importers'),
    ('metrics', '--view'),
    ('ast', '--where'),
    ('markdown', '--match'),
])
def test_noun_own_flags_appear_above_shared_options(noun, own_flag):
    text = create_declared_parser(noun).format_help()
    shared_idx = text.index('\nShared options:\n')
    assert own_flag in text[:shared_idx], f'{own_flag} should appear before Shared options in reveal {noun} --help'
