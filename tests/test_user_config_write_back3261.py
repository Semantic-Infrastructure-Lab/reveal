"""BACK-3261: the two commands that write the user's config never replace a file they cannot read, and say when they
could not write; MCP ``reveal_run``, a read-only tool, runs neither.

Before: ``reveal --disable-breadcrumbs`` on a config with one missing brace replaced the whole file by two lines and
said "Breadcrumbs disabled", exit 0; a list, ``display: off`` or bytes that are not UTF-8 ended in a traceback, exit 1;
a failed write exited 0; and ``reveal_run(['--disable-breadcrumbs'])`` did all of it from a tool declared read-only.
"""

import os
import subprocess
import sys

import pytest
import yaml

from reveal.config import RevealConfig

from conftest import _run_reveal_direct

# command -> (what it writes, the section it writes into)
WRITERS = {
    'breadcrumbs': (['--disable-breadcrumbs'], {'display': {'breadcrumbs': False}}),
    'update check': (['offline', '--disable-update-check', '--languages', 'python'],
                     {'network': {'no_update_check': True}}),
}
UNREADABLE = {
    'broken yaml': b'rules:\n  disable: [E501]\n  C901: {threshold: 20\nignore: ["secret/**"]\n',
    'a list': b'- rules\n- ignore\n',
    'a word': b'breadcrumbs\n',
    'not utf-8': b'# caf\xe9\nrules:\n  disable: [E501]\n',
}


@pytest.fixture
def downloads(monkeypatch):
    calls = []
    monkeypatch.setattr('reveal.core.treesitter_parse.download', lambda names: calls.append(names) or len(names))
    return calls


@pytest.fixture
def user_config(tmp_path, monkeypatch, downloads):
    for name in list(os.environ):
        if name.startswith('REVEAL_') and name != 'REVEAL_MAX_WORKERS':
            monkeypatch.delenv(name)
    monkeypatch.setenv('REVEAL_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('REVEAL_DISK_CACHE', '0')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    project = tmp_path / 'proj'
    project.mkdir()
    (project / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    monkeypatch.chdir(project)
    RevealConfig.reset_request_cache()
    path = tmp_path / 'xdg' / 'reveal' / 'config.yaml'
    path.parent.mkdir(parents=True)
    yield path
    RevealConfig.reset_request_cache()


def _assert_failed(run, code, path):
    assert run.returncode == code, (run.stdout, run.stderr)
    assert path.as_posix() in run.stderr and 'Traceback' not in run.stderr
    assert 'disabled' not in run.stdout


@pytest.mark.parametrize('writer', WRITERS)
@pytest.mark.parametrize('content', UNREADABLE)
def test_a_config_it_cannot_read_is_left_as_it_is(user_config, downloads, writer, content):
    user_config.write_bytes(UNREADABLE[content])
    run = _run_reveal_direct(*WRITERS[writer][0])
    assert user_config.read_bytes() == UNREADABLE[content]
    _assert_failed(run, 3, user_config)
    assert downloads == []


@pytest.mark.parametrize('writer', WRITERS)
def test_a_section_that_is_no_mapping_is_named(user_config, writer):
    argv, written = WRITERS[writer]
    section = next(iter(written))
    content = f'{section}: off\nrules:\n  disable: [E501]\n'.encode()
    user_config.write_bytes(content)
    run = _run_reveal_direct(*argv)
    assert user_config.read_bytes() == content
    _assert_failed(run, 2, user_config)
    assert f'{section}:' in run.stderr


@pytest.mark.parametrize('writer', WRITERS)
def test_a_write_that_fails_exits_3(user_config, downloads, writer):
    user_config.parent.rmdir()
    user_config.parent.write_text('a file where the folder should be\n', encoding='utf-8')
    _assert_failed(_run_reveal_direct(*WRITERS[writer][0]), 3, user_config)
    assert downloads == []


@pytest.mark.skipif(sys.platform == 'win32' or getattr(os, 'geteuid', lambda: 0)() == 0,
                    reason='needs a file mode that refuses its owner')
@pytest.mark.parametrize('writer', WRITERS)
def test_a_read_only_config_exits_3(user_config, writer):
    user_config.write_text('ignore: [gen/]\n', encoding='utf-8')
    user_config.chmod(0o444)
    _assert_failed(_run_reveal_direct(*WRITERS[writer][0]), 3, user_config)
    assert user_config.read_text(encoding='utf-8') == 'ignore: [gen/]\n'


_FULL_DISK = """
import resource, sys
from reveal.main import main
resource.setrlimit(resource.RLIMIT_FSIZE, (4096, 4096))  # a longer file fails part way, as on a full disk
sys.argv = ['reveal'] + sys.argv[1:]
main()
"""


@pytest.mark.skipif(sys.platform == 'win32', reason='no RLIMIT_FSIZE')
@pytest.mark.parametrize('writer', WRITERS)
def test_a_write_that_fails_part_way_leaves_the_file(user_config, writer):
    before = 'ignore:\n' + ''.join(f'- generated/{number:04}\n' for number in range(1000))
    user_config.write_text(before, encoding='utf-8')
    run = subprocess.run([sys.executable, '-B', '-c', _FULL_DISK, *WRITERS[writer][0]], capture_output=True, text=True,
                         encoding='utf-8', timeout=120)
    assert user_config.read_text(encoding='utf-8') == before
    _assert_failed(run, 3, user_config)
    assert [entry.name for entry in user_config.parent.iterdir()] == ['config.yaml']


@pytest.mark.skipif(sys.platform == 'win32', reason='symlinks and file modes')
@pytest.mark.parametrize('writer', WRITERS)
def test_a_linked_config_stays_a_link_with_its_mode(user_config, tmp_path, writer):
    """Control: people keep this file in a dotfiles repository."""
    kept = tmp_path / 'dotfiles.yaml'
    kept.write_text('ignore: [gen/]\n', encoding='utf-8')
    kept.chmod(0o600)
    user_config.symlink_to(kept)
    assert _run_reveal_direct(*WRITERS[writer][0]).returncode == 0
    assert user_config.is_symlink() and kept.stat().st_mode & 0o777 == 0o600
    assert yaml.safe_load(kept.read_text(encoding='utf-8')) == {'ignore': ['gen/'], **WRITERS[writer][1]}


@pytest.mark.parametrize('writer', WRITERS)
@pytest.mark.parametrize('before', [
    None, '', 'ignore: [gen/]\nrules:\n  disable: [E501]\n',
    'ignore: 5\nno_such_key: 1\n',  # what the schema refuses is still the user's, not ours to drop
], ids=['absent', 'empty', 'settings', 'invalid settings'])
def test_every_other_setting_is_kept(user_config, writer, before):
    argv, written = WRITERS[writer]
    if before is not None:
        user_config.write_text(before, encoding='utf-8')
    run = _run_reveal_direct(*argv)
    assert run.returncode == 0, run.stderr
    assert yaml.safe_load(user_config.read_text(encoding='utf-8')) == {**(yaml.safe_load(before or '') or {}), **written}


@pytest.mark.parametrize('writer', WRITERS)
def test_an_empty_section_is_filled(user_config, writer):
    argv, written = WRITERS[writer]
    user_config.write_text(f'{next(iter(written))}:\n', encoding='utf-8')
    assert _run_reveal_direct(*argv).returncode == 0
    assert yaml.safe_load(user_config.read_text(encoding='utf-8')) == written


@pytest.mark.parametrize('content', UNREADABLE)
def test_the_update_check_survives_a_config_it_cannot_read(user_config, monkeypatch, content):
    """It reads the same file before every answer: the command's own failure is the one said."""
    monkeypatch.delenv('REVEAL_NO_UPDATE_CHECK')
    monkeypatch.setattr('reveal.config.get_cache_path', lambda name: user_config.parent / name)
    monkeypatch.setattr('urllib.request.urlopen', lambda *a, **k: (_ for _ in ()).throw(OSError('no network')))
    user_config.write_bytes(UNREADABLE[content])
    run = _run_reveal_direct('a.py')
    _assert_failed(run, 3, user_config)


@pytest.mark.parametrize('argv', [['--disable-breadcrumbs'], ['a.py', '--disable-breadcrumbs'],
                                  WRITERS['update check'][0]], ids=' '.join)
def test_reveal_run_writes_no_config(user_config, argv):
    server = pytest.importorskip('reveal.mcp_server')
    result = server.reveal_run(argv)
    text = result if isinstance(result, str) else result.content[0].text
    assert not user_config.exists()
    assert 'reveal_run is read-only' in text
