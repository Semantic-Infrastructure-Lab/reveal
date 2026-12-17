"""A command a hint suggests keeps a path with a space, ``&`` or parentheses as one shell word (BACK-2978).

``reveal my dir (a)&b/m.py A.dup`` was printed for a path ``my dir (a)&b/m.py``: pasted, it is a syntax error. Each
hint below prints its command with the path (and the element) shell-quoted, so ``shlex.split`` of the printed command
gives back the path as one argument.
"""
import shlex

import pytest

from conftest import _run_reveal_direct

NAME = 'my dir (a)&b'


@pytest.fixture
def tree(tmp_path, monkeypatch):
    root = tmp_path / NAME
    root.mkdir()
    (root / 'm.py').write_text('def dup():\n    pass\n\n\nclass A:\n    def dup(self):\n        pass\n', encoding='utf-8')
    (root / 'n.md').write_text('# T\n\ntext\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return root


def _commands(result):
    """Every ``reveal ...`` command a hint printed, split as a shell reads it."""
    found = []
    for line in (result.stdout + result.stderr).splitlines():
        for marker in ('reveal ',):
            at = line.find(marker)
            while at != -1:
                text = line[at:]
                for stop in ('   #', '  #', '   Search', '    (', ' (line', ')  ', '   '):
                    cut = text.find(stop, 1)
                    if cut != -1:
                        text = text[:cut]
                try:
                    found.append(shlex.split(text.rstrip(') ')))
                except ValueError:
                    found.append(['<unparsable>', text])
                at = line.find(marker, at + 1)
    return found


def _spells(commands, path):
    return [c for c in commands if len(c) > 1 and c[0] == 'reveal' and c[1].split(':')[0] == path]


@pytest.mark.parametrize('args, path', [
    ((f'{NAME}/m.py', 'dup'), f'{NAME}/m.py'),                         # ambiguity note: pick one definition
    ((f'{NAME}/m.py', 'nosuchname'), f'{NAME}/m.py'),                  # element not found: --grep hint
    ((f'{NAME}/n.md', '--section', 'Nope'), f'{NAME}/n.md'),           # markdown heading hint
    ((f'{NAME}/m.py', '--breadcrumbs', 'on'), f'{NAME}/m.py'),         # structure breadcrumbs: Next
    ((f'{NAME}/m.py', '--lines', '3-5'), f'{NAME}/m.py'),              # the ghost --lines flag
    ((f'{NAME}/zzz.py:10',), f'{NAME}/zzz.py'),                        # line extraction on a missing file
])
def test_a_suggested_command_keeps_the_path_one_word(tree, args, path):
    result = _run_reveal_direct(*args)
    commands = _commands(result)
    assert not [c for c in commands if c[0] == '<unparsable>'], commands
    assert _spells(commands, path), (commands, result.stdout, result.stderr)
    assert not [c for c in commands if len(c) > 1 and c[1] == 'my'], commands  # the path split at its space


def test_the_directory_hint_quotes_the_directory(tree):
    result = _run_reveal_direct(NAME, 'dup')
    commands = _commands(result)
    assert any(c[:2] == ['reveal', NAME + '/FILE'] or c[1:2] == [NAME + '/FILE'] for c in commands), (commands, result.stderr)
    assert any(c[:4] == ['reveal', NAME, '--name', 'dup'] for c in commands), commands


def test_the_capabilities_examples_quote_the_path(tree):
    import json
    page = json.loads(_run_reveal_direct(f'help://capabilities/{NAME}/m.py', '--format', 'json').stdout)
    examples = page['capabilities']['flags']['examples']
    assert [shlex.split(e)[1] for e in examples] == [f'{NAME}/m.py'] * len(examples), examples
