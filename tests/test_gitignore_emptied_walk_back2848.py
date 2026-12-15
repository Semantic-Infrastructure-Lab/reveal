"""A walk that ``.gitignore`` emptied says so on every walking noun (BACK-2848, the BACK-2065/BACK-2834 class).

``reveal NOUN DIR`` where every file under DIR is gitignored answered a clean-looking zero on ast, check,
contracts, metrics and pack ("Files scanned: 0", "No supported files found", "Selected 0 of 0 files"), as if
the code did not exist. imports, markdown, overview, surface and calls already carried the shared
``scope_hidden`` warning (``path_utils.hidden_entries_warning``). This test holds every noun in the flag
ledger's ``WALKERS`` table to it, so a walking noun added later cannot answer a silent zero either: the answer
names the hidden entries, declines as not applicable, or does not exit 0.

Only ``.gitignore`` is held here; ``--exclude`` and ``REVEAL_IGNORE`` are held by
test_ignore_emptied_walk_back2851.py (Scott 2026-12-01: every cause, on every noun).
"""
import json
import subprocess

import pytest

from conftest import _run_reveal_direct
from reveal.cli.invocation import RETIREMENTS
from test_flag_ledger import WALKERS


@pytest.fixture(scope='module')
def hidden_tree(tmp_path_factory):
    root = tmp_path_factory.mktemp('ignored')
    subprocess.run(['git', 'init', '-q', str(root)], check=True)
    (root / '.gitignore').write_text('proj/\n', encoding='utf-8')
    (root / 'keep.txt').write_text('x\n', encoding='utf-8')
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


@pytest.mark.parametrize('name', [pytest.param(n, marks=pytest.mark.until_cut) if f'subcommand:{n}' in RETIREMENTS else n
                                  for n in sorted(WALKERS)])
def test_a_gitignore_emptied_walk_is_never_a_silent_zero(hidden_tree, name, monkeypatch):
    monkeypatch.chdir(hidden_tree)
    run = _run_reveal_direct(name, *_argv(hidden_tree, WALKERS[name]), '--format', 'json')
    if run.returncode != 0:
        return  # an invalid request or a failed analysis is not a clean zero
    doc = json.loads(run.stdout)
    warnings = [w.get('type') for w in doc.get('meta', {}).get('warnings', [])]
    assert doc.get('applicable') is False or 'scope_hidden' in warnings, (
        f'reveal {name} on a directory .gitignore hides answered exit 0 with no scope_hidden warning '
        f'(warnings: {warnings}): build it with path_utils.hidden_entries_warning from the walk\'s HiddenTally')
