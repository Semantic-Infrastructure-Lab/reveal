"""``pack --against REF --content`` shows a changed file that is not UTF-8 (BACK-3303).

The content was read with surrogateescape, so one Latin-1 source among the changed files left a lone surrogate
in the text and the whole pack was lost: "Requested output failed ... surrogates not allowed", exit 3, 0 bytes.
0.136.0 printed the pack with a replacement character, as ``reveal FILE`` does for the same file.
"""
import json
import subprocess

import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.component


def _git(repo, *args):
    subprocess.run(['git', '-c', 'user.email=a@b', '-c', 'user.name=x', *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git(tmp_path, 'init', '-q', '.')
    (tmp_path / 'lat.py').write_bytes(b'caf\xe9 = 1\n')
    _git(tmp_path, 'add', '.')
    _git(tmp_path, 'commit', '-qm', 'a')
    _git(tmp_path, 'tag', 'base')
    (tmp_path / 'lat.py').write_bytes(b'# caf\xe9\nx=2\n')
    _git(tmp_path, 'commit', '-qam', 'b')
    return tmp_path


def test_the_text_pack_is_printed_with_a_replacement_character(repo):
    done = _run_reveal_direct('pack', '.', '--against', 'base', '--content')
    assert done.returncode == 0, done.stderr
    assert 'x=2' in done.stdout and '# caf\ufffd' in done.stdout
    done.stdout.encode('utf-8')  # what the old answer could not do


def test_the_json_pack_holds_no_lone_surrogate(repo):
    done = _run_reveal_direct('pack', '.', '--against', 'base', '--content', '--format', 'json')
    assert done.returncode == 0, done.stderr
    json.dumps(json.loads(done.stdout), ensure_ascii=False).encode('utf-8')
