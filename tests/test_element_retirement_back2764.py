"""The element-retirement seam (BACK-2764): one ``target:SCHEME.element`` RETIREMENTS row lets a scheme that binds its
query keep answering a positional element, with its note; a bound noun with no row refuses it as before.

Shared owners: ``cli/invocation.py`` (the rows and ``element_retirement``), the CLI's URI route (``uri._resolve``, which
also classifies a bound constructor's refusal as the request's fault) and ``api.query``. Effect on every noun: only
``help://``, ``reveal://`` and ``diff://`` have a row; every other bound noun (env, stats, sqlite, json, the analysis
nouns...) refuses an element exactly as before. The row is read whether or not the scheme binds its query (BACK-2768):
``diff://`` bound nothing then; it is a declared noun since BACK-2214, so no unbound scheme has a row now, and the seam is
held by a plugin given a row (tests/undeclared_plugin.py). On the declared route (``reveal diff://L:R NAME`` is read by
diff's own parser) the row's element joins the resource (``declared.legacy_element_resource``).

The real rows are refused now. The seam itself is held by the plugin's test-owned row at the note stage, and the
refusals with no row are checked at the error stage.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_direct  # noqa: E402
from undeclared_plugin import undeclared_plugin  # noqa: E402,F401  (a fixture: the plugin that declares nothing)

from reveal.cli.invocation import RETIREMENTS, element_retirement  # noqa: E402

pytestmark = [pytest.mark.unit]


def test_no_unbound_scheme_has_a_row():
    """Effect on every noun of reading the row for an unbound scheme too (BACK-2768): diff:// was the one, and it binds
    its query since its declaration (BACK-2214), so no unbound scheme gains a note."""
    import reveal.adapters  # noqa: F401
    from reveal.adapters.base import get_adapter_class, list_supported_schemes
    from reveal.adapters.factory import uses_bound_query_call
    unbound = [s for s in list_supported_schemes() if not uses_bound_query_call(get_adapter_class(s))]
    assert 'diff' not in unbound and 'domain' in unbound
    assert [s for s in unbound if element_retirement(s)] == []


@pytest.fixture
def plugin_with_a_row(undeclared_plugin, monkeypatch):  # noqa: F811
    """The seam for an unbound scheme: a plugin that declares nothing, given a target:SCHEME.element row."""
    from reveal.cli.invocation import Retirement
    monkeypatch.setitem(RETIREMENTS, f'target:{undeclared_plugin}.element',
                        Retirement(f'{undeclared_plugin}://X NAME', f'{undeclared_plugin}://X/NAME', 'note'))
    return f'{undeclared_plugin}://x'


def _diff_pair(tmp_path):
    a, b = tmp_path / 'ok.py', tmp_path / 'ok2.py'
    a.write_text('def ok():\n    return 1\n', encoding='utf-8')
    b.write_text('def ok():\n    return 2\n', encoding='utf-8')
    return f'diff://{a.as_posix()}::{b.as_posix()}'


def _noted(doc):
    return [w['field'] for w in (doc.get('meta') or {}).get('warnings') or [] if w.get('code') == 'retired_spelling']


def test_cli_an_unbound_scheme_with_a_row_answers_its_element_with_the_note(plugin_with_a_row, monkeypatch):
    run = _run_reveal_direct(plugin_with_a_row, 'ok', '--format', 'json')
    assert run.returncode == 0, run.stderr
    doc = json.loads(run.stdout)
    assert doc['name'] == 'ok' and _noted(doc) == ['target:undeclared.element']
    monkeypatch.delitem(RETIREMENTS, 'target:undeclared.element')  # the row is the whole switch: without it, no note
    run = _run_reveal_direct(plugin_with_a_row, 'ok', '--format', 'json')
    assert run.returncode == 0 and _noted(json.loads(run.stdout)) == [], run.stderr


def test_api_an_unbound_scheme_with_a_row_answers_its_element_with_the_note(plugin_with_a_row, monkeypatch):
    from reveal import api
    doc = api.query(plugin_with_a_row, 'ok')
    assert doc['name'] == 'ok' and _noted(doc) == ['target:undeclared.element']
    monkeypatch.delitem(RETIREMENTS, 'target:undeclared.element')
    doc = api.query(plugin_with_a_row, 'ok')
    assert doc['name'] == 'ok' and _noted(doc) == []


def test_cli_diff_embedded_element_answers_without_a_note(tmp_path):
    """The replacement the diff row names, ``diff://L::R/ok``, answers the element with no note."""
    run = _run_reveal_direct(f'{_diff_pair(tmp_path)}/ok', '--format', 'json')
    assert run.returncode == 0, run.stderr
    doc = json.loads(run.stdout)
    assert doc['type'] == 'diff_element' and doc['name'] == 'ok' and _noted(doc) == []


@pytest.mark.expects_refusal
def test_cli_diff_positional_element_is_refused_at_the_cut(tmp_path, monkeypatch):
    """With its row at the error stage (as the cut leaves it), ``reveal diff://L::R ok`` exits 2 naming the URI form."""
    from dataclasses import replace
    monkeypatch.setitem(RETIREMENTS, 'target:diff.element', replace(RETIREMENTS['target:diff.element'], stage='error'))
    run = _run_reveal_direct(_diff_pair(tmp_path), 'ok', '--format', 'json')
    assert run.returncode == 2, run.stderr
    assert 'use diff://LEFT:RIGHT/ELEMENT' in run.stderr and json.loads(run.stdout)['error'], run.stderr


# --- the CLI's URI route (uri._resolve) ------------------------------------------------------------------------------

def test_every_other_bound_noun_has_no_row():
    """Effect on every noun: of the schemes that bind their query, only help://, reveal:// and diff:// keep an element."""
    import reveal.adapters  # noqa: F401
    from reveal.adapters.base import get_adapter_class, list_supported_schemes
    from reveal.adapters.factory import uses_bound_query_call
    bound = [s for s in list_supported_schemes() if uses_bound_query_call(get_adapter_class(s))]
    assert {'env', 'stats', 'metrics', 'json', 'sqlite'} <= set(bound)
    assert [s for s in bound if s not in ('help', 'reveal', 'diff') and element_retirement(s)] == []


def test_cli_a_bound_noun_without_a_row_still_refuses_the_element():
    run = _run_reveal_direct('env://', 'PATH', '--format', 'json')
    assert run.returncode == 2, run.stderr
    assert "env:// takes no positional element ('PATH')" in run.stdout + run.stderr


@pytest.mark.parametrize('uri', ['metrics://.?bogus=1'])
def test_cli_an_unqualified_bound_constructor_refusal_is_the_invalid_request(uri):
    """stats:// (and help://, reveal:// once they bind) refuse an unknown key while binding: exit 2, as metrics:// does;
    an unqualified operation counted it as a failed answer, exit 1."""
    run = _run_reveal_direct(uri, '--format', 'json')
    assert run.returncode == 2, (uri, run.returncode, run.stderr)
    assert "unsupported control 'bogus'" in run.stdout + run.stderr, run.stderr
    json.loads(run.stdout)  # the invalid-request JSON document


# --- api.query -------------------------------------------------------------------------------------------------------

def test_api_a_bound_noun_without_a_row_still_refuses_the_element():
    from reveal import api
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError, match=r"env:// takes no positional element \('PATH'\)"):
        api.query('env://', 'PATH')
