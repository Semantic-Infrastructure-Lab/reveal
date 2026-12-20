"""A file at a ref reads --offset/--limit as a line window with --detail raw (BACK-3058)."""
import json
import subprocess
import sys

import pytest

pytestmark = pytest.mark.cli


@pytest.fixture
def repo(tmp_path):
    (tmp_path / 'f.txt').write_text('a\nb\nc\nd\n', encoding='utf-8')
    env = {'GIT_AUTHOR_NAME': 'x', 'GIT_AUTHOR_EMAIL': 'x@x', 'GIT_COMMITTER_NAME': 'x', 'GIT_COMMITTER_EMAIL': 'x@x'}
    import os
    full = {**os.environ, **env}
    subprocess.run(['git', 'init', '-q'], cwd=tmp_path, check=True, env=full)
    subprocess.run(['git', 'add', 'f.txt'], cwd=tmp_path, check=True, env=full)
    subprocess.run(['git', 'commit', '-qm', 'i'], cwd=tmp_path, check=True, env=full)
    return tmp_path


def _run(cwd, *argv):
    return subprocess.run([sys.executable, '-m', 'reveal', *argv], capture_output=True, text=True,
                          encoding='utf-8', cwd=cwd, timeout=120)


def test_window_returns_the_lines_and_says_it_is_cut(repo):
    out = _run(repo, 'git://f.txt@HEAD', '--detail', 'raw', '--offset', '1', '--limit', '2', '--format', 'json')
    assert out.returncode == 0, out.stderr
    doc = json.loads(out.stdout)
    assert doc['content'] == 'b\nc\n' and doc['lines'] == 4
    cut = [w for w in doc['meta']['warnings'] if w['type'] == 'truncated']
    assert [(w['field'], w['shown'], w['total']) for w in cut] == [('content', 2, 4)]


def test_no_window_is_the_whole_file_and_uncut(repo):
    doc = json.loads(_run(repo, 'git://f.txt@HEAD', '--detail', 'raw', '--format', 'json').stdout)
    assert doc['content'] == 'a\nb\nc\nd\n'
    assert not [w for w in doc['meta']['warnings'] if w['type'] == 'truncated']


def test_the_removed_flag_message_names_detail_raw(repo):
    out = _run(repo, 'git://f.txt@HEAD', '--range', '2-3')
    assert out.returncode == 2 and '--detail raw' in out.stderr
