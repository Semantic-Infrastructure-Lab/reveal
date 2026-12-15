"""BACK-2587: the help front door tells live adapters from retired ones, and counts only the live ones.

``reveal help://`` listed architecture/classify/depends/deps/hotspots/stats/testability/trace as ordinary
Beta adapters with their pre-retirement descriptions, while ``--adapters`` had a "Retired adapters"
section, and the README claimed 34 adapters when 26 are live. Each view now agrees.
"""

import contextlib
import io
import re
import subprocess
import sys

import pytest

from reveal.adapters.base import list_public_schemes
from reveal.cli.handlers.introspection import retired_schemes


def _reveal(*args):
    proc = subprocess.run([sys.executable, '-m', 'reveal', *args], capture_output=True, text=True,
                          encoding='utf-8', timeout=120)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


@pytest.fixture(scope='module')
def live_count():
    retired = retired_schemes()
    return len([s for s in list_public_schemes() if s not in retired])


def test_there_are_retired_adapters_to_separate():
    assert retired_schemes()  # the positive control: the assertions below are not vacuous


def test_topic_index_lists_retired_adapters_apart_from_live_ones(live_count):
    out = _reveal('help://')
    live_part, _, retired_part = out.partition('### Retired adapters')
    assert retired_part, 'the topic index has no Retired adapters section'
    assert f'### URI Adapters ({live_count})' in live_part
    registered = set(list_public_schemes())
    for scheme, row in retired_schemes().items():
        if scheme not in registered:  # python:// is removed outright: no adapter left to list
            continue
        assert f'  {scheme}://' not in live_part, f'{scheme}:// listed as live'
        assert f'  {scheme}://      - Use {row.replacement}' in retired_part


@pytest.mark.until_cut  # --adapters retires to help://adapters, counted by the next test
def test_adapters_header_counts_live_adapters_only(live_count):
    assert f'Registered Adapters ({live_count})' in _reveal('--adapters')


def test_help_adapters_summary_counts_live_adapters_only(live_count):
    assert f'# URI Adapters ({live_count} total)' in _reveal('help://adapters')


def test_quick_help_has_one_gap_row_and_no_internal_adapter(monkeypatch):
    """Every noun is on help://quick's ladder or in a row (BACK-1055), so the page prints no gap row; drop two rows
    to force one: it is one row, and it names no internal adapter (reveal:// is unnamed in the curated rows too)."""
    from reveal.adapters.help import HelpAdapter
    from reveal.rendering.adapters.help import _render_help_quick
    assert 'not named above' not in _reveal('help://quick')
    monkeypatch.setattr(HelpAdapter, '_CURATED_DECISION_TREE',
                        [row for row in HelpAdapter._CURATED_DECISION_TREE if row['noun'] not in ('json', 'pack')])
    page = HelpAdapter().get_element('quick')
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        _render_help_quick(page)
    rows = [line for line in buffer.getvalue().splitlines() if 'not named above' in line]
    assert len(rows) == 1
    named = rows[0].split('not named above:')[1].split('→')[0]
    assert 'json' in named and 'pack' in named
    assert not re.search(r'\breveal\b(?=,|\s+→|$)', named)


def test_limit_and_sort_help_name_no_retired_adapter():
    out = _reveal('--help')
    flags = out[out.index('--sort FIELD'):out.index('--since DATE')]
    assert '--limit N' in flags  # the slice holds both flags
    for scheme in retired_schemes():
        assert not re.search(rf'\b{scheme}\b', flags), scheme


def test_first_screen_routes_code_before_other_resources():
    from reveal.adapters.help import HelpAdapter
    from reveal.cli.handlers.introspection import OPS_SCHEMES
    page = HelpAdapter().get_element('quick')
    commands = '\n'.join(row['cmd'] for row in page['commands'])
    for scheme in (*OPS_SCHEMES, 'claude', 'codex'):
        assert f'{scheme}://' not in commands
    for noun in ('overview', 'calls', 'imports', 'metrics', 'check'):
        assert f'reveal {noun} ' in commands
    other = [row for row in page['decision_tree'] if row['want'].startswith('Other resources')]
    assert len(other) == 2
    assert all(row['use'] == 'help://adapters' for row in other)


def test_help_subcommands_teach_current_names_only():
    from reveal.cli.invocation import RETIREMENTS
    out = _reveal('--help')
    for key in RETIREMENTS:
        if key.startswith('subcommand:'):
            assert not re.search(rf'^\s+reveal {key.split(":", 1)[1]}\b', out, re.MULTILINE)


def test_unknown_scheme_lists_core_and_points_to_other_adapters():
    proc = subprocess.run([sys.executable, '-m', 'reveal', 'missingzz://'],
                          capture_output=True, text=True, encoding='utf-8')
    assert proc.returncode == 2
    assert 'calls://' in proc.stderr
    assert 'ssl://' not in proc.stderr and 'reveal://' not in proc.stderr
    assert 'help://adapters' in proc.stderr
