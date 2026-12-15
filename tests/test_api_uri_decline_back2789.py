"""``api.query(URI)`` returns a decline as the noun form does (D21, BACK-2789; BACK-2760).

A request that genuinely does not apply to its target (``NotApplicableError``: a tree with no test files for
``patches``/``testability``, a directory outside every repository for ``git``, two JSON files for ``diff``) is no
failure: the CLI's declared route answers it with exit 0 and a declined document (``applicable: false``, the reason, a
``not_applicable`` warning; BACK-1210), and the noun form of ``api.query`` returns that document. The URI form raised
``NotApplicableError`` instead. D21 (Scott 2026-11-24): one failure meaning across transports, so the URI form returns
the declined document the noun form returns. A failed answer still raises and a findings answer still returns.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.errors import PathNotFoundError, RequestValidationError

APP = 'def f():\n    return 1\n\n\ndef g():\n    return f()\n'

# (URI, noun, target, the noun's CLI words): one request per decline source, spelled with no query string. An
# analysis-only scheme's URI (patches://, the retired testability://) answers with its request note until the cut,
# then is refused; the resource URIs (git://, diff://) stay.
DECLINES = [
    pytest.param('patches://notests', 'patches', 'notests', ('patches', 'notests'), id='patches-no-tests',
                 marks=pytest.mark.until_cut),
    pytest.param('testability://notests', 'testability', 'notests', ('testability', 'notests'),
                 id='testability-no-tests', marks=pytest.mark.until_cut),
    pytest.param('git://nogit', 'git', 'nogit', ('git', 'nogit'), id='git-outside-a-repository'),
    pytest.param('diff://json://a.json:json://b.json', 'diff', 'json://a.json:json://b.json',
                 ('diff', 'json://a.json', 'json://b.json'), id='diff-json'),
]
# (the noun's CLI words, noun, target, its api keywords): the noun forms, which stay; testability's is
# ``patches --view pressure``, the same answer.
NOUN_DECLINES = [
    pytest.param(('patches', 'notests'), 'patches', 'notests', {}, id='patches-no-tests'),
    pytest.param(('patches', 'notests', '--view', 'pressure'), 'patches', 'notests', {'view': 'pressure'},
                 id='patches-pressure-no-tests'),
    pytest.param(('testability', 'notests'), 'testability', 'notests', {}, id='testability-no-tests',
                 marks=pytest.mark.until_cut),
    pytest.param(('git', 'nogit'), 'git', 'nogit', {}, id='git-outside-a-repository'),
    pytest.param(('diff', 'json://a.json', 'json://b.json'), 'diff', 'json://a.json:json://b.json', {},
                 id='diff-json'),
]


@pytest.fixture
def fx(tmp_path, monkeypatch):
    for name in ('notests', 'nogit'):
        (tmp_path / name).mkdir()
        (tmp_path / name / 'app.py').write_text(APP, encoding='utf-8')
    (tmp_path / 'a.json').write_text('{"a": 1}\n', encoding='utf-8')
    (tmp_path / 'b.json').write_text('{"a": 2}\n', encoding='utf-8')
    (tmp_path / 'd.json').write_text('{"a": 1}\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _needs(uri):
    if uri.startswith('git://'):
        pytest.importorskip('pygit2')


def _cli(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    return run.returncode, json.loads(run.stdout)


def _answer(document):
    """*document* without its retirement notes, which each transport renders in its own spelling (an analysis-only
    scheme's URI says its request note even with no query string; ``testability`` notes as a retired noun; BACK-2716)."""
    meta = dict(document['meta'])
    meta['warnings'] = [w for w in meta['warnings'] if w.get('type') != 'retired_spelling']
    return {**document, 'meta': meta}


def _notes(document):
    return [w['field'] for w in document['meta']['warnings'] if w.get('type') == 'retired_spelling']


@pytest.mark.parametrize('uri, noun, target, words', DECLINES)
def test_the_uri_form_returns_the_declined_document_the_noun_form_returns(fx, uri, noun, target, words):
    _needs(uri)
    declined = api.query(uri)
    assert _answer(declined) == _answer(api.query(noun, target))
    assert declined['applicable'] is False
    assert 'not_applicable' in [w['type'] for w in declined['meta']['warnings']]


@pytest.mark.parametrize('uri, noun, target, words', DECLINES)
def test_the_uri_forms_decline_is_the_clis_document_with_the_same_notes(fx, uri, noun, target, words):
    _needs(uri)
    code, document = _cli(uri)
    assert code == 0
    declined = api.query(uri)
    assert _answer(declined) == _answer(document)
    assert _notes(declined) == _notes(document)


@pytest.mark.parametrize('words, noun, target, keywords', NOUN_DECLINES)
def test_sibling_the_noun_form_returns_the_clis_decline(fx, words, noun, target, keywords):
    _needs(f'{noun}://')
    code, document = _cli(*words)
    assert code == 0
    answer = api.query(noun, target, **keywords)
    assert answer['applicable'] is False and answer['reason']
    assert answer == document


def test_a_typed_keyword_on_a_declined_uri_returns_the_decline(fx):
    _needs('git://')
    declined = api.query('git://nogit', limit=3)
    assert declined['applicable'] is False
    assert declined['type'] == 'git_repository'


@pytest.mark.until_cut
def test_a_typed_keyword_on_a_declined_analysis_uri_returns_the_decline(fx):
    declined = api.query('patches://notests', limit=3)
    assert declined['applicable'] is False
    assert declined['type'] == 'patches_scan'


def test_a_declines_unread_keyword_is_named_alike_in_both_forms(fx):
    """A keyword the declined answer never read is named by the one shared warning on both forms (BACK-2696, BACK-2792:
    the URI form opens the query-key log the noun form's dispatch opens)."""
    _needs('git://')
    uri_form = api.query('git://nogit', limit=3)
    assert 'control_unread_by_data' in [w['type'] for w in uri_form['meta']['warnings']]
    assert _answer(uri_form) == _answer(api.query('git', 'nogit', limit=3))


@pytest.mark.until_cut
def test_an_analysis_uri_declines_unread_keyword_is_named_alike_in_both_forms(fx):
    assert _answer(api.query('patches://notests', limit=3)) == _answer(api.query('patches', 'notests', limit=3))


def test_control_a_failed_answer_still_raises(fx):
    with pytest.raises(PathNotFoundError, match='^Path not found: nope$'):
        api.query('ast', 'nope')
    with pytest.raises(PathNotFoundError, match='^Path not found: nope.json$'):
        api.query('json://nope.json')
    with pytest.raises(RequestValidationError, match='^Unknown query: a~~~$'):
        api.query('json://d.json', view='value', where='a~~~')


@pytest.mark.until_cut
def test_control_a_failed_query_string_answer_still_raises(fx):
    with pytest.raises(PathNotFoundError, match='^Path not found: nope$'):
        api.query('ast://nope')
    with pytest.raises(RequestValidationError, match='^Unknown query: a~~~$'):
        api.query('json://d.json?view=value&where=a~~~')


def test_control_a_test_root_that_does_not_exist_still_raises(fx):
    """The request check runs before the analysis could decline (BACK-2325): an invalid request, exit 2."""
    assert _cli('patches', 'notests', '--view', 'pressure', '--test-paths', 'nope')[0] == 2
    with pytest.raises(RequestValidationError, match='^Test path not found: nope$'):
        api.query('patches', 'notests', view='pressure', test_paths='nope')


@pytest.mark.until_cut
def test_control_a_test_root_that_does_not_exist_still_raises_on_the_retired_noun(fx):
    assert _cli('testability', 'notests', '--test-paths', 'nope')[0] == 2
    with pytest.raises(RequestValidationError, match='^Test path not found: nope$'):
        api.query('testability://notests?test-paths=nope')


def test_control_a_findings_answer_still_returns(fx):
    answer = api.query('json://d.json')
    assert answer['type'] == 'json_value'
    assert 'applicable' not in answer
    assert answer['source'] == api.query('json', 'd.json')['source'] == 'd.json'
    calls = api.query('calls', 'notests', callers='f')
    assert calls['type'] == 'calls_query' and 'applicable' not in calls and calls['source'] == 'notests'


@pytest.mark.until_cut
def test_control_an_analysis_uris_findings_answer_still_returns(fx):
    answer = api.query('calls://notests?callers=f')
    assert answer['type'] == 'calls_query'
    assert 'applicable' not in answer
    assert answer['source'] == api.query('calls', 'notests', callers='f')['source'] == 'notests'
