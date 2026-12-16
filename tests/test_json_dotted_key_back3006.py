"""A dotted json key whose slash spelling exists is named (BACK-3006).

``reveal json data/config.json/service.mode`` answered ``Key not found: service.mode`` and nothing said the path is
slash-separated. The sentence now adds the spelling that exists. What the path means does not change: ``service.mode`` is
still one key, and a document that has such a key still answers it.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.errors import RequestValidationError

pytestmark = pytest.mark.mcp

SAYS = 'Key not found: service.mode; did you mean data/config.json/service/mode'


@pytest.fixture
def data(tmp_path, monkeypatch):
    (tmp_path / 'data').mkdir()
    (tmp_path / 'data' / 'config.json').write_text(
        '{"service": {"mode": "fast", "tags": [1]}, "flat.key": 5, "list": [{"a": {"b": 1}}]}', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return 'data/config.json'


def test_text_names_the_slash_spelling(data):
    run = _run_reveal_direct('json', f'{data}/service.mode')
    assert run.returncode == 2
    assert SAYS in run.stderr


def test_json_names_the_slash_spelling(data):
    run = _run_reveal_direct('json', f'{data}/service.mode', '--format', 'json')
    assert run.returncode == 2
    assert json.loads(run.stdout)['error'] == SAYS


def test_the_api_says_it_and_the_uri_too(data):
    with pytest.raises(RequestValidationError) as raised:
        api.query('json', f'{data}/service.mode')
    assert SAYS in str(raised.value)
    assert SAYS in _run_reveal_direct(f'json://{data}/service.mode').stderr


def test_the_rest_of_the_path_is_kept(data):
    run = _run_reveal_direct('json', f'{data}/list/0/a.b')
    assert run.returncode == 2
    assert 'did you mean data/config.json/list/0/a/b' in run.stderr


@pytest.mark.parametrize('path, says', [
    ('service.nope', 'Key not found: service.nope'),      # dots, but no slash spelling exists
    ('absent', 'Key not found: absent'),                  # no dots
])
def test_no_spelling_means_the_plain_message(data, path, says):
    """Negative control: the message is unchanged when nothing is to name."""
    run = _run_reveal_direct('json', f'{data}/{path}', '--format', 'json')
    assert run.returncode == 2
    assert json.loads(run.stdout)['error'] == says


def test_a_key_with_a_dot_still_answers(data):
    run = _run_reveal_direct('json', f'{data}/flat.key', '--format', 'json')
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout)['value'] == 5
