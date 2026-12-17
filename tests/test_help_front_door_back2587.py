"""BACK-2587, BACK-2939: the help front door lists the live adapters, counts them, and names no retired one.

``reveal help://`` listed architecture/classify/depends/deps/hotspots/stats/testability/trace as ordinary
Beta adapters with their pre-retirement descriptions, and the README claimed 34 adapters when 26 are live. The
retired nouns are removed at the cut (their adapters are deleted), so each view lists the live ones only.
"""

import contextlib
import io
import re
import subprocess
import sys

import pytest

from reveal.adapters.base import list_public_schemes
from reveal.cli.invocation import RETIREMENTS


def _reveal(*args):
    proc = subprocess.run([sys.executable, '-m', 'reveal', *args], capture_output=True, text=True,
                          encoding='utf-8', timeout=120)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


RETIRED = sorted(key.split(':', 1)[1] for key in RETIREMENTS if key.startswith('scheme:'))


@pytest.fixture(scope='module')
def live_count():
    return len(list_public_schemes())


def test_there_are_retired_schemes_to_leave_out():
    assert {'architecture', 'depends', 'deps', 'stats', 'trace'} <= set(RETIRED)  # the positive control


def test_topic_index_lists_no_retired_scheme_at_all(live_count):
    out = _reveal('help://')
    assert 'Retired adapters' not in out and 'retired' not in out.partition('## 📄 STATIC GUIDES')[0].lower()
    assert f'### URI Adapters ({live_count})' in out
    for scheme in RETIRED:
        assert f'  {scheme}://' not in out, f'{scheme}:// listed'
        assert f'reveal help://{scheme}\n' not in out, f'a details line points at removed {scheme}://'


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
    for scheme in RETIRED:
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
    # BACK-3029: one line each; sessions point at the recipes, not at the full adapter list.
    assert {row['want']: row['use'] for row in other} == {
        'Other resources: hosting operations': 'help://adapters',
        'Other resources: Claude and Codex sessions': 'help://examples/sessions'}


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
