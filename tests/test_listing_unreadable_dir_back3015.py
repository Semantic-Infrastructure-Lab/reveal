"""A directory listing that cannot list a subdirectory says so and exits 3 (BACK-3015).

``reveal DIR`` printed an unreadable ``DIR/sub`` as ``sub/`` with no children, JSON
``children: []``, no warning and exit 0: an empty directory and an unreadable one looked the
same, while every noun walking the same tree exits 3 with ``analysis_incomplete`` (``--grep`` on
a listing too, BACK-2520). The tree and ``--files`` now name the directory and its cause in one
``analysis_incomplete`` warning, in text and JSON, and exit 3.
"""
import json
import os
import sys

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.skipif(
    sys.platform == 'win32' or (hasattr(os, 'geteuid') and os.geteuid() == 0),
    reason='chmod 000 does not hide a directory on Windows or from root')


@pytest.fixture
def tree(tmp_path):
    (tmp_path / 'ok').mkdir()
    (tmp_path / 'ok' / 'a.py').write_text('x = 1\n', encoding='utf-8')
    locked = tmp_path / 'locked'
    locked.mkdir()
    (locked / 'b.py').write_text('y = 2\n', encoding='utf-8')
    locked.chmod(0o000)
    yield tmp_path
    locked.chmod(0o755)


def _incomplete(doc):
    return [w for w in doc['meta']['warnings'] if w.get('type') == 'analysis_incomplete']


@pytest.mark.parametrize('extra', [[], ['--files']], ids=['tree', 'files'])
def test_listing_names_the_unreadable_directory_and_exits_3(tree, monkeypatch, extra):
    monkeypatch.chdir(tree)
    result = run('.', *extra)
    assert result.returncode == 3, (result.stdout, result.stderr)
    out = result.stdout + result.stderr
    assert 'locked' in out and 'Permission denied' in out, out
    assert 'enumeration' in out


@pytest.mark.parametrize('extra', [[], ['--files']], ids=['tree', 'files'])
def test_listing_json_carries_one_analysis_incomplete_warning(tree, monkeypatch, extra):
    monkeypatch.chdir(tree)
    result = run('.', *extra, '--format', 'json')
    assert result.returncode == 3, result.stderr
    warnings = _incomplete(json.loads(result.stdout))
    assert len(warnings) == 1, warnings
    assert warnings[0]['directories'] == ['locked'], warnings


def test_the_unreadable_directory_itself_exits_3(tree, monkeypatch):
    monkeypatch.chdir(tree)
    result = run('locked', '--format', 'json')
    assert result.returncode == 3, result.stderr
    assert _incomplete(json.loads(result.stdout))


def test_control_a_directory_beyond_the_depth_is_not_read_so_not_lost(tree, monkeypatch):
    monkeypatch.chdir(tree)
    result = run('.', '--depth', '1', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert not _incomplete(json.loads(result.stdout))


@pytest.mark.parametrize('extra', [[], ['--files']], ids=['tree', 'files'])
def test_control_a_readable_tree_exits_0_with_no_warning(tree, monkeypatch, extra):
    (tree / 'locked').chmod(0o755)
    monkeypatch.chdir(tree)
    result = run('.', *extra, '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['meta']['warnings'] == []
