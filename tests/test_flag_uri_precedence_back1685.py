"""BACK-1685: a flag the URI overrides says so, instead of "not supported by this adapter".

`reveal "ast://DIR?sort=name" --sort complexity` printed "--sort has no effect on ast:// queries --
not supported by this adapter", yet `--sort` works on ast:// when the URI has no `sort=`. The flag is
supported; the URI's own value wins, and the note now names it.
"""
import subprocess
import sys

import pytest

pytestmark = pytest.mark.component


@pytest.fixture
def tree(tmp_path):
    (tmp_path / 'm.py').write_text(
        'def a():\n    pass\n\n\ndef b(x):\n    if x:\n        return 1\n    return 0\n', encoding='utf-8')
    return tmp_path


def _reveal(tree, *argv):
    """stderr of `reveal <argv>` run inside *tree*."""
    proc = subprocess.run([sys.executable, '-m', 'reveal', *argv],
                          capture_output=True, text=True, encoding='utf-8', cwd=tree)
    return proc.stderr


def test_the_flag_alone_is_supported_and_prints_no_note(tree):
    assert 'Note:' not in _reveal(tree, 'ast', '.', '--sort=-lines')


def test_a_flag_the_adapter_does_not_support_keeps_its_own_note(tree):
    """Control: a flag the noun does not take is rejected naming its controls (BACK-2654 rule 3; was a note)."""
    err = _reveal(tree, 'ast', '.', '--since', '1.day')
    assert "unsupported control '--since'; supported controls: --where, " in err
