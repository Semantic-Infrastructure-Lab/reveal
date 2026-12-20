"""An unresolved ref in a shallow clone names the clone as the likely cause (BACK-2158)."""
import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.cli
ENV = {**os.environ, 'GIT_AUTHOR_NAME': 'x', 'GIT_AUTHOR_EMAIL': 'x@x', 'GIT_COMMITTER_NAME': 'x',
       'GIT_COMMITTER_EMAIL': 'x@x'}


def _git(cwd, *args):
    subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True, env=ENV)


@pytest.fixture
def clones(tmp_path):
    full = tmp_path / 'full'
    full.mkdir()
    _git(full, 'init', '-q')
    for text in ('a\n', 'b\n'):
        (full / 'f.py').write_text(f'x = {text!r}\n', encoding='utf-8')
        _git(full, 'add', 'f.py')
        _git(full, 'commit', '-qm', text.strip())
    shallow = tmp_path / 'shallow'
    _git(tmp_path, 'clone', '-q', '--depth', '1', f'file://{full}', str(shallow))
    return full, shallow


def _reveal(cwd, *argv):
    out = subprocess.run([sys.executable, '-m', 'reveal', *argv], cwd=cwd, capture_output=True, text=True,
                         encoding='utf-8', timeout=120)
    return out.returncode, out.stderr + out.stdout


@pytest.mark.parametrize('argv', [
    ('overview', '.', '--against', 'HEAD~1'),
    ('check', '--changed', 'HEAD~1..HEAD'),
    ('git://f.py@HEAD~1',),
    ('pack', '.', '--against', 'HEAD~1'),
])
def test_every_unresolved_ref_in_a_shallow_clone_names_the_clone(clones, argv):
    _, shallow = clones
    code, text = _reveal(shallow, *argv)
    assert code == 2 and 'shallow clone' in text and 'git fetch --unshallow' in text, text


def test_a_full_clone_with_a_bad_ref_gets_no_shallow_hint(clones):
    full, _ = clones
    code, text = _reveal(full, 'overview', '.', '--against', 'no-such-ref')
    assert code == 2 and 'shallow' not in text, text
