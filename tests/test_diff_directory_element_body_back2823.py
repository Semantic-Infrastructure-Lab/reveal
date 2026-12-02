"""BACK-2823: an element diff across two directories compares the element's bodies.

`reveal diff A B/f` (`diff://A:B f`) read each side's source from the directory URI,
which has no text, so every directory pair answered "UNCHANGED ... body not compared
(source unavailable)" with exit 0, even where the bodies differ. Each element of a
directory side records the file it came from; the body is read from that file.
"""
import json
import subprocess
import sys

import pytest

from reveal.adapters.diff import DiffAdapter

ONE = "def f():\n    return 1\n"
TWO = "def f():\n    return 2\n"
CLS_ONE = "class K:\n    def m(self):\n        return 1\n"
CLS_TWO = "class K:\n    def m(self):\n        return 2\n"


def _write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


@pytest.fixture
def dirs(tmp_path):
    for side, f_text, cls_text in (('a', ONE, CLS_ONE), ('b', TWO, CLS_TWO)):
        _write(tmp_path, f'{side}/pkg/m.py', f_text)
        _write(tmp_path, f'{side}/k.py', cls_text)
        _write(tmp_path, f'{side}/same.py', "def g():\n    return 0\n")
    return tmp_path


def test_function_body_change_in_a_subdirectory_is_modified(dirs):
    result = DiffAdapter(f"{dirs}/a:{dirs}/b").get_element('f')
    assert result['change'] == 'modified'
    assert result['changes']['body'] == {'old': "def f():\n    return 1", 'new': "def f():\n    return 2"}


def test_method_body_change_is_modified(dirs):
    result = DiffAdapter(f"{dirs}/a:{dirs}/b").get_element('K.m')
    assert result['change'] == 'modified'
    assert result['changes']['body']['new'].strip().endswith('return 2')


def test_identical_bodies_say_identical_not_uncompared(dirs):
    result = DiffAdapter(f"{dirs}/a:{dirs}/b").get_element('g')
    assert result['change'] == 'unchanged'
    assert 'body not compared' not in result.get('message', '')


def test_cli_directory_pair_reports_the_change(dirs):
    proc = subprocess.run([sys.executable, '-m', 'reveal.main', 'diff', 'a', 'b/f', '--format', 'json'],
                          capture_output=True, text=True, encoding='utf-8', cwd=dirs)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)['change'] == 'modified'


def test_git_directory_side_reads_the_file_at_the_ref(tmp_path, monkeypatch):
    pygit2 = pytest.importorskip('pygit2')
    repo_dir = tmp_path / 'repo'
    repo = pygit2.init_repository(str(repo_dir))
    author = pygit2.Signature('Test', 'test@example.com')
    _write(repo_dir, 'pkg/sub/m.py', ONE)
    repo.index.add_all()
    repo.index.write()
    repo.create_commit('HEAD', author, author, 'c', repo.index.write_tree(), [])
    _write(repo_dir, 'pkg/sub/m.py', TWO)
    monkeypatch.chdir(repo_dir)
    result = DiffAdapter('git://HEAD/pkg:pkg').get_element('f')
    assert result['change'] == 'modified'
    assert result['changes']['body'] == {'old': "def f():\n    return 1", 'new': "def f():\n    return 2"}
