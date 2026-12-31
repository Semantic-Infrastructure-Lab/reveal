"""A table the database does not have is refused under every ``--view`` (BACK-3545).

``reveal sqlite DB/NOSUCH`` exited 2 and ``--view health`` answered ``pass``, exit 0, for the same name. A target that
matches nothing is not a clean answer. The views are the declaration's own choices, so one added later is held to it.
"""
import json
import sqlite3

import pytest

from conftest import _run_reveal_direct
from reveal.adapters.sqlite.adapter import PARAM_SPECS
from reveal.errors import RequestValidationError

VIEWS = [None, *next(spec.choices for spec in PARAM_SPECS if spec.name == 'view')]


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    connection = sqlite3.connect(tmp_path / 'app.db')
    connection.executescript('CREATE TABLE users(id INTEGER PRIMARY KEY); CREATE VIEW v AS SELECT id FROM users;')
    connection.close()
    monkeypatch.chdir(tmp_path)


def _json(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    return run, json.loads(run.stdout)


@pytest.mark.parametrize('view', VIEWS)
@pytest.mark.parametrize('form', [('sqlite', 'app.db/{}'), ('sqlite://app.db/{}',)], ids=['noun', 'uri'])
def test_a_missing_table_exits_2_under_every_view(form, view):
    flags = ('--view', view) if view else ()
    run, doc = _json(*(word.format('NOSUCH') for word in form), *flags)
    assert run.returncode == 2 and doc['error'] == 'Table not found: NOSUCH', (run.returncode, doc)
    assert doc['meta']['errors'][0]['code'] == 'invalid_request' and 'status' not in doc
    for name in ('users', 'v'):  # a table, or a view, that exists answers
        assert _json(*(word.format(name) for word in form), *flags)[0].returncode == 0


def test_the_health_command_does_not_call_a_missing_table_healthy():
    """It exits as it does for a database that is not there: the check of a target it cannot find failed (exit 3)."""
    missing, no_file = (_run_reveal_direct('health', f'sqlite://{target}') for target in ('app.db/NOSUCH', 'nosuch.db'))
    assert missing.returncode == no_file.returncode == 3, (missing.returncode, no_file.returncode, missing.stdout)
    assert 'Table not found: NOSUCH' in missing.stdout and 'sqlite: healthy' not in missing.stdout
    assert _run_reveal_direct('health', 'sqlite://app.db/users').returncode == 0


def test_the_python_api_refuses_it():
    from reveal import query
    with pytest.raises(RequestValidationError, match='Table not found: NOSUCH'):
        query('sqlite', 'app.db/NOSUCH', view='health')


def test_an_existing_table_still_answers_for_the_whole_database():
    whole, table = _json('sqlite', 'app.db', '--view', 'health')[1], _json('sqlite', 'app.db/users', '--view', 'health')[1]
    assert table == whole and whole['status'] == 'pass'
