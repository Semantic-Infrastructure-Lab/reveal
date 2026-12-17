"""``reveal diff git://DIR@REF DIR`` compares a directory at a ref (BACK-2825).

A ``git://PATH@REF`` side naming a directory exited 2 "Path is not a file", although the legacy ``REF/path`` form
already compared directories. A directory at the ref is now compared as a directory; a file side is unchanged.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_in  # noqa: E402

pygit2 = pytest.importorskip('pygit2')
pytestmark = [pytest.mark.unit]


def _commit(repo, root, message, parents):
    repo.index.add_all()
    repo.index.write()
    sig = pygit2.Signature('Dev', 'dev@example.com', 1700000000 + len(parents), 0)
    return [repo.create_commit('HEAD', sig, sig, message, repo.index.write_tree(), parents)]


@pytest.fixture
def repo_root(tmp_path):
    repo = pygit2.init_repository(str(tmp_path))
    (tmp_path / 'pkg').mkdir()
    (tmp_path / 'pkg' / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    parents = _commit(repo, tmp_path, 'one', [])
    (tmp_path / 'pkg' / 'a.py').write_text('def f():\n    return 1\n\ndef g():\n    return 2\n', encoding='utf-8')
    _commit(repo, tmp_path, 'two', parents)
    return tmp_path


def test_a_directory_at_a_ref_is_compared(repo_root):
    result = _run_reveal_in(repo_root, 'diff', 'git://pkg@HEAD~1', 'pkg', '--format', 'json')
    assert result.returncode == 0, result.stdout[-400:] + result.stderr[-400:]
    document = json.loads(result.stdout)
    assert document['summary']['functions']['added'] == 1


def test_both_sides_at_refs(repo_root):
    result = _run_reveal_in(repo_root, 'diff', 'git://pkg@HEAD~1', 'git://pkg@HEAD', '--format', 'json')
    assert result.returncode == 0, result.stderr[-400:]
    assert json.loads(result.stdout)['summary']['functions']['added'] == 1


def test_a_file_side_is_unchanged(repo_root):
    result = _run_reveal_in(repo_root, 'diff', 'git://pkg/a.py@HEAD~1', 'pkg/a.py', '--format', 'json')
    assert result.returncode == 0 and json.loads(result.stdout)['summary']['functions']['added'] == 1
