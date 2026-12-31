"""A size in a SQLite answer is a number, not a sentence (BACK-3497).

``size`` was ``"8.00 KB"``, ``page_size`` ``"4096 bytes"`` and ``total_pages`` ``"2 pages × 4096 bytes = 0.01 MB"``: a
script had to parse English, and the size was rounded. The text answer still prints them for a reader.
"""
import json
import os
import re
import sqlite3

import pytest

from conftest import _run_reveal_direct

QUANTITY = re.compile(r'^~?\d[\d,.]*\s*(?:[KMGT]?B|bytes?|pages?|rows?|%)\b')
VIEWS = [('app.db',), ('app.db/users',), ('app.db/v',), ('app.db', '--view', 'health')]


@pytest.fixture
def folder(tmp_path, monkeypatch):
    for name, blob in (('app.db', 10), ('big.db', 2_500_000)):
        connection = sqlite3.connect(tmp_path / name)
        connection.executescript('CREATE TABLE users(id INTEGER PRIMARY KEY, data BLOB);'
                                 'CREATE VIEW v AS SELECT id FROM users;')
        connection.execute('INSERT INTO users(data) VALUES (zeroblob(?))', (blob,))
        connection.commit()
        connection.close()
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _answer(*argv):
    run = _run_reveal_direct('sqlite', *argv, '--format', 'json')
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def _strings(value, path=''):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _strings(item, f'{path}.{key}')
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item, path + '[]')
    elif isinstance(value, str):
        yield path, value


@pytest.mark.parametrize('argv', VIEWS, ids=' '.join)
def test_no_sqlite_answer_spells_a_quantity_as_text(folder, argv):
    assert [(path, text) for path, text in _strings(_answer(*argv)) if QUANTITY.match(text)] == []


@pytest.mark.parametrize('name', ['app.db', 'big.db'])
def test_the_sizes_are_the_file_s_own_numbers(folder, name):
    doc = _answer(name)
    config = doc['configuration']
    assert doc['size'] == os.path.getsize(name)
    assert type(config['page_size']) is int and type(config['page_count']) is int
    assert config['page_count'] == doc['size'] // config['page_size']


def test_the_number_of_pages_has_one_name(folder):
    """``total_pages`` repeated ``page_count`` (BACK-3543 point 20); the answer, its schema and its example name it once."""
    from reveal.adapters.sqlite.adapter import SQLiteAdapter
    declared = next(entry for entry in SQLiteAdapter.get_schema()['output_types'] if entry['type'] == 'sqlite_database')
    for config in (_answer('app.db')['configuration'], declared['schema']['properties']['configuration']['properties'],
                   declared['example']['configuration']):
        assert set(config) == {'page_size', 'page_count', 'journal_mode', 'encoding'}


def test_the_schema_declares_the_keys_the_overview_has(folder):
    from reveal.adapters.sqlite.adapter import SQLiteAdapter
    declared = next(entry for entry in SQLiteAdapter.get_schema()['output_types'] if entry['type'] == 'sqlite_database')
    doc = _answer('app.db')
    assert set(declared['schema']['properties']) <= set(doc) and set(declared['example']) <= set(doc)
    assert declared['schema']['properties']['size']['type'] == 'integer'


@pytest.mark.parametrize('name,size', [('app.db', r'\d+\.\d\d KB'), ('big.db', r'2\.\d\d MB')])
def test_the_text_still_prints_a_readable_size(folder, name, size):
    text = _run_reveal_direct('sqlite', name).stdout
    assert re.search(rf'^Size: {size}$', text, re.M), text
    assert re.search(r'^  Page Size: \d+ bytes$', text, re.M), text
