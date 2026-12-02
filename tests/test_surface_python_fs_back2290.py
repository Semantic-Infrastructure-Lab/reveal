"""Python surface fs rows: a write is a write to the filesystem (BACK-2290, BACK-2266).

``response.write()`` on an aiohttp response and ``telnet.write()`` were listed as filesystem writes, while
``open(p, 'w+')`` / ``'wt'`` / ``'r+'``, ``os.makedirs`` and ``Path.mkdir`` were not.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component

SOURCE = '''import io, os, socket, telnetlib
import os as _os
from os import makedirs
from pathlib import Path
from aiohttp import web


def modes(p):
    open(p, 'w+')
    open(p, 'wt')
    open(p, 'r+')
    open(p, mode='rb+')
    open(p, 'x+b')
    open(p, 'rt')
    open(p, 'rb')


async def network(request):
    response = web.StreamResponse()
    await response.write(b'x')
    telnet = telnetlib.Telnet('host')
    telnet.write(b'x')
    buf = io.BytesIO()
    buf.write(b'x')
    sock = socket.socket()
    sock.write(b'x')


def annotated(response: web.StreamResponse, out):
    response.write(b'x')
    out.write(b'x')


def rebound(p):
    handle = io.StringIO()
    handle = open(p, 'a')
    handle.write('x')


def directories(base: Path, sftp):
    os.mkdir('/tmp/a')
    _os.makedirs(name='/tmp/b')
    makedirs('/tmp/c')
    Path('/tmp/d').mkdir()
    base.mkdir(parents=True, exist_ok=True)
    sftp.mkdir('/remote')
    os.path.exists('/tmp/a')
'''


@pytest.fixture(scope='module')
def rows(tmp_path_factory):
    root = tmp_path_factory.mktemp('py')
    (root / 'a.py').write_text(SOURCE, encoding='utf-8')
    result = run('surface', str(root), '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)['surfaces']['fs']


def _in(rows, first, last):
    return [(row['line'], row['name'], row['target']) for row in rows if first <= row['line'] <= last]


def test_every_writing_open_mode_is_a_write_and_a_reading_one_is_not(rows):
    assert [line for line, _, _ in _in(rows, 8, 16)] == [9, 10, 11, 12, 13]


def test_a_write_on_a_network_or_memory_object_is_not_a_file_write(rows):
    assert _in(rows, 18, 27) == []


def test_an_unknown_receiver_and_a_rebound_name_still_count(rows):
    assert [(line, name) for line, name, _ in _in(rows, 29, 38)] == [
        (31, 'out.write'), (36, 'open'), (37, 'handle.write')]


def test_a_directory_creation_is_a_write_of_that_path(rows):
    assert [(line, target) for line, _, target in _in(rows, 40, 48)] == [
        (41, '/tmp/a'), (42, '/tmp/b'), (43, '/tmp/c'), (44, '/tmp/d'), (45, 'base')]
