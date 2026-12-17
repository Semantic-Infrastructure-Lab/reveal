"""The sqlite adapter opens the database file the user named, read-only, whatever its spelling (BACK-2953).

The connection was ``sqlite3.connect(f"file:{path}?mode=ro", uri=True)`` with the path pasted in unescaped, so
SQLite parsed the path as URI text:

* ``sqlite:////abs/x.db`` (the SQLAlchemy spelling of an absolute path) gave ``file://abs/...``, read as a URI
  authority: "invalid uri authority", exit 3.
* A file name holding ``#`` cut the URI at a fragment, which also dropped ``?mode=ro``: SQLite opened (and created)
  the file named by the text before ``#`` read-write and reveal answered an empty database, exit 0.
* ``%41`` was decoded, so ``c%41.db`` opened ``cA.db``.

The connection URI is now built from the absolute path with every character escaped.
"""
import json
import shutil
import sqlite3

import pytest

from conftest import _run_reveal_direct as run


@pytest.fixture
def database(tmp_path):
    path = tmp_path / 'plain.db'
    connection = sqlite3.connect(str(path))
    connection.execute('CREATE TABLE things (a)')
    connection.commit()
    connection.close()
    return path


def tables(*args):
    result = run(*args, '--format', 'json')
    assert result.returncode == 0, result.stdout[:300] + result.stderr
    return [table['name'] for table in json.loads(result.stdout)['tables']]


def test_control_plain_path(database):
    assert tables('sqlite', str(database)) == ['things']


def test_four_slash_absolute_uri(database):
    assert database.is_absolute()
    assert tables(f'sqlite:///{database.as_posix()}') == ['things']


@pytest.mark.parametrize('name', ['a#b.db', 'c%41.db', 'with space.db'])
def test_a_file_name_is_not_read_as_uri_text(database, name):
    target = database.parent / name
    shutil.copy(database, target)
    before = sorted(p.name for p in database.parent.iterdir())
    assert tables('sqlite', str(target)) == ['things']
    assert sorted(p.name for p in database.parent.iterdir()) == before, 'reveal created a file'


@pytest.mark.parametrize('windows,expected', [(True, 'C:/data/app.db'), (False, '/C:/data/app.db')])
def test_the_slash_before_a_windows_drive_is_the_uris(windows, expected):
    """sqlite:///C:/data/app.db names C:/data/app.db on Windows, as file:///C:/ does; on POSIX /C:/ is a path."""
    from reveal.adapters.sqlite.adapter import _split_connection_string
    assert _split_connection_string('sqlite:///C:/data/app.db/things', windows=windows) == (expected, 'things')
