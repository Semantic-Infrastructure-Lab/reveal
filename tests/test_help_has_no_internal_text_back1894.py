"""What users read from reveal carries no ticket id and no maintainer's own path (BACK-1894)."""

import re

import pytest

from conftest import _run_reveal_direct
from reveal.adapters.base import list_supported_schemes
from reveal.cli.invocation import COMMANDS, RETIREMENTS

_INTERNAL = re.compile(r'\bBACK-\d+|~/src/')


def _inventory(kind, names):
    """*names*, those with a RETIREMENTS row still answering marked for deletion at the cut."""
    return [pytest.param(name, marks=pytest.mark.until_cut)
            if (row := RETIREMENTS.get(f'{kind}:{name}')) and row.stage != 'error' else name for name in sorted(names)]


@pytest.mark.parametrize('command', _inventory('subcommand', COMMANDS))
def test_command_help_has_no_internal_text(command):
    result = _run_reveal_direct(command, '--help')
    text = result.stdout
    assert result.returncode == 0 and text, result.stderr
    assert _INTERNAL.findall(text) == []


@pytest.mark.parametrize('scheme', _inventory('scheme', list_supported_schemes()))
def test_schema_page_has_no_internal_text(scheme):
    result = _run_reveal_direct(f'help://schemas/{scheme}', '--format', 'json')
    text = result.stdout
    assert result.returncode == 0 and text, result.stderr
    assert _INTERNAL.findall(text) == []


def test_help_system_page_has_no_internal_text():
    result = _run_reveal_direct('help://help')
    assert result.returncode == 0 and _INTERNAL.findall(result.stdout) == []


@pytest.mark.parametrize('args', [(), ('--agent-help',), ('help://agent',)])
def test_the_first_screen_starts_with_the_product_not_a_markup_comment(args):
    result = _run_reveal_direct(*args)
    assert result.returncode == 0
    assert result.stdout.lstrip().startswith('Reveal '), result.stdout[:120]
