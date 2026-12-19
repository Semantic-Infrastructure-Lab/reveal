"""BACK-3053: help pages say how each adapter is asked; BACK-3052: the ops schemes say they move to reveal-ops (D13).

help://adapters headed every registered scheme as ``## ast://`` under "URI Adapters", though an analysis-only noun's
scheme:// request was removed (D20); ``health --help`` offered ``./src``, a code path health refuses; and nothing an agent
reads said the hosting-ops schemes ship outside the 1.0 freeze on their way to a separate package.
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct

DOCS = Path(__file__).resolve().parent.parent / 'reveal' / 'docs' / 'adapters'
OPS_GUIDES = ['SSL_ADAPTER_GUIDE', 'DOMAIN_ADAPTER_GUIDE', 'MYSQL_ADAPTER_GUIDE', 'CPANEL_ADAPTER_GUIDE',
              'AUTOSSL_ADAPTER_GUIDE', 'LETSENCRYPT_ADAPTER_GUIDE', 'NGINX_GUIDE']


def test_each_entry_says_how_it_is_asked():
    adapters = json.loads(_run_reveal_direct('help://adapters', '--format', 'json').stdout)['adapters']
    assert {s for s, e in adapters.items() if e['form'] == 'command'} == {
        'ast', 'calls', 'contracts', 'imports', 'markdown', 'metrics', 'overview', 'pack', 'patches', 'surface'}
    assert adapters['git']['form'] == adapters['ssl']['form'] == 'uri'


@pytest.mark.parametrize('page', ['help://adapters', 'help://schemas/all'])
def test_a_command_noun_is_headed_by_its_command(page):
    out = _run_reveal_direct(page).stdout
    assert '## reveal ast' in out and '## ast://' not in out
    assert '## git://' in out  # a resource scheme keeps its URI heading


def test_the_ops_group_says_it_moves_to_reveal_ops():
    assert 'reveal-ops' in next(line for line in _run_reveal_direct('help://adapters').stdout.splitlines()
                                if line.startswith('# Hosting'))


@pytest.mark.parametrize('guide', OPS_GUIDES)
def test_each_ops_guide_says_it_moves(guide):
    assert '**Moving to reveal-ops.**' in (DOCS / f'{guide}.md').read_text(encoding='utf-8')


def test_a_core_guide_does_not():
    """Control: the note is about the ops family only."""
    assert 'reveal-ops' not in (DOCS / 'SQLITE_ADAPTER_GUIDE.md').read_text(encoding='utf-8')


def test_health_help_offers_no_code_path():
    out = _run_reveal_direct('health', '--help').stdout
    assert './src' not in out and 'reveal health --stdin' in out
