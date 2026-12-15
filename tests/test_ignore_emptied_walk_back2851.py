"""A walk that ``REVEAL_IGNORE`` or ``--exclude`` emptied says so on every walking noun (BACK-2851).

Scott 2026-12-01 (BACK-2851, option A): every actionable cause of an emptied walk is disclosed, on every noun,
through the shared default (``path_utils.hidden_entries_warning``). Markdown alone disclosed ``.gitignore`` only,
on the reasoning that the caller typed the other two; ``REVEAL_IGNORE`` and config ``ignore:`` are set once, out
of sight of the command, which is where an empty answer misleads most. BACK-2848's test holds the ``.gitignore``
cause over the flag ledger's ``WALKERS``; this one holds the other two, so no noun can opt out again.

Conformance rule 14 still compares the two spellings' reports: each names its own source (``causes``,
``hidden``, ``message``), as ``scope.hidden.by_cause`` already did, and the comparison leaves those fields out
while keeping the warning's type and count (Scott 2026-12-01, the same ruling).
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal.cli.invocation import RETIREMENTS
from test_flag_ledger import WALKERS

_PATTERNS = '*.py,*.md'
_CURRENT = [n for n in sorted(WALKERS) if f'subcommand:{n}' not in RETIREMENTS]
_WALKS = _CURRENT + [pytest.param(n, marks=pytest.mark.until_cut) for n in sorted(set(WALKERS) - set(_CURRENT))]


@pytest.fixture(scope='module')
def code_tree(tmp_path_factory):
    root = tmp_path_factory.mktemp('ignorable')
    proj = root / 'proj'
    (proj / 'many').mkdir(parents=True)
    (proj / 'tests').mkdir()
    (proj / 'app.py').write_text('import os\n\n\ndef main():\n    return helper()\n\n\ndef helper():\n'
                                 '    return os.getenv("X")\n', encoding='utf-8')
    (proj / 'many' / 'lib.py').write_text('def lib():\n    return 1\n', encoding='utf-8')
    (proj / 'tests' / 'test_app.py').write_text('from unittest import mock\n\n\ndef test_main():\n'
                                                '    with mock.patch("os.getenv"):\n        pass\n', encoding='utf-8')
    (proj / 'doc.md').write_text('---\ntype: guide\n---\n# Title\n\n[link](other.md)\n', encoding='utf-8')
    return root


def _argv(root, args):
    return [str(root / a) if a == 'proj' or a.startswith('proj/') else a for a in args]


def _assert_disclosed(run, name, cause):
    if run.returncode != 0:
        return  # an invalid request (a noun without --exclude) or a failed analysis is not a clean zero
    doc = json.loads(run.stdout)
    hidden = [w for w in doc.get('meta', {}).get('warnings', []) if w.get('type') == 'scope_hidden']
    # One warning per walk: diff walks two sides and warns per side (field left/right), each naming its cause.
    assert doc.get('applicable') is False or (hidden and all(w['causes'] == [cause] for w in hidden)), (
        f'reveal {name} on a directory {cause} emptied answered exit 0 without a scope_hidden warning naming '
        f'{cause} (got {hidden}): build it with path_utils.hidden_entries_warning from the walk\'s HiddenTally')


@pytest.mark.parametrize('name', _WALKS)
def test_a_reveal_ignore_emptied_walk_names_its_cause(code_tree, name, monkeypatch):
    monkeypatch.chdir(code_tree)
    monkeypatch.setenv('REVEAL_IGNORE', _PATTERNS)
    _assert_disclosed(_run_reveal_direct(name, *_argv(code_tree, WALKERS[name]), '--format', 'json'),
                      name, 'reveal_ignore')


@pytest.mark.parametrize('name', _WALKS)
def test_an_exclude_emptied_walk_names_its_cause(code_tree, name, monkeypatch):
    monkeypatch.chdir(code_tree)
    excludes = [arg for pattern in _PATTERNS.split(',') for arg in ('--exclude', pattern)]
    _assert_disclosed(_run_reveal_direct(name, *_argv(code_tree, WALKERS[name]), *excludes, '--format', 'json'),
                      name, 'exclude')


def test_the_inventory_is_not_vacuous(code_tree, monkeypatch):
    """Positive control: a non-zero exit returns early above, so most nouns must actually answer here."""
    monkeypatch.chdir(code_tree)
    monkeypatch.setenv('REVEAL_IGNORE', _PATTERNS)
    answered = [name for name in _CURRENT
                if _run_reveal_direct(name, *_argv(code_tree, WALKERS[name]), '--format', 'json').returncode == 0]
    assert len(answered) >= 12, f'only {len(answered)} of {len(_CURRENT)} walking nouns answered: {answered}'
