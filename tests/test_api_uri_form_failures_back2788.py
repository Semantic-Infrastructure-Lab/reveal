"""``api.query(URI)`` raises a declared noun's failed answer as the noun form does (D21, BACK-2788).

The CLI answers a declared noun's URI through its declared route, which exits on the answer's execution facts: 2 for
an invalid request, 3 for a failed analysis. The noun form of ``api.query`` maps those facts to exceptions
(``typed._failure``: ``RequestValidationError`` with the CLI's message; the cause, or ``AnalysisFailedError`` carrying
the document). The URI form returned the failed document instead: ``json://F?view=value&where=a~~~`` returned
``error: Unknown query: a~~~`` where ``reveal`` exited 2 (that term is a condition since BACK-3514), and
``ast://bad.xml`` returned an ``analysis_failed`` answer where it exits 3. The URI form now maps the same facts through the same mapping.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.errors import AnalysisFailedError, RequestValidationError


@pytest.fixture
def fx(tmp_path, monkeypatch):
    (tmp_path / 'd').mkdir()
    (tmp_path / 'd' / 'ok.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'd.json').write_text('{"a": 1}\n', encoding='utf-8')
    (tmp_path / 'obj.json').write_text('{"present": 1}\n', encoding='utf-8')
    (tmp_path / 'bad.json').write_text('{"a": ', encoding='utf-8')
    (tmp_path / 'bad.xml').write_text('<a><b>', encoding='utf-8')
    (tmp_path / 'mixed').mkdir()
    (tmp_path / 'mixed' / 'ok.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'mixed' / 'bad.xml').write_text('<a><b>', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _cli(*request):
    run = _run_reveal_direct(*request, '--format', 'json')
    return run.returncode, json.loads(run.stdout)


def test_sibling_the_noun_form_raises_it(fx):
    with pytest.raises(RequestValidationError, match='^Key not found: absent$'):
        api.query('json', 'd.json/absent', view='value')


def _assert_raises_with_the_document(cli, call):
    code, document = _cli(*cli)
    assert code == 3
    with pytest.raises(AnalysisFailedError) as raised:
        call()
    failed = raised.value.result
    assert failed is not None and failed['type'] == document['type'] == 'ast_query'
    assert failed['source'] == document['source'] == 'bad.xml'
    assert 'analysis_failed' in [w['type'] for w in failed['meta']['warnings']]
    assert 'XML parse error' in str(raised.value)


def test_a_failed_noun_analysis_raises_with_the_document(fx):
    _assert_raises_with_the_document(('ast', 'bad.xml'), lambda: api.query('ast', 'bad.xml'))


def test_sibling_the_noun_form_raises_the_failed_analysis(fx):
    with pytest.raises(AnalysisFailedError, match='XML parse error'):
        api.query('ast', 'bad.xml')


@pytest.mark.parametrize('request_words', [('json', 'd.json', '--view', 'value'), ('json', 'obj.json/present'),
                                           ('ast', 'd'), ('ast', 'mixed')])
def test_control_a_noun_answer_the_cli_exits_0_on_returns(fx, request_words):
    assert _cli(*request_words)[0] == 0
    noun, target, *flags = request_words
    assert isinstance(api.query(noun, target, **({'view': flags[1]} if flags else {})), dict)


def _assert_raised_cause_is_unchanged(cli, call):
    """A source that cannot be parsed raises its own ValueError before any answer (the CLI's exit 3, its cause)."""
    assert _cli(*cli)[0] == 3
    with pytest.raises(ValueError, match='not valid JSON') as raised:
        call()
    assert not isinstance(raised.value, RequestValidationError)


def test_control_a_raised_noun_cause_is_unchanged(fx):
    _assert_raised_cause_is_unchanged(('json', 'bad.json'), lambda: api.query('json', 'bad.json'))
