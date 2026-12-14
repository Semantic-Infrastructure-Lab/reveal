"""``api.query(URI)`` raises a missing path as the CLI refuses it (D21, BACK-2788).

The CLI's declared route judges a filesystem resource before the adapter is built: one that does not exist is an
invalid request, exit 2, ``Path not found: PATH``. The Python API's URI form skipped that judgement, so its answer
depended on each noun: ``ast://nope``, ``calls://nope?callers=f`` and ``imports://nope`` returned a document (imports'
naming the absolute path), ``markdown://nope`` raised a bare ``FileNotFoundError`` carrying ``[Errno 2]``, and
``json://nope.json`` / ``xlsx://nope.xlsx`` raised their own wording. The URI form now raises ``PathNotFoundError``
(a ``RequestValidationError`` and still a ``FileNotFoundError``) with the CLI's message.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.errors import PathNotFoundError, RequestValidationError

MISSING = [
    ('ast://nope', 'nope'),
    ('calls://nope?callers=f', 'nope'),
    ('imports://nope', 'nope'),
    ('markdown://nope', 'nope'),
    ('metrics://nope', 'nope'),
    ('json://nope.json', 'nope.json'),
    ('xlsx://nope.xlsx', 'nope.xlsx'),
]
PRESENT = ['ast://d', 'calls://d?callers=f', 'imports://d', 'markdown://d', 'metrics://d', 'json://d.json']
# The same requests on the nouns: (noun, path, keywords). json and xlsx are resources and keep their URIs.
MISSING_NOUNS = [('ast', 'nope', {}), ('calls', 'nope', {'callers': 'f'}), ('imports', 'nope', {}),
                 ('markdown', 'nope', {}), ('metrics', 'nope', {})]
PRESENT_NOUNS = [('ast', 'd', {}), ('calls', 'd', {'callers': 'f'}), ('imports', 'd', {}), ('markdown', 'd', {}),
                 ('metrics', 'd', {})]
RESOURCE_MISSING = [row for row in MISSING if row[0].startswith(('json', 'xlsx'))]


@pytest.fixture
def fx(tmp_path, monkeypatch):
    (tmp_path / 'd').mkdir()
    (tmp_path / 'd' / 'ok.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'd.json').write_text('{"a": 1}\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _assert_path_not_found(path, ask):
    with pytest.raises(PathNotFoundError) as raised:
        ask()
    assert str(raised.value) == f'Path not found: {path}'
    assert isinstance(raised.value, RequestValidationError) and isinstance(raised.value, FileNotFoundError)


def _assert_cli_exits_2(path, *argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    assert run.returncode == 2
    assert json.loads(run.stdout)['error'] == f'Path not found: {path}'


@pytest.mark.parametrize('noun, path, keywords', MISSING_NOUNS)
def test_the_noun_form_raises_a_missing_path_as_path_not_found(fx, noun, path, keywords):
    _assert_path_not_found(path, lambda: api.query(noun, path, **keywords))


@pytest.mark.parametrize('uri, path', RESOURCE_MISSING)
def test_a_resource_uri_raises_a_missing_path_as_path_not_found(fx, uri, path):
    _assert_path_not_found(path, lambda: api.query(uri))


@pytest.mark.until_cut
@pytest.mark.parametrize('uri, path', MISSING)
def test_the_uri_form_raises_a_missing_path_as_path_not_found(fx, uri, path):
    _assert_path_not_found(path, lambda: api.query(uri))


def test_another_keyword_does_not_hide_the_missing_path(fx):
    with pytest.raises(PathNotFoundError, match='^Path not found: nope$'):
        api.query('ast', 'nope', kind='function')


@pytest.mark.until_cut
def test_a_typed_keyword_does_not_hide_the_missing_path(fx):
    with pytest.raises(PathNotFoundError, match='^Path not found: nope$'):
        api.query('ast://nope', kind='function')


@pytest.mark.parametrize('noun, path, keywords', MISSING_NOUNS)
def test_sibling_the_noun_exits_2_with_that_message(fx, noun, path, keywords):
    flags = [word for name, value in keywords.items() for word in (f'--{name}', value)]
    _assert_cli_exits_2(path, noun, path, *flags)


@pytest.mark.parametrize('uri, path', RESOURCE_MISSING)
def test_sibling_a_resource_uri_exits_2_with_that_message(fx, uri, path):
    _assert_cli_exits_2(path, uri)


@pytest.mark.until_cut
@pytest.mark.parametrize('uri, path', MISSING)
def test_sibling_the_cli_exits_2_with_that_message(fx, uri, path):
    _assert_cli_exits_2(path, uri)


@pytest.mark.parametrize('noun, path, keywords', PRESENT_NOUNS)
def test_control_an_existing_path_answers_the_noun(fx, noun, path, keywords):
    assert isinstance(api.query(noun, path, **keywords), dict)


def test_control_an_existing_resource_answers(fx):
    assert isinstance(api.query('json://d.json'), dict)


@pytest.mark.until_cut
@pytest.mark.parametrize('uri', PRESENT)
def test_control_an_existing_path_answers(fx, uri):
    assert isinstance(api.query(uri), dict)


def test_control_an_unknown_keyword_stays_the_request_error(fx):
    with pytest.raises(RequestValidationError, match="unsupported control 'bogus'") as raised:
        api.query('calls', 'd', bogus=1)
    assert not isinstance(raised.value, FileNotFoundError)


@pytest.mark.until_cut
def test_control_an_unknown_query_key_stays_the_request_error(fx):
    with pytest.raises(RequestValidationError, match="unsupported control 'bogus'") as raised:
        api.query('calls://d?bogus=1')
    assert not isinstance(raised.value, FileNotFoundError)
