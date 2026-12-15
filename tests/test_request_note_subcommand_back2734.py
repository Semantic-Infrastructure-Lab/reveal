"""BACK-2734: a request note recommends the subcommand for a plain-path resource (D1).

A resource URI whose resource is only a path (``json://data.json?schema``) is noted with ``reveal json data.json --view
schema``, the form the migrated guides teach, on every transport; a resource that names an address beyond its path
(git's ``@REF``, a JSON key path) keeps its URI with flags. The recommended command answers as the URI does.
"""
import json
import shlex

import pytest

from conftest import _run_reveal_direct
from reveal.cli.routing import canonical
from reveal.cli.routing.declared import create_declared_parser, declared_adapter_class
from reveal.utils.query_binding import prepare_declared_params


def _note_line(stderr):
    lines = [line for line in stderr.splitlines() if 'is deprecated and works until 1.0' in line]
    assert len(lines) == 1, stderr
    return lines[0]


def _render(form, scheme, resource, query):
    adapter = declared_adapter_class(scheme)
    return canonical.render_uri_request(form, scheme, resource, prepare_declared_params(adapter.PARAM_SPECS, query, 'uri'),
                                        parser=create_declared_parser(scheme), adapter=adapter)


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'data.json').write_text(json.dumps({'users': [{'name': 'a'}], 'n': 1}), encoding='utf-8')
    return 'data.json'


def _answer(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    document = json.loads(run.stdout)
    meta = document.get('meta')
    if isinstance(meta, dict) and isinstance(meta.get('warnings'), list):
        meta['warnings'] = [w for w in meta['warnings'] if w.get('code') != 'retired_spelling']
        if not meta['warnings']:
            del meta['warnings']
        if not meta:
            del document['meta']
    return run.returncode, document


@pytest.mark.until_cut
def test_a_plain_path_resource_is_noted_with_its_subcommand(data):
    run = _run_reveal_direct(f'json://{data}?schema')
    assert run.returncode == 0
    line = _note_line(run.stderr)
    assert 'use reveal json data.json --view schema' in line, line
    assert 'json://' not in line.split('use ', 1)[1], line


SCHEMA = {'users': {'Array': {'name': 'str'}}, 'n': 'int'}


def test_the_recommended_subcommand_answers_the_schema(data):
    line = _render('cli', 'json', data, 'schema')
    assert shlex.split(line) == ['reveal', 'json', 'data.json', '--view', 'schema']
    code, document = _answer(*shlex.split(line)[1:])
    assert (code, document['type'], document['schema']) == (0, 'json_schema', SCHEMA)


@pytest.mark.until_cut
def test_the_recommended_subcommand_answers_as_the_uri_does(data):
    line = _render('cli', 'json', data, 'schema')
    assert _answer(*shlex.split(line)[1:]) == _answer(f'json://{data}?schema')


def test_every_transport_names_the_subcommand(data):
    assert _render('mcp', 'json', data, 'schema') == 'reveal_run(["json", "data.json", "--view", "schema"])'
    assert _render('python', 'json', data, 'schema') == 'api.query("json", "data.json", view=\'schema\')'


def _python_answer(data):
    from reveal import api
    call = _render('python', 'json', data, 'schema')
    actual = eval(call, {'api': api})  # noqa: S307 (the rendering under test, with the one name it uses)
    actual_doc = json.loads(json.dumps(actual, default=str))
    for doc in (actual_doc,):
        meta = doc.get('meta')
        if isinstance(meta, dict) and isinstance(meta.get('warnings'), list):
            meta['warnings'] = [w for w in meta['warnings'] if w.get('code') != 'retired_spelling']
            if not meta['warnings']:
                del meta['warnings']
            if not meta:
                del doc['meta']
    return actual_doc


def test_python_form_answers_as_the_subcommand_does(data):
    actual = _python_answer(data)
    assert actual['schema'] == SCHEMA
    assert actual == _answer('json', data, '--view', 'schema')[1]


@pytest.mark.until_cut
def test_python_form_answers_as_the_uri_does(data):
    assert _python_answer(data) == _answer(f'json://{data}?schema')[1]


def test_a_resource_with_a_key_path_keeps_its_uri(data):
    """A JSON key path is an address beyond the path (resource_path is not the whole resource): the URI stays."""
    line = _render('cli', 'json', f'{data}/users', 'schema')
    assert shlex.split(line)[1] == f'json://{data}/users', line


def test_a_resource_with_an_address_mark_keeps_its_uri():
    """git's @REF is a declared address mark (RESOURCE_SPEC.address): the URI keeps it, with flags."""
    assert canonical.plain_path(declared_adapter_class('git'), 'app.py@main') is False
    assert canonical.plain_path(declared_adapter_class('git'), 'app.py') is True


def test_a_resource_that_is_no_path_is_never_plain():
    assert canonical.plain_path(declared_adapter_class('env'), 'HOME') is False
    assert canonical.plain_path(declared_adapter_class('help'), 'quick') is False


@pytest.mark.until_cut
def test_a_resource_scheme_note_names_its_query_string_not_the_scheme(data):
    """json:// stays (a resource); only its query string retires, so the note does not call the scheme deprecated."""
    line = _note_line(_run_reveal_direct(f'json://{data}?schema').stderr)
    assert line.startswith('note: a json:// query string is deprecated'), line


@pytest.mark.until_cut
def test_an_analysis_only_scheme_note_names_the_request(data):
    run = _run_reveal_direct('imports://.?unused')
    assert 'an imports:// request is deprecated' in run.stderr, run.stderr
