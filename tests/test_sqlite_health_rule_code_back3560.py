"""A finding names its rule in ``rule_code``, whichever noun lists it (BACK-3554, review point rev-b 12).

``reveal check`` rows said ``rule_code`` and those of ``reveal sqlite DB --view health``, under ``detections`` too, ``rule``.
"""
import json
import sqlite3
from contextlib import closing

import pytest

from conftest import _run_reveal_direct as run
from reveal import api
from reveal.adapters.sqlite import SQLiteAdapter
from test_sqlite_env_vocabulary_back2626 import _corrupt


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with closing(sqlite3.connect('orphan.db')) as db:
        db.executescript('CREATE TABLE a (id INTEGER PRIMARY KEY); CREATE TABLE b (a_id INTEGER REFERENCES a(id));'
                         'INSERT INTO b VALUES (7);')
    _corrupt(tmp_path / 'broken.db')
    with closing(sqlite3.connect('clean.db')) as db:
        db.executescript('CREATE TABLE a (id INTEGER PRIMARY KEY);')
    (tmp_path / 'bare.py').write_text('try:\n    f()\nexcept:\n    pass\n', encoding='utf-8')
    return tmp_path


FINDINGS = {'orphan.db': ('foreign_key_check', 'medium'), 'broken.db': ('integrity_check', 'high')}


@pytest.mark.parametrize('name', FINDINGS)
def test_a_health_row_says_rule_code(folder, name):
    result = run('sqlite', name, '--view', 'health', '--format', 'json')
    rows = json.loads(result.stdout)['detections']
    assert (result.returncode, {(row.get('rule_code'), row['severity']) for row in rows}) == (1, {FINDINGS[name]})
    assert {tuple(sorted(row)) for row in rows} == {('message', 'rule_code', 'severity')}
    assert [row.get('rule_code') for row in api.query('sqlite', name, view='health')['detections']] == [FINDINGS[name][0]] * len(rows)


def test_the_key_is_the_one_a_check_row_has(folder):
    """Control: ``check`` says it already."""
    [entry] = json.loads(run('check', 'bare.py', '--select', 'B001', '--format', 'json').stdout)['files']
    assert [row['rule_code'] for row in entry['detections']] == ['B001']


@pytest.mark.parametrize('name', FINDINGS)
def test_the_text_line_is_what_it_was(folder, name):
    rule, severity = FINDINGS[name]
    assert f'  [{severity}] {rule}: ' in run('sqlite', name, '--view', 'health').stdout


def test_a_clean_database_lists_nothing(folder):
    result = run('sqlite', 'clean.db', '--view', 'health', '--format', 'json')
    assert (result.returncode, json.loads(result.stdout)['detections']) == (0, [])


def test_the_schema_page_names_the_keys_of_a_row():
    [health] = [entry for entry in SQLiteAdapter.get_schema()['output_types'] if entry['type'] == 'sqlite_health']
    assert set(health['schema']['properties']['detections'].get('items', {}).get('properties', {})) == {'rule_code', 'severity', 'message'}
