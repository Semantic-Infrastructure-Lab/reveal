"""An ``env_variable`` answer has no key that is never filled: ``raw_value`` was null in every answer (BACK-3390, L16)."""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.adapters.env import EnvAdapter

KEYS = {'name', 'value', 'category', 'sensitive', 'length'}
ENVELOPE = {'contract_version', 'type', 'source', 'source_type', 'meta'}
SECRET, PLAIN = 'REVEAL_FIXTURE_API_TOKEN', 'REVEAL_FIXTURE_COLOUR'


@pytest.fixture(autouse=True)
def variables(monkeypatch):
    monkeypatch.setenv(SECRET, 'fixture-secret-value')
    monkeypatch.setenv(PLAIN, 'green')


def _cli(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


@pytest.mark.parametrize('name', [SECRET, PLAIN])
def test_a_variable_has_only_the_keys_that_say_something(name):
    for doc in (_cli('env', name), _cli(f'env://{name}'), api.query(f'env://{name}')):
        assert set(doc) == KEYS | ENVELOPE
        assert all(doc[key] is not None for key in KEYS)
    assert set(EnvAdapter(name).get_element(name)) == KEYS


@pytest.mark.parametrize('name,value,sensitive,length', [(SECRET, '***', True, 20), (PLAIN, 'green', False, 5)])
def test_the_other_facts_do_not_move(name, value, sensitive, length):
    """Control: the value, still redacted for a secret, and its length."""
    doc = _cli('env', name)
    assert (doc['type'], doc['name'], doc['value'], doc['sensitive'], doc['length']) == (
        'env_variable', name, value, sensitive, length)
