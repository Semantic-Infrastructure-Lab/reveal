"""Real Surface answers establish typed API overlay admission and precedence.

A surface:// request is refused (request:surface), and with it the overlay of a keyword on a URI query. The noun form
answers keyword validation, caps, None as the default and the request scope, with the D20 words (kind, tests, view,
dir_depth, limit).
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct, _assert_same_answer_source_spelling
from reveal import api
from reveal.adapters.surface import SurfaceAdapter


@pytest.fixture
def project(tmp_path):
    source = tmp_path / 'pkg' / 'nested' / 'app.py'
    source.parent.mkdir(parents=True)
    source.write_text('import os\nvalue = os.getenv("PRODUCTION_VAR")\n', encoding='utf-8')
    tests = tmp_path / 'tests'
    tests.mkdir()
    (tests / 'test_app.py').write_text('import os\nvalue = os.getenv("TEST_VAR")\n', encoding='utf-8')
    return tmp_path


def uri(root, query='type=env'):
    return f'surface://{root.as_posix()}?{query}'


def names(answer):
    return {entry['name'] for entry in answer['surfaces'].get('env', [])}


def noun(root, **controls):
    return api.query('surface', root.as_posix(), **controls)


# The noun form.
EXCLUDING_TESTS = [
    pytest.param(lambda root: noun(root, kind='env', tests='exclude'), id='noun'),
]


def test_api_tests_exclude_matches_constructor_and_command(project):
    expected = noun(project, kind='env', tests='exclude')
    constructor = SurfaceAdapter(str(project), params={'kind': 'env', 'tests': 'exclude'}).get_structure()
    command = _run_reveal_direct('surface', str(project), '--kind', 'env', '--tests', 'exclude', '--format', 'json')
    assert command.returncode == 0
    _assert_same_answer_source_spelling(expected, constructor, json.loads(command.stdout))
    assert names(expected) == {'PRODUCTION_VAR'}
    assert expected['scope']['total_code_files'] == 2


@pytest.mark.parametrize('tests,expected', [
    ('include', {'PRODUCTION_VAR', 'TEST_VAR'}),
    ('exclude', {'PRODUCTION_VAR'}),
    (None, {'PRODUCTION_VAR', 'TEST_VAR'}),
])
def test_explicit_tests_and_none_on_the_noun(project, tests, expected):
    assert names(noun(project, kind='env', tests=tests)) == expected


def test_dir_depth_zero_and_none_change_the_actual_group(project):
    grouped = {'kind': 'env', 'tests': 'exclude', 'view': 'dir'}
    assert [row['dir'] for row in noun(project, **grouped, dir_depth=1)['by_dir']] == ['pkg']
    for value in (0, None):
        assert [row['dir'] for row in noun(project, **grouped, dir_depth=value)['by_dir']] == ['pkg/nested']


@pytest.mark.parametrize('call', [
    pytest.param(lambda root: noun(root, kind='env', dir_depth=-1), id='noun-typed'),
])
def test_invalid_typed_or_shadowed_uri_depth_rejects_before_scan(project, monkeypatch, call):
    from reveal.adapters import surface
    original = surface._scan_surface
    calls = []
    def scan(*args, **kwargs):
        calls.append(True)
        return original(*args, **kwargs)
    monkeypatch.setattr(surface, '_scan_surface', scan)
    with pytest.raises(ValueError, match='depth'):
        call(project)
    assert calls == []


@pytest.mark.parametrize('call', [
    pytest.param(lambda root: noun(root, nonsense=True), id='noun'),
])
def test_unknown_api_keyword_rejects(project, call):
    with pytest.raises(TypeError, match='nonsense'):
        call(project)


def test_direct_method_keyword_rejects_without_mutating_adapter(project):
    adapter = SurfaceAdapter(str(project), 'kind=env')
    with pytest.raises(TypeError, match='source_only'):
        adapter.get_structure(source_only=True)
    assert names(adapter.get_structure()) == {'PRODUCTION_VAR', 'TEST_VAR'}


def test_limit_zero_and_none_do_not_cut_the_noun_answer(project):
    complete = noun(project, kind='env')
    assert noun(project, kind='env', limit=0) == complete  # 0 is uncapped (BACK-2654 Caps row)
    assert noun(project, kind='env', limit=None) == complete
    assert complete['total'] == 2


@pytest.mark.parametrize('call', EXCLUDING_TESTS)
def test_api_overlay_analysis_stays_inside_host_request(project, monkeypatch, call):
    from reveal.adapters import surface
    from reveal.utils.request_cache import in_host_request
    original = surface._scan_surface
    observed = []
    def scan(*args, **kwargs):
        observed.append(in_host_request())
        return original(*args, **kwargs)
    monkeypatch.setattr(surface, '_scan_surface', scan)
    assert names(call(project)) == {'PRODUCTION_VAR'}
    assert observed == [True]


def test_legacy_structure_element_and_check_forwarding_are_unchanged(monkeypatch):
    from reveal.adapters import base
    from reveal.cli.defaults import _default_args
    from reveal.cli.routing.uri import _build_check_kwargs
    class Legacy:
        LEGACY_INIT = False
        def __init__(self, resource, query=None):
            self.resource = resource
        def get_structure(self, **kwargs):
            return {'received': kwargs}
        def get_element(self, name, **kwargs):
            return {'name': name, 'received': kwargs}
        def check(self, **kwargs):
            return kwargs
    original = base.get_adapter_class
    monkeypatch.setattr(base, 'get_adapter_class', lambda scheme: Legacy if scheme == 'overlay-legacy' else original(scheme))
    assert api.query('overlay-legacy://resource', nonsense=False) == {'received': {'nonsense': False}}
    assert api.query('overlay-legacy://resource', element_name='entry', depth=0) == {
        'name': 'entry', 'received': {'depth': 0}}
    kwargs = _build_check_kwargs(Legacy('resource'), _default_args(select='A,B', advanced=False))
    assert kwargs['select'] == ['A', 'B'] and kwargs['advanced'] is False


def test_noun_literal_path_and_literal_constructor_path_remain(project):
    literal = project / 'literal%26+value'
    literal.mkdir()
    (literal / 'app.py').write_text('import os\nx=os.getenv("LITERAL_VAR")\n', encoding='utf-8')
    answer = noun(literal, kind='env', tests='exclude')
    assert names(answer) == {'LITERAL_VAR'}
    assert Path(answer['source']) == literal
    # Typed construction never serializes a literal question mark into a query.
    adapter = SurfaceAdapter(str(project) + '?literal%26+', params={'kind': 'env'})
    assert adapter.path == str(project) + '?literal%26+'


@pytest.mark.parametrize('call', EXCLUDING_TESTS)
def test_overlay_constructs_once(project, monkeypatch, call):
    original = SurfaceAdapter.__init__
    constructed = []
    def initialize(self, *args, **kwargs):
        constructed.append(True)
        original(self, *args, **kwargs)
    monkeypatch.setattr(SurfaceAdapter, '__init__', initialize)
    answer = call(project)
    assert constructed == [True]
    assert names(answer) == {'PRODUCTION_VAR'}


def test_explicit_none_kind_is_the_declared_default(project):
    expected = noun(project)
    assert names(expected) == {'PRODUCTION_VAR', 'TEST_VAR'}
    assert noun(project, kind=None) == expected
