"""Surface binds declared API controls before its zero-argument analysis call."""
import inspect
import json
from types import SimpleNamespace

import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.adapters.base import ResourceAdapter
from reveal.adapters.factory import _canonical_init
from reveal.adapters.surface import SurfaceAdapter
from reveal.utils.query_binding import bind_declared_params
from reveal.utils.query_parser import collect_query_keys


@pytest.fixture
def project(tmp_path):
    for name, key in [('src/deep/code.py', 'PRODUCTION'), ('tests/test_code.py', 'TESTING')]:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'import os\nVALUE = os.getenv("{key}")\n', encoding='utf-8')
    return tmp_path


def query(project, controls='type=env', **kwargs):
    return api.query(f'surface://{project}?{controls}', **kwargs)


def noun(project, **controls):
    return api.query('surface', str(project), **{'kind': 'env', **controls})


def directories(result):
    return {row['dir'] for row in result['by_dir']}


def test_actual_tests_exclude_keyword_applies(project):
    result = noun(project, tests='exclude')
    assert result['total'] == 1
    assert result['surfaces']['env'][0]['file'] == 'src/deep/code.py'


def test_omitted_and_none_keywords_take_the_default(project):
    assert noun(project)['total'] == noun(project, tests=None)['total'] == 2
    assert noun(project, tests='include')['total'] == 2
    assert directories(noun(project, view='dir', dir_depth=0)) == {'src/deep', 'tests'}
    assert directories(noun(project, view='dir', dir_depth=1)) == {'src', 'tests'}


@pytest.mark.until_cut
def test_false_zero_none_and_omission_preserve_precedence(project):
    assert query(project, 'type=env&source_only=true', source_only=False)['total'] == 2
    assert query(project, 'type=env&source_only=true')['total'] == 1
    assert query(project, 'type=env&source_only=true', source_only=None)['total'] == 2
    assert directories(query(project, 'type=env&by=dir&depth=1', depth=0)) == {'src/deep', 'tests'}
    assert directories(query(project, 'type=env&by=dir&depth=1')) == {'src', 'tests'}


def test_typed_grouping_depth_and_kind_change_real_records(project):
    result = noun(project, view='dir', dir_depth=1, tests='exclude')
    assert directories(result) == {'src'} and result['total'] == 1
    assert noun(project, kind='fs')['total'] == 0


@pytest.mark.parametrize('kwargs,named', [({'dir_depth': -1}, 'dir-depth'), ({'dir_depth': True}, 'dir-depth'),
                                          ({'limit': False}, 'limit'), ({'kind': 'unknown'}, 'kind')])
def test_noun_invalid_values_reject_before_scan(project, kwargs, named):
    with pytest.raises(ValueError, match=named):
        noun(project, **kwargs)


def test_unknown_noun_keywords_reject(project):
    with pytest.raises(TypeError, match='nonsense'):
        noun(project, nonsense=True)


@pytest.mark.until_cut
@pytest.mark.parametrize('kwargs', [{'depth': -1}, {'depth': True}, {'top': False}, {'type': 'unknown'}])
def test_typed_invalid_values_reject_before_scan(project, kwargs):
    with pytest.raises(ValueError):
        query(project, **kwargs)


@pytest.mark.until_cut
def test_unknown_api_keys_reject_and_invalid_uri_cannot_be_shadowed(project):
    with pytest.raises(TypeError, match='nonsense'):
        query(project, nonsense=True)
    with pytest.raises(ValueError, match='depth'):
        query(project, 'depth=-1', depth=0)


def test_direct_method_kwargs_reject_constructor_controls_work(project):
    adapter = SurfaceAdapter(str(project), params={'type': 'env', 'source_only': True})
    assert adapter.get_structure()['total'] == 1
    with pytest.raises(TypeError, match='source_only'):
        adapter.get_structure(source_only=False)
    assert adapter.get_structure()['total'] == 1


def test_limit_zero_remains_presentation_only(project):
    result = noun(project, limit=0)
    assert result['total'] == 2 and len(result['surfaces']['env']) == 2
    assert noun(project)['surfaces'] == result['surfaces']


@pytest.mark.until_cut
def test_top_zero_remains_presentation_only(project):
    result = query(project, top=0)
    assert result['total'] == 2 and len(result['surfaces']['env']) == 2
    assert query(project, 'type=env&top=0')['surfaces'] == result['surfaces']


def test_existing_uri_constructor_and_legacy_siblings(project, monkeypatch):
    native = SurfaceAdapter(str(project), 'type=env&source_only=true').get_structure()
    assert native['total'] == 1
    response = _run_reveal_direct('surface', str(project), '--kind', 'env', '--tests', 'exclude', '--format', 'json')
    assert response.returncode == 0 and json.loads(response.stdout)['surfaces'] == native['surfaces']
    class Plugin(ResourceAdapter):
        @classmethod
        def from_uri(cls, scheme, resource, element=None):
            return SimpleNamespace(get_structure=lambda **kwargs: {'legacy': kwargs},
                                   get_element=lambda name, **kwargs: {'element': name, 'legacy': kwargs})
        def get_structure(self, **kwargs):
            return kwargs
    monkeypatch.setattr('reveal.adapters.base.get_adapter_class', lambda scheme: Plugin)
    assert api.query('plugin://resource', custom=0) == {'legacy': {'custom': 0}}
    assert api.query('plugin://resource', 'item', custom=False) == {'element': 'item', 'legacy': {'custom': False}}


@pytest.mark.until_cut
def test_the_surface_uri_answers_as_the_constructor(project):
    native = SurfaceAdapter(str(project), 'type=env&source_only=true').get_structure()
    response = _run_reveal_direct(f'surface://{project}?type=env&source_only=true', '--format', 'json')
    assert response.returncode == 0 and json.loads(response.stdout)['surfaces'] == native['surfaces']


def test_surface_subclass_custom_from_uri_is_not_inherited_adoption(project, monkeypatch):
    class Plugin(SurfaceAdapter):
        @classmethod
        def from_uri(cls, scheme, resource, element=None):
            return SimpleNamespace(get_structure=lambda **kwargs: {'custom_factory': resource, 'kwargs': kwargs})
    monkeypatch.setattr('reveal.adapters.base.get_adapter_class', lambda scheme: Plugin)
    assert api.query('plugin://literal?path', custom=False) == {
        'custom_factory': 'literal?path', 'kwargs': {'custom': False}}


def test_factory_overlay_preserves_existing_resource_codec_and_single_construction(project):
    calls = []
    class Target(SurfaceAdapter):
        def __init__(self, resource, query=None, *, params=None):
            calls.append((resource, query, params))
            super().__init__(resource, query, params=params)
    adapter = _canonical_init(Target, f'{project}?type=env', overrides={'source_only': True})
    assert len(calls) == 1 and calls[0][0] == str(project) and calls[0][1] is None
    assert adapter.get_structure()['total'] == 1
    # bound by the declarations, so construction keeps it (a hand-built dict is bound like any mapping, BACK-2772)
    bound = bind_declared_params(SurfaceAdapter.PARAM_SPECS, {'type': 'env'}, transport='typed')
    literal = _canonical_init(Target, 'literal?name%26+path', params=bound)
    assert literal.path == 'literal?name%26+path' and literal.query_params is bound
    with pytest.raises(TypeError):
        _canonical_init(Target, str(project), params=bound, overrides={})


@pytest.mark.parametrize('spelling', ['plus+path', 'percent%26path'])
def test_api_keeps_literal_target_spelling(project, spelling):
    assert noun(_literal_dir(project, spelling), tests='exclude')['total'] == 1


@pytest.mark.until_cut
@pytest.mark.parametrize('spelling', ['plus+path', 'percent%26path'])
def test_api_keeps_literal_resource_spelling(project, spelling):
    assert query(_literal_dir(project, spelling), source_only=True)['total'] == 1


def _literal_dir(project, spelling):
    path = project / spelling
    path.mkdir()
    (path / 'code.py').write_text('import os\nVALUE = os.getenv("LITERAL")\n', encoding='utf-8')
    return path


def test_noun_calls_do_not_mutate_reused_adapter_or_consume_top(project):
    original = SurfaceAdapter(str(project), 'type=env&source_only=true')
    before = original.get_structure()
    assert noun(project, tests='include')['total'] == 2
    assert original.get_structure() == before
    with collect_query_keys() as keys:
        assert noun(project, tests='exclude', limit=0)['total'] == 1
        assert 'tests' in keys.used and 'top' not in keys.used


@pytest.mark.until_cut
def test_typed_calls_do_not_mutate_reused_adapter_or_consume_top(project):
    original = SurfaceAdapter(str(project), 'type=env&source_only=true')
    before = original.get_structure()
    assert query(project, source_only=False)['total'] == 2
    assert original.get_structure() == before
    with collect_query_keys() as keys:
        assert query(project, source_only=True, top=0)['total'] == 1
        assert 'source_only' in keys.used and 'top' not in keys.used


def test_adopter_callable_and_class_local_capability():
    from reveal.adapters.factory import uses_bound_query_call
    from reveal.adapters.registry import BUILTIN_SCHEMES
    from reveal.adapters.base import get_adapter_class
    adopted = {get_adapter_class(scheme) for scheme in BUILTIN_SCHEMES
               if uses_bound_query_call(get_adapter_class(scheme))}
    assert adopted == {SurfaceAdapter, get_adapter_class('contracts'), get_adapter_class('trace'),
                       get_adapter_class('overview'), get_adapter_class('architecture'), get_adapter_class('calls'),
                       *(get_adapter_class(s) for s in ('ast', 'markdown', 'json', 'git', 'claude', 'codex', 'imports',
                                                        'metrics', 'stats',
                                                        # their own PARAM_SPECS adopt it (BACK-2656)
                                                        'deps', 'pack', 'patches', 'testability',
                                                        'sqlite', 'xlsx', 'env',  # BACK-2626
                                                        'help', 'reveal',  # BACK-2767
                                                        'diff'))}  # BACK-2214
    assert list(inspect.signature(SurfaceAdapter.get_structure).parameters) == ['self']
    assert SurfaceAdapter.__dict__['BOUND_QUERY_CALL'] is True
    assert ResourceAdapter.BOUND_QUERY_CALL is False
    assert 'from_uri' not in SurfaceAdapter.__dict__
    assert {spec.name for spec in SurfaceAdapter.PARAM_SPECS} == {'kind', 'tests', 'view', 'dir-depth', 'limit', 'top',
                                                                  'exclude'}  # exclude: the shared walk control (BACK-2730)
    class Child(SurfaceAdapter):
        pass
    assert not uses_bound_query_call(Child)


def test_declared_calls_bypass_legacy_kwargs_builder(project, monkeypatch):
    _assert_bypasses_legacy_builder(monkeypatch, ('surface', str(project), '--kind', 'env', '--tests', 'exclude'))


@pytest.mark.until_cut
def test_bound_uri_and_declared_calls_bypass_legacy_kwargs_builder(project, monkeypatch):
    _assert_bypasses_legacy_builder(monkeypatch, (f'surface://{project}?type=env&source_only=true',),
                                    ('surface', str(project), '--type', 'env', '--source-only'))


def _assert_bypasses_legacy_builder(monkeypatch, *requests):
    def forbidden(*args, **kwargs):
        raise AssertionError('bound operation reached legacy keyword forwarding')
    monkeypatch.setattr('reveal.cli.routing.uri._build_adapter_kwargs', forbidden)
    for argv in requests:
        response = _run_reveal_direct(*argv, '--format', 'json')
        assert response.returncode == 0 and json.loads(response.stdout)['total'] == 1


@pytest.mark.until_cut
def test_uri_unknowns_remain_disclosed(project, capsys):
    # BACK-2654 rule 3: an unknown key exits 2 naming the supported controls (it was disclosed and ignored).
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError, match="unsupported control 'unrecognized'; supported controls: "):
        query(project, 'type=env&unrecognized=example', source_only=True)
    assert query(project, 'type=env', source_only=True)['total'] == 1


def test_the_api_question_split_stays_legacy():
    from reveal.errors import RequestValidationError
    calls = []
    class Target:
        CANONICAL_EMPTY_RESOURCE = '.'
        PARAM_SPECS = SurfaceAdapter.PARAM_SPECS
        def __init__(self, resource, query=None, *, params=None):
            calls.append((resource, query, params))
    # The split stays legacy (path 'literal', key 'name?type'); that key is unknown, so it exits 2 (rule 3).
    with pytest.raises(RequestValidationError, match=r"unsupported control 'name\?type'"):
        _canonical_init(Target, 'literal?name?type=env', overrides={})
    assert calls == []


def test_bare_kwargs_inventory_ratchet_and_surface_mutation():
    import ast
    from scripts.check_boundaries import ROOT, compare, find_sites
    baseline = json.loads((ROOT / 'scripts/boundary_baseline.json').read_text(encoding='utf-8'))
    rule = 'bare-get-structure-kwargs'
    identities = []
    for path in sorted((ROOT / 'reveal/adapters').rglob('*.py')):
        source = path.read_text(encoding='utf-8')
        sites = find_sites(source, path.relative_to(ROOT).as_posix())[rule]
        for cls in ast.walk(ast.parse(source)):
            if isinstance(cls, ast.ClassDef):
                for method in cls.body:
                    if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)) and method.name == 'get_structure':
                        if method.lineno in sites:
                            identities.append((path.relative_to(ROOT).as_posix(), cls.name))
    assert len(identities) == sum(baseline[rule].values())
    assert ('reveal/adapters/base.py', 'ResourceAdapter') not in identities
    assert ('reveal/adapters/demo.py', 'DemoAdapter') in identities
    assert ('reveal/adapters/surface.py', 'SurfaceAdapter') not in identities
    surface_path = ROOT / 'reveal/adapters/surface.py'
    restored_sink = surface_path.read_text(encoding='utf-8').replace(
        'def get_structure(self)', 'def get_structure(self, **kwargs)')
    assert len(find_sites(restored_sink, 'reveal/adapters/surface.py')[rule]) == 1
    changed = dict(baseline)
    changed[rule] = {**baseline[rule], 'reveal/adapters/surface.py': 1}
    regressions, _ = compare(baseline, changed)
    assert (rule, 'reveal/adapters/surface.py', 0, 1) in regressions
    renamed = 'class Renamed:\n    def get_structure(receiver, **kwargs):\n        pass\n'
    assert len(find_sites(renamed, 'reveal/adapters/example.py')[rule]) == 1
    standalone = 'def get_structure(self, **kwargs):\n    pass\n'
    explicit = 'class Named:\n    def get_structure(self, depth=None):\n        pass\n'
    assert not find_sites(standalone + explicit, 'reveal/adapters/example.py')[rule]
