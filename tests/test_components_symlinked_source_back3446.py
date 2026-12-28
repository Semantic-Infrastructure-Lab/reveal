"""A source file that is also reachable through a symlink gives one answer on every run (BACK-3446).

``imports --components`` maps each resolved file to its folder. A link and the file it points to resolve to one
path, and the folder that was written last won: by set order, so by PYTHONHASHSEED. The same tree answered
``. outgoing 1 / sub incoming 1`` on some runs and ``. internal 1`` on others. The real file's own folder owns it.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from reveal.analyzers.imports.views import _component_members

pytestmark = pytest.mark.component


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / 'nd'
    (root / 'sub').mkdir(parents=True)
    (root / 'main.py').write_text('from sub.m import f\nf(2)\n', encoding='utf-8')
    (root / 'sub' / 'm.py').write_text('def f(a):\n    return a\n', encoding='utf-8')
    try:
        os.symlink(Path('sub') / 'm.py', root / 'alias.py')
    except (OSError, NotImplementedError):
        pytest.skip('symlinks are not available here')
    return root


@pytest.mark.parametrize('order', [('alias.py', 'sub/m.py'), ('sub/m.py', 'alias.py')])
def test_the_real_files_folder_owns_it_whatever_the_order(tree, order):
    dir_files = {}
    for name in order:
        path = tree / name
        dir_files.setdefault(path.parent, []).append(path)
    members = _component_members(dir_files)
    assert members[(tree / 'sub' / 'm.py').resolve()] == tree / 'sub'


def _components(tree, seed, *command):
    env = dict(os.environ, PYTHONHASHSEED=str(seed))
    done = subprocess.run([sys.executable, '-m', 'reveal', *command, str(tree), '--format', 'json'],
                          env=env, capture_output=True, text=True, encoding='utf-8', timeout=120)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_components_are_the_same_under_every_hash_seed(tree):
    answers = set()
    for seed in range(1, 9):
        rows = _components(tree, seed, 'imports', '--components')['components']
        rows = rows if isinstance(rows, list) else rows['rows']
        answers.add(json.dumps(sorted((Path(r['component']).name or '.', r['internal'], r['outgoing'], r['incoming'])
                                      for r in rows)))
    assert len(answers) == 1, answers
    assert json.loads(answers.pop()) == [['.', 0, 1, 0], ['sub', 0, 0, 1]]
