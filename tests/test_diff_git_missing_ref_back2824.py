"""BACK-2824: a diff side naming a git ref or path that is not there is an invalid resource (exit 2, D6), as on git://.

diff resolved refs through its own resolver: an unknown ref exited 3 with "Git error: 'feature'" (a KeyError repr) on the
``git://REF/path`` side and "Failed to resolve git:// adapter URI: ..." on the ``path@REF`` side, and a path missing at
the ref exited 3, where ``reveal git app.py@feature`` exits 2 "Cannot resolve ref: feature" (BACK-2545). diff now
resolves through git's ``commits.resolve_commit``.
"""
import subprocess
import sys

import pytest

pygit2 = pytest.importorskip('pygit2')


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / 'repo'
    r = pygit2.init_repository(str(root), initial_head='main')
    author = pygit2.Signature('Test', 'test@example.com')
    (root / 'pkg').mkdir()
    (root / 'app.py').write_text("def f():\n    return 1\n", encoding='utf-8')
    (root / 'pkg' / 'm.py').write_text("def g():\n    return 1\n", encoding='utf-8')
    r.index.add_all()
    r.index.write()
    r.create_commit('HEAD', author, author, 'c', r.index.write_tree(), [])
    return root


def _diff(cwd, *args):
    return subprocess.run([sys.executable, '-m', 'reveal.main', 'diff', *args],
                          capture_output=True, text=True, encoding='utf-8', cwd=cwd)


@pytest.mark.parametrize('left', ['git://feature/app.py', 'git://app.py@feature', 'git://feature/pkg'])
def test_unknown_ref_exits_2_naming_it(repo, left):
    right = 'pkg' if left.endswith('pkg') else 'app.py'
    proc = _diff(repo, left, right)
    assert proc.returncode == 2, proc.stderr
    assert 'Cannot resolve ref: feature' in proc.stderr
    assert "Git error" not in proc.stderr and 'Failed to resolve' not in proc.stderr


@pytest.mark.parametrize('left', ['git://main/nope.py', 'git://main/nope', 'git://nope.py@main'])
def test_path_missing_at_the_ref_exits_2(repo, left):
    proc = _diff(repo, left, 'app.py')
    assert proc.returncode == 2, proc.stderr
    assert 'nope' in proc.stderr


def test_existing_ref_still_compares(repo):
    (repo / 'app.py').write_text("def f():\n    return 2\n", encoding='utf-8')
    proc = _diff(repo, 'git://main/app.py', 'app.py/f')
    assert proc.returncode == 0, proc.stderr
    assert 'MODIFIED' in proc.stdout
