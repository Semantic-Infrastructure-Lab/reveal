"""Codex's vocabulary under D20 (BACK-2618, rulings Q1-Q4).

Before, Codex spelled its options with words of its own: ``?filter=TEXT`` (a title or first-message substring),
``?search=TEXT`` (content search), ``?full`` (expanded exchange text) and the presence flags ``?last``, ``?tokens`` and
``?goal``, which selected the last agent message, the token rows or the goal whatever value they had
(``?last=false`` selected it too) and silently won over the path's view (``codex://UUID/tools?last``). The session
views were path segments only.

Now each word is a legacy spelling of a shared control with a ``param:codex.*`` row, refused:
``filter`` is ``--where 'session~=TEXT'`` (the Claude precedent, closed field ``session``, the same population),
``full`` is ``--detail full``, and ``last``/``tokens``/``goal`` are ``--view last|tokens|goal``; each answers exactly
as its replacement, JSON and text. A path's view is ``--view NAME`` too; a path view and a different ``--view`` are two
answers (exit 2 naming both), an equal one is one selection. A false or malformed presence value exits 2 naming the
view. ``search`` answers as ``--match`` except that its JSON ``query`` stays a string where match echoes a list of
terms, so it is a standalone legacy operation with its own note naming ``--match``, and no request note. The old
words are URI spellings only: ``reveal codex`` never shipped them as flags (``--filter``, ``--search``, ``--full``,
``--last``, ``--tokens`` and ``--goal`` exit 2 as unknown options).
"""
import json

import pytest

from codex_session_fixture import DOC_SESSION_ID as S, build_codex_home
from conftest import _run_reveal_direct
from reveal import api
from reveal.adapters.codex.adapter import CodexAdapter
from reveal.adapters.codex.params import PARAM_SPECS
from reveal.cli.invocation import RETIREMENTS
from reveal.errors import RequestValidationError, UnsupportedOverrideError


@pytest.fixture
def codex(tmp_path, monkeypatch):
    home = build_codex_home(tmp_path / 'home')
    monkeypatch.setattr(CodexAdapter, 'CODEX_HOME', home)
    monkeypatch.setattr(CodexAdapter, 'CODEX_DB', home / 'state_5.sqlite')
    monkeypatch.chdir(tmp_path)
    return home


def _json(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    return run, (json.loads(run.stdout) if run.stdout.strip().startswith('{') else {})


def _notes(doc):
    return [w.get('field') for w in (doc.get('meta') or {}).get('warnings', []) if w.get('code') == 'retired_spelling']


def _answer(doc):
    """The answer without its spelling: retirement notes (the request note and a row's own) and the command echo."""
    doc = json.loads(json.dumps(doc))
    meta = doc.get('meta') or {}
    meta['warnings'] = [w for w in meta.get('warnings', []) if w.get('code') != 'retired_spelling']
    doc.get('execution', {}).pop('command', None)
    return doc


# `reveal codex` never shipped, so the old words are not flags of the subcommand: a flag born deprecated would only
# retire again, and a --search flag would make ?search='s request note recommend a retiring spelling (manager ruling 2
# after Step 6; COMMAND_MODEL "Retirement notes"). The URI words keep their rows; the flags are unknown options.
_OLD_FLAGS = [('--filter', 'auth', 'sessions'), ('--search', 'auth', 'sessions'), ('--full', None, f'{S}/exchanges'),
              ('--last', None, S), ('--tokens', None, S), ('--goal', None, S)]


@pytest.mark.parametrize('flag,value,resource', _OLD_FLAGS, ids=[row[0] for row in _OLD_FLAGS])
@pytest.mark.parametrize('form', ['subcommand', 'uri'])
def test_the_old_words_are_not_codex_flags(codex, form, flag, value, resource):
    argv = ['codex', resource] if form == 'subcommand' else [f'codex://{resource}']
    run, doc = _json(*argv, flag, *([value] if value else []))
    assert run.returncode == 2, (run.stdout[:300], run.stderr)
    assert flag in run.stderr, run.stderr
    assert 'param:codex' not in json.dumps(doc)  # refused, not answered with a note


WORDS = ('filter', 'search', 'full', 'last', 'tokens', 'goal')


def test_the_rows_name_no_flag_and_only_search_is_standalone():
    rows = {word: RETIREMENTS.get(f'param:codex.{word}') for word in WORDS}
    assert all(row is not None for row in rows.values()), rows
    assert [word for word, row in rows.items() if row.standalone] == ['search']
    assert '--match TEXT' in rows['search'].replacement
    assert [word for word, row in rows.items() if '--' in row.old] == []  # the old spelling is the URI word only
    assert not any(spelling.flag for spec in PARAM_SPECS for spelling in spec.legacy)
    assert next(spec for spec in PARAM_SPECS if spec.name == 'search').cli is None


def test_the_typed_api_takes_the_canonical_keywords(codex):
    canonical = api.query('codex', 'sessions', where='session~=auth')
    assert canonical['total'] == 1 and _notes(canonical) == []
    assert _answer(api.query('codex://sessions/', where='session~=auth')) == _answer(canonical)
    last = api.query('codex', S, view='last')
    assert last['type'] != 'codex_session_overview' and _notes(last) == []
    assert _answer(api.query(f'codex://{S}', view='last')) == _answer(last)
    # The legacy keywords are URI spellings: the noun form takes the subcommand's flags, which they are not (as
    # Claude's filter=).
    for keywords in ({'last': True}, {'filter': 'auth'}, {'full': True}):
        with pytest.raises(UnsupportedOverrideError, match=next(iter(keywords))):
            api.query('codex', S, **keywords)


# --- Q2: the where population -------------------------------------------------------------------------------

def test_where_terms_and_and_a_bare_session_key_is_the_same_filter(codex):
    _run, both = _json('codex', 'sessions', '--where', 'session~=auth', '--where', 'session~=module')
    _run, neither = _json('codex', 'sessions', '--where', 'session~=auth', '--where', 'session~=nomatch')
    assert (both['total'], neither['total']) == (1, 0)
    assert both['where'] == ['session~=auth', 'session~=module']


def test_where_names_its_one_field(codex):
    run, doc = _json('codex', 'sessions', '--where', 'title~=auth')
    assert run.returncode == 2 and 'session~=TEXT' in run.stderr


def test_an_empty_where_is_an_invalid_request(codex):
    """The empty-term ruling (Scott 2026-11-22, BACK-2736): an empty term exits 2 naming the spelling."""
    run, _empty = _json('codex', 'sessions', '--where', '')
    assert run.returncode == 2 and '--where needs a term' in run.stderr


# --- Q1: search and --match --------------------------------------------------------------------------------


def test_repeated_match_terms_and_per_session(codex):
    _run, both = _json('codex', 'sessions', '--match', 'auth', '--match', 'simplify')
    _run, neither = _json('codex', 'sessions', '--match', 'auth', '--match', 'nomatch')
    assert (both['total'], neither['total']) == (1, 0)
    assert both['query'] == {'match': ['auth', 'simplify']}


# --- Q3: views ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize('view', ['messages', 'tools', 'errors', 'shell', 'workflow', 'timeline', 'digest',
                                  'exchanges'])
def test_a_path_view_is_the_view_flag(codex, view):
    path, path_doc = _json(f'codex://{S}/{view}')
    flag, flag_doc = _json('codex', S, '--view', view)
    both, both_doc = _json(f'codex://{S}/{view}', '--view', view)
    assert path.returncode == flag.returncode == both.returncode == 0, flag.stderr
    assert _answer(path_doc) == _answer(flag_doc) == _answer(both_doc)


def test_the_overview_view_is_the_default(codex):
    _run, default = _json('codex', S)
    _run, overview = _json('codex', S, '--view', 'overview')
    assert _answer(default) == _answer(overview) and overview['type'] == 'codex_session_overview'


@pytest.mark.parametrize('argv,names', [
    ((f'codex://{S}/tools', '--view', 'messages'), ('view=messages', 'tools')),
    ((f'codex://{S}/message/0', '--view', 'messages'), ('view=messages', 'message/0')),
    (('codex://sessions', '--view', 'tools'), ('view=tools', 'codex://sessions')),
])
def test_two_different_selections_exit_2_naming_both(codex, argv, names):
    run, doc = _json(*argv)
    assert run.returncode == 2, run.stderr
    assert all(name in run.stderr for name in names), run.stderr
    assert doc.get('meta', {}).get('errors') and doc['meta']['errors'][0]['code'] == 'invalid_request'


def test_two_selections_are_refused_on_the_api_too(codex):
    with pytest.raises(RequestValidationError, match='messages'):
        api.query(f'codex://{S}/tools', view='messages')


# --- Q4: last, tokens and goal ------------------------------------------------------------------------------


# --- full and detail -------------------------------------------------------------------------------------------


# --- negative controls ----------------------------------------------------------------------------------------

def test_the_catalog_and_matches_answer_as_before(codex):
    _run, bare = _json('codex://sessions/')
    assert bare['type'] == 'codex_session_list' and bare['total'] == 1 and _notes(bare) == []
    run, capped = _json('codex', 'sessions', '--match', 'refactor', '--matches', '1')
    assert run.returncode == 0 and _notes(capped) == []
    assert capped['total'] == 1 and all(row['match_count'] <= 1 for row in capped['sessions'])
    assert capped['query'] == {'match': ['refactor']}
