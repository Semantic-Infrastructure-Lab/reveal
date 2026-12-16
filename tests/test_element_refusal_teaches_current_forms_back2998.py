"""A refused positional element names a request that still answers at 1.0 (COMMAND_MODEL "Retirement notes", BACK-2998).

``reveal git://proj serve`` taught ``git://<path>[/<subpath>][@<ref>][?<query>]``: the query string retires at the cut
(``git://`` queries note their ``--flags``), so after it the refusal named a spelling that itself refuses. json:// taught
flags for the same refusal. One owner builds the sentence from the scheme's declared ``uri_syntax``
(``adapters.base.unread_element_message``), so the cases are generated from the registry: every public scheme that
refuses an element, at the note stage and at the error stage, and none may name a retiring spelling.
"""
import json
import re
import sqlite3

import pytest

from conftest import _run_reveal_in
from reveal.adapters.base import get_adapter_class, get_renderer_class, list_public_schemes, unread_element_message
from reveal.adapters.factory import uses_bound_query_call
from reveal.cli import invocation
from reveal.cli.invocation import RETIREMENTS, element_retirement

QUERY_FORM = re.compile(r'\?[\w<\[{]')  # ?key=, ?<query>, ?[param]: a URI query string
FLAG = re.compile(r'(?<![\w-])--[a-z][a-z-]*')


def refuses_an_element(scheme):
    """Whether the URI route refuses ``scheme``'s positional element (``_resolve`` in ``cli/routing/uri.py``): a class
    that binds its query as a declared noun, or one with no element view and no legacy constructor."""
    adapter, renderer = get_adapter_class(scheme), get_renderer_class(scheme)
    if element_retirement(scheme) is not None:  # help://, diff://, reveal:// still answer theirs until the cut
        return False
    return uses_bound_query_call(adapter) or (
        renderer is not None and not hasattr(renderer, 'render_element') and not getattr(adapter, 'LEGACY_INIT', True))


# Schemes that retire whole (``scheme:X`` rows) are refused before their element is read at the cut.
SCHEMES = [scheme for scheme in list_public_schemes()
           if f'scheme:{scheme}' not in RETIREMENTS and refuses_an_element(scheme)]


def retiring_names(scheme, text):
    """What *text* names that the cut refuses: a query string, or a flag this noun retired (its own ``flag:NOUN.--x`` or
    ``param:NOUN.x`` row, as ``tests/test_refusal_names_a_runnable_command_back2973.py`` judges replacements). A global
    ``flag:--x`` row retires the bare discovery use, which a noun may declare for itself (markdown ``--explain``)."""
    named = [match.group(0) for match in QUERY_FORM.finditer(text)]
    for flag in FLAG.findall(text):
        rows = {f'flag:{scheme}.{flag}', f'param:{scheme}.{flag[2:].replace("-", "_")}'} & set(RETIREMENTS)
        named += [flag for row in rows if RETIREMENTS[row].stage != 'phase7']
    return named


def test_the_walk_reaches_the_schemes_whose_refusal_was_measured_by_hand():
    """Positive control: the generated list holds the schemes the refusal was found on and a declared noun."""
    assert {'git', 'json', 'sqlite', 'xlsx', 'env', 'claude'} <= set(SCHEMES)
    assert 'calls' in SCHEMES or 'imports' in SCHEMES


@pytest.mark.parametrize('stage', ['note', 'error'])
@pytest.mark.parametrize('scheme', SCHEMES)
def test_the_refusal_of_an_element_names_no_spelling_the_cut_refuses(monkeypatch, scheme, stage):
    monkeypatch.setattr(invocation, 'REQUEST_STAGE', stage)
    text = unread_element_message(get_adapter_class(scheme), scheme, 'serve')
    assert text.startswith(f"{scheme}:// takes no positional element ('serve')")
    assert retiring_names(scheme, text) == [], text


def test_the_check_bites_on_the_form_git_taught():
    """Negative control: the sentence as it was is caught."""
    old = "git:// takes no positional element ('serve'); name it in the URI: git://<path>[/<subpath>][@<ref>][?<query>]"
    assert retiring_names('git', old) == ['?<']
    flags = "json:// takes no positional element ('a'); name it in the URI: json://<file>[/key] [--where EXPR]... [--view VIEW]"
    assert retiring_names('json', flags) == []  # control: the flag form json teaches is clean
    assert retiring_names('git', 'git:// ... [--no-merges]') == ['--no-merges']  # a flag the noun retired


@pytest.fixture
def resources(tmp_path):
    (tmp_path / 'f.json').write_text('{"a": 1}', encoding='utf-8')
    conn = sqlite3.connect(str(tmp_path / 'x.db'))
    conn.execute('CREATE TABLE users (id INTEGER)')
    conn.commit()
    conn.close()
    return tmp_path


@pytest.mark.parametrize('stage', ['note', 'error'])
@pytest.mark.parametrize('uri', ['git://.', 'json://f.json', 'sqlite://x.db', 'env://'])
def test_the_command_line_refusal_is_the_same_sentence(monkeypatch, resources, uri, stage):
    """The CLI route prints the owner's sentence, at either stage, in text and in JSON."""
    monkeypatch.setattr(invocation, 'REQUEST_STAGE', stage)
    scheme = uri.partition('://')[0]
    expected = unread_element_message(get_adapter_class(scheme), scheme, 'serve')
    shown = _run_reveal_in(resources, uri, 'serve', '--format', 'json')
    assert shown.returncode == 2, shown.stdout + shown.stderr
    assert json.loads(shown.stdout)['error'] == expected
    assert retiring_names(scheme, expected) == []
