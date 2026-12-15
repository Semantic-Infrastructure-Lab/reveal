"""Built-in session adapters construct once through the canonical factory."""

import warnings

import pytest

from claude_session_fixture import build_claude_home
from codex_session_fixture import SESSION_UUID, make_sqlite_db, write_fixture_jsonl
from reveal.adapters import factory
from reveal.adapters.base import ResourceAdapter
from reveal.adapters.claude.adapter import ClaudeAdapter
from reveal.adapters.codex.adapter import CodexAdapter
from reveal.adapters.registry import BUILTIN_SCHEMES, get_adapter_class


pytestmark = pytest.mark.component


@pytest.fixture(params=[('claude', ClaudeAdapter), ('codex', CodexAdapter)], ids=['claude', 'codex'])
def session_adapter(request, tmp_path, monkeypatch):
    scheme, adapter = request.param
    monkeypatch.setattr(factory, '_legacy_init_warned', set())
    if scheme == 'claude':
        home = build_claude_home(tmp_path)
        for name, path in {
            'CLAUDE_HOME': home, 'CLAUDE_JSON': tmp_path / '.claude.json',
            'CONVERSATION_BASE': home / 'projects', 'PLANS_DIR': home / 'plans',
            'AGENTS_DIR': home / 'agents', 'HOOKS_DIR': home / 'hooks',
            'SESSIONS_DIR': None,
        }.items():
            monkeypatch.setattr(adapter, name, path)
        resource = 'session/infernal-earth-0118/messages'
    else:
        rollout = write_fixture_jsonl(tmp_path)
        monkeypatch.setattr(adapter, 'CODEX_HOME', tmp_path)
        monkeypatch.setattr(adapter, 'CODEX_DB', make_sqlite_db(tmp_path, rollout))
        resource = f'{SESSION_UUID}/messages'
    return scheme, adapter, resource


def test_every_builtin_uses_canonical_initialization():
    legacy = [scheme for scheme in BUILTIN_SCHEMES
              if getattr(get_adapter_class(scheme), 'LEGACY_INIT', True)]
    assert legacy == []


# A query on the session resource (codex://UUID/messages): Claude's last=2 is its tail; Codex's ?last selects another
# view than the path's, two answers since BACK-2618 (ruling Q3), and ?last=2 is a malformed presence, so Codex names the
# path's view again (one selection).
_SESSION_QUERY = {'claude': 'last=2', 'codex': 'view=messages'}


@pytest.mark.parametrize('kind', ['bare', 'query-only', 'session', 'session-query'])
def test_real_session_resources_construct_once_without_legacy_warning(session_adapter, monkeypatch, kind):
    scheme, adapter, session = session_adapter
    expected_resource = '.' if kind in ('bare', 'query-only') else session
    query = 'search=auth' if kind == 'query-only' else _SESSION_QUERY[scheme] if kind == 'session-query' else None
    resource = '' if kind in ('bare', 'query-only') else session
    if query is not None:
        resource += '?' + query
    original = adapter.__init__
    calls = []

    def counted(self, *args, **kwargs):
        calls.append((args, kwargs))
        original(self, *args, **kwargs)

    monkeypatch.setattr(adapter, '__init__', counted)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        result = adapter.from_uri(scheme, resource, 'messages')

    assert calls == [((expected_resource, query), {})]
    assert result.resource == expected_resource and result.query == query
    assert result.query_params == ({'search': 'auth'} if kind == 'query-only'
                                   # claude's last binds as tail, its other spelling (BACK-2654 note #9)
                                   else ({'tail': 2} if scheme == 'claude' else {'view': 'messages'})
                                   if kind == 'session-query'
                                   else {})
    assert not [notice for notice in caught if issubclass(notice.category, DeprecationWarning)]
    if scheme == 'claude':
        assert result.CONVERSATION_BASE.is_dir()
        if kind.startswith('session'):
            assert result.session_name == 'infernal-earth-0118'
            assert result.conversation_path.is_file()
    else:
        assert result.CODEX_DB.is_file()
        if kind.startswith('session'):
            assert result._session_id_from_resource() == SESSION_UUID
            assert result._session_view() == 'messages'


@pytest.mark.parametrize('kind', ['bare', pytest.param('query-only', marks=pytest.mark.until_cut), 'session',
                                  pytest.param('session-query', marks=pytest.mark.until_cut)])
def test_real_factory_answers_match_direct_construction(session_adapter, kind):
    from reveal.api import query

    scheme, adapter, session = session_adapter
    path = '.' if kind in ('bare', 'query-only') else session
    params = 'search=auth' if kind == 'query-only' else _SESSION_QUERY[scheme] if kind == 'session-query' else None
    resource = '' if kind in ('bare', 'query-only') else session
    uri = f'{scheme}://{resource}' + (f'?{params}' if params else '')
    expected = adapter(path, params).get_structure()
    from conftest import without_retirement_notes
    actual = without_retirement_notes(query(uri))  # ?search=/?last are noted on api.query too (BACK-2654)
    assert not actual.get('error')
    if scheme == 'claude':
        # BACK-2921: api.query(URI) runs through the CLI declared route (including ClaudeAdapter.post_process).
        actual.pop('_display', None)
        actual.pop('displayed_count', None)
        if 'recent_sessions' in actual and 'recent_sessions' in expected:
            assert {s['session'] for s in actual['recent_sessions']} == {s['session'] for s in expected['recent_sessions']}
            return
    assert actual == expected


# The requests as flags (D20): ?search is --match on the catalog; Claude's last=2 (a chronological tail, retiring) is
# --sort=-message_index --limit 2 on the session's messages (latest first); Codex's view=messages is --view messages.
_FLAG_CONTROLS = {'claude': {'catalog': {'match': 'auth'}, 'session': {'sort': '-message_index', 'limit': 2}},
                  'codex': {'catalog': {'match': 'auth'}, 'session': {'view': 'messages'}}}


@pytest.mark.parametrize('kind', ['catalog', 'session'])
def test_real_factory_flag_answers_match_direct_construction(session_adapter, kind):
    from reveal.api import query

    scheme, adapter, session = session_adapter
    controls = _FLAG_CONTROLS[scheme][kind]
    resource = '' if kind == 'catalog' else session
    expected = adapter(resource or '.', None, params=controls).get_structure()
    assert expected['type'] == {('claude', 'catalog'): 'claude_cross_session_search', ('claude', 'session'): 'claude_messages',
                                ('codex', 'catalog'): 'codex_content_search', ('codex', 'session'): 'codex_messages'}[
        (scheme, kind)]
    actual = query(f'{scheme}://{resource}', **controls)
    assert not actual.get('error')
    if scheme == 'claude':
        # BACK-2921: api.query(URI) runs through the CLI declared route (including ClaudeAdapter.post_process), which
        # consumes the display counters and notes the --limit cut a second time with the same cause: the merged
        # entry gains causes == [cause], which says nothing new.
        for answer in (actual, expected):
            answer.pop('_display', None)
            answer.pop('displayed_count', None)
        for warning in actual['meta']['warnings']:
            if warning.get('causes') == [warning.get('cause')]:
                del warning['causes']
    assert actual == expected
    if kind == 'session' and scheme == 'claude':
        assert [row['message_index'] for row in actual['messages']] == [7, 5]  # latest first, two of four
        assert actual['meta']['pagination']['total'] == 4


def test_from_uri_preserves_claude_base_path_override(tmp_path, monkeypatch):
    initial = tmp_path / 'initial-projects'
    initial.mkdir()
    monkeypatch.setattr(ClaudeAdapter, 'CONVERSATION_BASE', initial)
    home = build_claude_home(tmp_path / 'override-home')
    resource = 'session/infernal-earth-0118/messages'
    adapter = ClaudeAdapter.from_uri('claude', resource + '?last=2', None)
    assert adapter.conversation_path is None

    adapter.reconfigure_base_path(home / 'projects')
    expected = ClaudeAdapter(resource, 'last=2')
    expected.reconfigure_base_path(home / 'projects')
    assert adapter.conversation_path.resolve().is_relative_to((home / 'projects').resolve())
    assert adapter.get_structure() == expected.get_structure()
    assert ClaudeAdapter.CONVERSATION_BASE == initial


@pytest.mark.parametrize('resource', ['', '?search=auth', 'sessions'])
@pytest.mark.parametrize('error_type', [TypeError, ValueError])
def test_real_constructor_failure_propagates_once(session_adapter, monkeypatch, resource, error_type):
    scheme, adapter, _ = session_adapter
    error = error_type('session initialization failed')
    calls = []

    def failed(query, *args, **kwargs):
        calls.append(query)
        raise error

    # Inject at the current binding seam, before source acquisition. Both
    # canonical constructors must propagate this exact exception without retry.
    binding = 'bind_request' if scheme == 'claude' else 'bind_query'
    monkeypatch.setattr(f'{adapter.__module__}.{binding}', failed)
    with pytest.raises(error_type) as caught:
        adapter.from_uri(scheme, resource, None)
    assert caught.value is error
    assert calls == ['search=auth' if '?' in resource else None]


def test_legacy_keyword_plugin_retains_compatibility_and_one_warning(monkeypatch):
    monkeypatch.setattr(factory, '_legacy_init_warned', set())

    class LegacyPlugin(ResourceAdapter):
        def __init__(self, *, base_path, query=None):
            self.resource, self.query = base_path, query

        def get_structure(self, **kwargs):
            return {'resource': self.resource, 'query': self.query}

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        first = LegacyPlugin.from_uri('legacy', 'custom/?search=auth', None)
        second = LegacyPlugin.from_uri('legacy', 'custom/?search=auth', None)
    assert first.get_structure() == second.get_structure() == {'resource': 'custom', 'query': 'search=auth'}
    deprecations = [notice for notice in caught if issubclass(notice.category, DeprecationWarning)]
    assert len(deprecations) == 1 and 'LegacyPlugin' in str(deprecations[0].message)
