"""Codex applicability (COMMAND_MODEL "Applicability", BACK-2656 Step 2d).

The path selects most Codex answers (the session catalog, a session's overview and its sub-views, config, info and
the other named resources), and three flags select a session's answer without being operations (Scott 2026-11-18, Q5:
``last`` the last agent message, ``tokens`` the per-request breakdown, ``goal`` the thread goal); each declares the
answer it selects. ``search`` selects the content search; ``filter`` narrows the session list; ``matches`` is the
search's; ``since``/``until`` bound a filtered or searched catalog (they require ``filter`` or ``search``); ``key`` is
config's; ``full`` is the paired exchanges'. A control on another answer is an invalid request with the one shared
message, on the URI, the URI with a flag and ``api.query``. Before, each answered: the ledger noted most of them,
exit 0; Codex printed its own "Unknown query param 'full' ... ignored"; ``filter`` beside ``search`` was dropped with
no word at all. The predictor named every resource a session overview; it now names the answer the path selects.

Since the vocabulary step (BACK-2618, rulings Q1-Q4) ``filter`` is ``where``'s legacy word, ``full`` ``detail``'s, and
``last``/``tokens``/``goal`` ``view``'s; a refusal names the control (its retirement note names the old spelling). The
selectors ``view`` and the legacy ``search`` are operations, judged against the answer the path selects: beside another
one they are two answers (exit 2 naming both), and the path wins the prediction.
"""
import json

import pytest

from codex_session_fixture import DOC_SESSION_ID as S, build_codex_home
from conftest import _run_reveal_direct
from reveal.adapters.codex.adapter import CodexAdapter
from reveal.errors import RequestValidationError

UNREAD_WARNINGS = ('unused_query_param', 'unused_flag', 'unknown_query_param')


@pytest.fixture
def codex(tmp_path, monkeypatch):
    home = build_codex_home(tmp_path / 'home')
    monkeypatch.setattr(CodexAdapter, 'CODEX_HOME', home)
    monkeypatch.setattr(CodexAdapter, 'CODEX_DB', home / 'state_5.sqlite')
    (tmp_path / 'rows.json').write_text('[{"n": 1}, {"n": 2}]', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return home


def _run(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    return run, (json.loads(run.stdout) if run.stdout.strip().startswith('{') else {})


def _unread(doc):
    return [w for w in (doc.get('meta') or {}).get('warnings') or [] if (w.get('code') or w.get('type'))
            in UNREAD_WARNINGS]


@pytest.mark.parametrize('argv,control,answer', [
    (('codex', '--key', 'model'), 'key', 'codex_session_list, default'),
    (('codex', '--match', 'auth', '--where', 'session~=auth'), 'where', 'codex_content_search, default'),
    (('codex', '--where', 'session~=auth', '--matches', '1'), 'matches', 'codex_session_list, default'),
    (('codex', f'{S}/messages', '--detail', 'full'), 'detail', 'codex_messages, default'),
    (('codex', S, '--view', 'last', '--detail', 'full'), 'detail', 'codex_messages, view'),
    (('codex', S, '--view', 'tokens', '--match', 'x'), 'match', 'codex_tokens, view'),
    (('codex', f'{S}/tools', '--until', '2030-01-01'), 'until', 'codex_tools, default'),
    (('codex', 'config', '--since', '2020-01-01'), 'since', 'codex_config, default'),
    (('codex', 'info', '--key', 'model'), 'key', 'codex_info, default'),
])
def test_codex_refuses_a_control_its_answer_does_not_read(codex, argv, control, answer):
    _assert_refused_as_unread(argv, control, answer)


def _assert_refused_as_unread(argv, control, answer):
    run, _doc = _run(*argv)
    assert run.returncode == 2, (run.returncode, run.stdout[:300], run.stderr)
    assert f"control '{control}' is not read by this answer ({answer}" in run.stderr, run.stderr
    assert f'{control} is read by: ' in run.stderr, run.stderr


@pytest.mark.until_cut
@pytest.mark.parametrize('argv,control,answer', [
    (('codex://?key=model',), 'key', 'codex_session_list, default'),                  # the ledger's note before
    (('codex://?search=auth&filter=auth',), 'where', 'codex_content_search, search'),  # silent before
    (('codex://?filter=auth&matches=1',), 'matches', 'codex_session_list, default'),
    ((f'codex://{S}/messages?full',), 'detail', 'codex_messages, default'),           # its own warning before
    ((f'codex://{S}?last&full',), 'detail', 'codex_messages, view'),                  # last selects the messages
    ((f'codex://{S}?view=tokens&match=x',), 'match', 'codex_tokens, view'),
    ((f'codex://{S}/tools?until=2030-01-01',), 'until', 'codex_tools, default'),
    (('codex://config?since=2020-01-01',), 'since', 'codex_config, default'),
    (('codex://info?key=model',), 'key', 'codex_info, default'),
    ((f'codex://{S}/messages', '--since', '2020-01-01'), 'since', 'codex_messages, default'),  # URI and a flag
])
def test_a_query_string_control_the_answer_does_not_read_is_refused(codex, argv, control, answer):
    _assert_refused_as_unread(argv, control, answer)


def _assert_bounds_need_a_filter_or_a_search(argv):
    run, _doc = _run(*argv)
    assert run.returncode == 2, (run.returncode, run.stderr)
    assert 'requires where or search or match' in run.stderr, run.stderr


@pytest.mark.parametrize('argv', [('codex', '--since', '2020-01-01'), ('codex', '--until', '2030-01-01'),
                                  ('codex', 'sessions', '--since', '2020-01-01')])
def test_codex_catalog_bounds_require_a_filter_or_a_search(codex, argv):
    """The bare session list lists every session; its date bounds apply only to a filter or a search (they answered
    the whole list before, with the ledger's note)."""
    _assert_bounds_need_a_filter_or_a_search(argv)


@pytest.mark.until_cut
@pytest.mark.parametrize('argv', [('codex://?since=2020-01-01',), ('codex://?until=2030-01-01',),
                                  ('codex://sessions', '--since', '2020-01-01')])
def test_query_string_catalog_bounds_require_a_filter_or_a_search(codex, argv):
    _assert_bounds_need_a_filter_or_a_search(argv)


def _assert_two_selections_refused(argv, names):
    run, _doc = _run(*argv)
    assert run.returncode == 2, (run.returncode, run.stderr)
    assert all(name in run.stderr for name in names), run.stderr


@pytest.mark.parametrize('argv,names', [
    (('codex', '--view', 'last'), ('view', 'codex://)')),
    ((f'codex://{S}/exchanges', '--view', 'last'), ('view', 'exchanges')),
    (('codex', 'info', '--view', 'last'), ('view', 'codex://info')),
    *((('codex', resource, '--view', 'last'), ('view', f'codex://{resource}'))
      for resource in ('memories', 'memories/pipeline', 'rules', 'skills', 'plugins')),
])
def test_codex_refuses_a_view_beside_a_path_that_answers(codex, argv, names):
    """A view beside a path that picks another answer (ruling Q3): exit 2 naming both."""
    _assert_two_selections_refused(argv, names)


@pytest.mark.until_cut
@pytest.mark.parametrize('argv,names', [
    (('codex://?last',), ('last', 'codex://)')),
    ((f'codex://{S}?search=auth',), ('search', f'codex://{S}')),
    ((f'codex://{S}/exchanges?full&last',), ('last', 'exchanges')),
    ((f'codex://{S}?last&tokens',), ('last', 'tokens')),
    ((f'codex://{S}?tokens&goal',), ('tokens', 'goal')),
    (('codex://info?last',), ('last', 'codex://info')),
    *(((f'codex://{resource}?last',), ('last', f'codex://{resource}'))
      for resource in ('memories', 'memories/pipeline', 'rules', 'skills', 'plugins')),
])
def test_codex_refuses_two_answer_selections(codex, argv, names):
    """A selector beside a path, or another selector, that picks another answer (ruling Q3): exit 2 naming both. A
    named resource answers itself, so last there selected nothing before but was unread with the ledger's note (exit 0);
    these resources have no execution facts on the generic route, yet the refusal is an invalid request, exit 2."""
    _assert_two_selections_refused(argv, names)


def test_codex_api_refuses_the_same_request(codex):
    from reveal import api
    with pytest.raises(RequestValidationError, match=r"control 'detail' is not read by this answer \(codex_messages"):
        api.query(f'codex://{S}/messages', detail='full')


def _assert_answers_quietly(*argv):
    run, doc = _run(*argv)
    assert run.returncode in (0, 3), (run.returncode, run.stderr)
    assert not _unread(doc), doc.get('meta')
    assert 'ignored' not in run.stderr and 'no effect' not in run.stderr, run.stderr


@pytest.mark.parametrize('argv', [
    ('codex', '--where', 'session~=auth', '--since', '2020-01-01', '--until', '2030-01-01'),
    ('codex', '--match', 'auth', '--since', '2020-01-01', '--matches', '1'),
    ('codex://',),
    (f'codex://{S}',),
    ('codex', f'{S}/exchanges', '--detail', 'full'),
    ('codex', S, '--view', 'last'),
    ('codex', S, '--view', 'tokens'),
    ('codex', S, '--view', 'goal'),
    ('codex', S, '--view', 'tools'),
    ('codex', f'{S}/tools', '--view', 'tools'),  # the path's view named again is one selection
    ('codex', 'sessions', '--match', 'auth', '--since', '2020-01-01'),
    ('codex', 'sessions', '--where', 'session~=auth'),
    ('codex', 'config', '--key', 'model'),
    ('json', 'rows.json', '--limit', '1'),  # a sibling noun's reading answer, unchanged
])
def test_codex_answers_where_its_controls_are_read(codex, argv):
    _assert_answers_quietly(*argv)


@pytest.mark.until_cut
@pytest.mark.parametrize('uri', [
    'codex://?filter=auth&since=2020-01-01&until=2030-01-01',
    'codex://?search=auth&since=2020-01-01&matches=1',
    'codex://',
    f'codex://{S}',
    f'codex://{S}/exchanges?full',
    f'codex://{S}?last',
    f'codex://{S}?tokens',
    f'codex://{S}?goal',
    f'codex://{S}?view=tools',
    f'codex://{S}/tools?view=tools',  # the path's view named again is one selection
    'codex://sessions?match=auth&since=2020-01-01',
    'codex://sessions?where=session~=auth',
    'codex://config?key=model',
    'json://rows.json?limit=1',  # a sibling noun's reading answer, unchanged
])
def test_codex_answers_where_its_query_controls_are_read(codex, uri):
    _assert_answers_quietly(uri)


def _assert_predicts(resource, query, expected):
    from reveal.adapters.factory import predicted_result_type
    from reveal.adapters.codex.params import PARAM_SPECS
    from reveal.utils.query_binding import bind_declared_params
    params = bind_declared_params(PARAM_SPECS, query, transport='uri')
    assert predicted_result_type(CodexAdapter, params, resource) == expected


@pytest.mark.parametrize('resource,query,expected', [
    ('.', '', 'codex_session_list'),
    (S, '', 'codex_session_overview'), (f'{S}/tools', '', 'codex_tools'), (f'{S}/exchanges', '', 'codex_exchanges'),
    (f'{S}/message/0', '', 'codex_message'), (S, 'view=last', 'codex_messages'), (S, 'view=tokens', 'codex_tokens'),
    (f'{S}/tools', 'view=tokens', 'codex_tools'),  # two selections: refused at construction, the path names the prediction
    (S, 'view=tools', 'codex_tools'), ('sessions', 'match=auth', 'codex_content_search'),
    (S, 'view=goal', 'codex_goal'), ('config', '', 'codex_config'), ('info', '', 'codex_info'),
    ('memories', '', 'codex_memories'), ('memories/pipeline', '', 'codex_memories_pipeline'),
    ('rules', '', 'codex_rules'), ('skills', '', 'codex_skills'), ('plugins', '', 'codex_plugins'),
    ('memories', 'view=last', 'codex_memories'),
])
def test_the_predictor_names_the_answer_the_path_selects(resource, query, expected):
    """The shared predictor (adapters/factory.predicted_result_type) asks Codex's own selection for each resource."""
    _assert_predicts(resource, query, expected)


@pytest.mark.until_cut
@pytest.mark.parametrize('resource,query,expected', [
    ('sessions', 'search=auth', 'codex_content_search'), (S, 'last', 'codex_messages'), (S, 'tokens', 'codex_tokens'),
    (f'{S}/tools', 'tokens', 'codex_tools'), (S, 'goal', 'codex_goal'), ('memories', 'last', 'codex_memories'),
])
def test_the_predictor_reads_the_legacy_selectors(resource, query, expected):
    _assert_predicts(resource, query, expected)
