"""One broken file among good ones: every noun that reads it says so, exits 3 and still answers for the rest.

``test_total_loss_conformance_back3019`` loses a directory; here a single file is lost, in three ways. The same tree
is given to every noun, so two nouns cannot call the same input complete and incomplete.
"""
import os
import sys

import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.conformance

GOOD = {
    'pyproject.toml': '[project]\nname = "p"\n',
    'keep.py': 'import os\nfrom abc import ABC, abstractmethod\n\nimport helper\n\n\nclass KeepBase(ABC):\n'
               '    @abstractmethod\n    def run(self): ...\n\n\ndef keep_caller():\n'
               '    return helper.keep_target(os.environ["KEEP_ENV"])\n',
    'helper.py': 'def keep_target(value):\n    return value\n',
    'tests/test_keep.py': 'from unittest.mock import patch\n\n\ndef test_keep():\n'
                          '    with patch("helper.keep_target"):\n        pass\n',
}
# The broken file is in both places a noun may look: source and tests.
BROKEN = ('bad.py', 'tests/test_bad.py')
BODY = 'from unittest.mock import patch\n\n\ndef test_bad():\n    with patch("helper.other"):\n        pass\n'
CONTENT = {'syntax': (BODY + 'def broken(:\n    return ((\n').encode(), 'nul': BODY.encode() + b'\0\0x\n',
           'unreadable': BODY.encode()}

# noun -> its arguments, and something only a good file's evidence prints.
NOUNS = {
    'ast': ((), 'keep_caller'),
    'calls': (('--callers', 'keep_target'), 'keep_caller'),
    'check': ((), 'keep.py'),
    'contracts': ((), 'KeepBase'),
    'imports': (('--sort=-fan-in',), 'helper.py'),
    'metrics': ((), 'keep.py'),
    'overview': ((), 'helper.py'),
    'patches': ((), 'helper.keep_target'),
    'surface': ((), 'KEEP_ENV'),
}


@pytest.fixture
def tree(tmp_path):
    lost = []

    def make(kind):
        files = {name: text.encode() for name, text in GOOD.items()}
        if kind != 'clean':
            files.update(dict.fromkeys(BROKEN, CONTENT[kind]))
        for name, content in files.items():
            path = tmp_path / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(content)
        if kind == 'unreadable':
            if sys.platform == 'win32' or os.geteuid() == 0:
                pytest.skip('chmod 000 does not deny a read here')
            for name in BROKEN:
                lost.append(tmp_path / name)
                lost[-1].chmod(0)
        return str(tmp_path)
    yield make
    for path in lost:
        path.chmod(0o600)


def _ask(noun, root, form):
    return _run_reveal_direct(noun, root, *NOUNS[noun][0], '--format', form)


@pytest.mark.parametrize('form', ['text', 'json'])
@pytest.mark.parametrize('kind', list(CONTENT))
@pytest.mark.parametrize('noun', list(NOUNS))
def test_a_broken_file_is_named_and_the_rest_is_answered(tree, noun, kind, form):
    run = _ask(noun, tree(kind), form)
    assert run.returncode == 3, run.stdout + run.stderr
    assert 'bad.py' in run.stdout + run.stderr
    assert NOUNS[noun][1] in run.stdout


@pytest.mark.parametrize('noun', list(NOUNS))
def test_the_same_tree_without_it_is_complete(tree, noun):
    """The control: the exit code and the name come from the broken file, not from the good ones."""
    run = _ask(noun, tree('clean'), 'json')
    assert run.returncode == 0, run.stdout + run.stderr
    assert 'bad.py' not in run.stdout + run.stderr and NOUNS[noun][1] in run.stdout
