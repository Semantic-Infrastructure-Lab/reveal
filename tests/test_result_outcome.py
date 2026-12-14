"""Result outcomes (BACK-1059): one definition of a failed result, one place it sets the exit.

``reveal.utils.results.outcome_of`` says what a result reports: ``failed`` (a top-level
``error``), ``not_applicable`` (BACK-1210) or ``ok``. ``cli/routing/uri._emit_result``
retains exit 1 for legacy failed results. Qualified operation owners supply the
D6 invalid-request (2) or required-analysis/output-failure (3) policy in either format.

Before it, each adapter or renderer decided its own exit code, and an error result from
calls://, codex://, claude:// or json:// rendered and exited 0 (BACK-1520, BACK-1525,
BACK-1526). help:// had the opposite patch: a renderer-side exemption so that its bare
``help://schemas`` listing, built as an error dict, would not exit 1. The listing is now its
own success type, and the exemption is gone.
"""

import json

import pytest

from conftest import _run_reveal_direct
from reveal import adapters  # noqa: F401  (registers every adapter)
from reveal.adapters.base import get_adapter_class
from reveal.utils.results import outcome_of

FORMATS = ['text', 'json']


# -- the definition --------------------------------------------------------------------

@pytest.mark.parametrize('result, expected', [
    ({'type': 't', 'error': 'boom'}, 'failed'),
    ({'type': 't', 'applicable': False, 'reason': 'no tests'}, 'not_applicable'),
    ({'type': 't', 'items': []}, 'ok'),
    # An empty or falsy error is not a failure.
    ({'type': 't', 'error': ''}, 'ok'),
    ({'type': 't', 'error': None}, 'ok'),
    # Per-file problems inside an answer that was still produced.
    ({'type': 't', 'meta': {'errors': [{'code': 'parse_failed'}]}}, 'ok'),
    # An error on one item of a list belongs to that item, not to the result.
    ({'type': 't', 'checks': [{'name': 'dns', 'error': 'timeout'}]}, 'ok'),
    # Failure wins over applicability.
    ({'type': 't', 'error': 'boom', 'applicable': False}, 'failed'),
    (['not', 'a', 'dict'], 'ok'),
    (None, 'ok'),
])
def test_outcome_of(result, expected):
    assert outcome_of(result) == expected


# -- the seam, end to end --------------------------------------------------------------

@pytest.fixture
def proj(tmp_path, monkeypatch):
    (tmp_path / 'app.py').write_text('def main():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'data.json').write_text('{"a": 1}', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _json(result):
    return json.loads(result.stdout)


@pytest.mark.parametrize('fmt', FORMATS)
def test_calls_without_a_query_exits_nonzero(proj, fmt):
    """BACK-1526: calls DIR with no --callers/--callees/--sort is a usage error (D6: 2, BACK-2066)."""
    r = _run_reveal_direct('calls', '.', '--format', fmt)
    assert r.returncode == 2
    assert 'calls needs a question' in r.stdout + r.stderr  # current flags, not retired keys (BACK-2896)


@pytest.mark.parametrize('fmt', FORMATS)
def test_json_missing_key_exits_nonzero(proj, fmt):
    r = _run_reveal_direct('json://data.json/nokey', '--format', fmt)
    assert r.returncode == 2  # BACK-2367: an invalid key selection is invalid_request.
    assert 'Key not found' in r.stdout + r.stderr


@pytest.mark.parametrize('fmt', FORMATS)
def test_codex_unknown_resource_exits_nonzero(proj, fmt):
    """BACK-1520; an unknown resource is an invalid request, exit 2 (D6, BACK-2700)."""
    r = _run_reveal_direct('codex://nonexistent_zz_1059', '--format', fmt)
    assert r.returncode == 2
    assert 'Unknown codex:// resource' in r.stdout + r.stderr


@pytest.mark.parametrize('fmt', FORMATS)
def test_claude_without_a_projects_dir_exits_nonzero(proj, fmt, monkeypatch):
    """BACK-1525: on a machine with no Claude install the listing is an error, not an
    empty success."""
    # Patch the class the registry serves: a test that reloads the adapter module
    # replaces it, and a class imported at the top of this file would then be stale.
    monkeypatch.setattr(get_adapter_class('claude'), 'CONVERSATION_BASE',
                        proj / 'no-claude' / 'projects')
    r = _run_reveal_direct('claude://sessions', '--format', fmt)
    assert r.returncode == 2  # BACK-2884: a store that is not there is a bad request naming it (an unreadable one is 3)
    if fmt == 'json':
        payload = _json(r)
        assert payload['meta']['errors'][0]['code'] == 'invalid_request'
        assert 'No Claude Code session data' in payload['error']


@pytest.mark.parametrize('fmt', FORMATS)
def test_codex_without_a_db_exits_nonzero(proj, fmt, monkeypatch):
    """BACK-2618: confirmed missing required Codex index is invalid input (2)."""
    monkeypatch.setattr(get_adapter_class('codex'), 'CODEX_DB',
                        proj / 'no-codex' / 'state_5.sqlite')
    r = _run_reveal_direct('codex://', '--format', fmt)
    assert r.returncode == 2
    assert 'Codex DB not found' in r.stdout + r.stderr

    if fmt == 'json':
        payload = _json(r)
        assert payload['meta']['session_catalog']['source_present'] is False
        assert payload['meta']['session_catalog']['failed_operations'] == 0
        assert payload['meta']['errors'] == []

@pytest.mark.parametrize('fmt', FORMATS)
def test_help_unknown_schema_exits_nonzero(proj, fmt):
    r = _run_reveal_direct('help://schemas/nonexistent_zz_1059', '--format', fmt)
    assert r.returncode == 2  # a page naming nothing is an invalid request (D6; it exited 1, BACK-2773)


@pytest.mark.parametrize('fmt', FORMATS)
def test_bare_help_schemas_is_an_index_not_an_error(proj, fmt):
    r = _run_reveal_direct('help://schemas', '--format', fmt)
    assert r.returncode == 0
    if fmt == 'json':
        payload = _json(r)
        assert payload['type'] == 'adapter_schema_index'
        assert 'error' not in payload
        assert 'ast' in payload['available_adapters']
    else:
        assert 'Available Adapters' in r.stdout


@pytest.mark.parametrize('uri, scheme', [
    ('json://data.json/nokey', 'json'),
    ('codex://nonexistent_zz_1059', 'codex'),
    ('help://schemas/nonexistent_zz_1059', 'help'),
    ('help://ast/nonexistent_section_1059', 'help'),
])
def test_the_error_is_reported_once_and_first(proj, uri, scheme):
    """The router prints the error line before rendering; renderers add only detail.
    Before, claude/codex/help/calls renderers each printed their own 'Error:' line."""
    r = _run_reveal_direct(uri)
    assert r.returncode == 2  # codex: an unknown resource (BACK-2700); help: a page naming nothing (D6, BACK-2773)
    assert r.stderr.startswith(f'Error ({scheme}://): '), r.stderr
    assert (r.stdout + r.stderr).count('Error') == 1, r.stdout + r.stderr


@pytest.mark.until_cut
def test_a_calls_uri_error_is_reported_once_and_first(proj):
    test_the_error_is_reported_once_and_first(proj, 'calls://.', 'calls')


@pytest.mark.parametrize('argv', [('calls', '.', '--callers', 'main'), ('json://data.json/a',), ('ast', '.')],
                         ids=['calls', 'json', 'ast'])
@pytest.mark.parametrize('fmt', FORMATS)
def test_a_real_answer_still_exits_zero(proj, fmt, argv):
    """Positive control: the seam only fires on a failed outcome."""
    r = _run_reveal_direct(*argv, '--format', fmt)
    assert r.returncode == 0, r.stderr


@pytest.mark.until_cut
@pytest.mark.parametrize('uri', ['calls://.?target=main', 'ast://.'])
@pytest.mark.parametrize('fmt', FORMATS)
def test_a_real_uri_answer_still_exits_zero(proj, fmt, uri):
    r = _run_reveal_direct(uri, '--format', fmt)
    assert r.returncode == 0, r.stderr
