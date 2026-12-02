"""BACK-2854: a directory diff names the files that differ in nothing it compares.

A single-file pair that differs only inside a body (or at module level) warns "A and B differ, but in nothing diff://
compares" (BACK-1732). A directory pair read the directory URI's text, which is None, so it answered "No structural
changes detected" with no caveat, and a body-only edit in one file beside a reported change in another was silent.
Each file both sides analyzed is now compared as text, and every file whose text differs while no reported change
belongs to it is named.
"""
import json
import subprocess
import sys

import pytest

from reveal.adapters.diff import DiffAdapter


def _write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def _uncompared(result):
    return [w for w in (result.get('meta', {}).get('warnings') or []) if w.get('field') == 'source']


@pytest.fixture
def dirs(tmp_path):
    for side, body in (('a', 'return 1'), ('b', 'return 2')):
        _write(tmp_path, f'{side}/pkg/m.py', f"def f():\n    {body}\n")
        _write(tmp_path, f'{side}/same.py', "def g():\n    return 0\n")
    return tmp_path


def test_body_only_directory_change_is_named(dirs):
    result = DiffAdapter(f"{dirs}/a:{dirs}/b").get_structure()
    assert not any(any(c.values()) for c in result['summary'].values())
    [warning] = _uncompared(result)
    assert warning['files'] == ['pkg/m.py']
    assert 'pkg/m.py' in warning['message'] and 'same.py' not in warning['message']


def test_body_only_file_beside_a_reported_change_is_named(dirs):
    _write(dirs, 'a/x.py', "def h():\n    return 1\n")
    _write(dirs, 'b/x.py', "def h(y):\n    return 1\n")
    result = DiffAdapter(f"{dirs}/a:{dirs}/b").get_structure()
    assert result['summary']['functions']['modified'] == 1
    [warning] = _uncompared(result)
    assert warning['files'] == ['pkg/m.py']


def test_identical_directories_carry_no_warning(dirs):
    _write(dirs, 'b/pkg/m.py', "def f():\n    return 1\n")
    assert _uncompared(DiffAdapter(f"{dirs}/a:{dirs}/b").get_structure()) == []


def test_cli_text_says_so(dirs):
    proc = subprocess.run([sys.executable, '-m', 'reveal.main', 'diff', 'a', 'b'],
                          capture_output=True, text=True, encoding='utf-8', cwd=dirs)
    assert proc.returncode == 0, proc.stderr
    assert 'pkg/m.py' in proc.stdout + proc.stderr


def test_git_tree_side_compares_text_at_the_ref(tmp_path, monkeypatch):
    pygit2 = pytest.importorskip('pygit2')
    repo_dir = tmp_path / 'repo'
    repo = pygit2.init_repository(str(repo_dir))
    author = pygit2.Signature('Test', 'test@example.com')
    _write(repo_dir, 'pkg/m.py', "def f():\n    return 1\n")
    _write(repo_dir, 'pkg/same.py', "def g():\n    return 0\n")
    repo.index.add_all()
    repo.index.write()
    repo.create_commit('HEAD', author, author, 'c', repo.index.write_tree(), [])
    _write(repo_dir, 'pkg/m.py', "def f():\n    return 2\n")
    monkeypatch.chdir(repo_dir)
    [warning] = _uncompared(DiffAdapter('git://HEAD/pkg:pkg').get_structure())
    assert warning['files'] == ['m.py']
    json.dumps(warning)
