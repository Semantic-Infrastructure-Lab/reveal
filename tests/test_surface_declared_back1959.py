"""Surface opts into the declared binder, preserving legacy constructor dispatch."""
import pytest

from reveal.adapters.factory import _canonical_init
from reveal.adapters.surface import SurfaceAdapter
from reveal.utils.query_parser import QueryParams, collect_query_keys


def test_factory_typed_resource_does_not_split_question_mark():
    class Target:
        def __init__(self, resource, query=None, *, params=None):
            self.resource, self.query, self.params = resource, query, params

    params = QueryParams({'depth': 0})
    bound = _canonical_init(Target, 'literal?name%26,a', params=params)
    assert bound.resource == 'literal?name%26,a' and bound.query is None
    assert bound.params is params
    legacy = _canonical_init(Target, 'old-path?depth=2')
    assert legacy.resource == 'old-path' and legacy.query == 'depth=2'


def test_surface_declaration_exports_complete_binding_schema():
    assert SurfaceAdapter.RESULT_TYPE == 'surface_scan'
    assert SurfaceAdapter.RESOURCE_SPEC.uri_codec == 'existing-path-first'
    specs = {spec.name: spec for spec in SurfaceAdapter.PARAM_SPECS}
    assert specs['top'].role == 'presentation' and specs['top'].default is None
    schema = SurfaceAdapter.get_schema()
    assert schema['resource'] == SurfaceAdapter.RESOURCE_SPEC.schema()
    from reveal.cli.invocation import retired_control_rows
    retired = retired_control_rows(tuple(SurfaceAdapter.PARAM_SPECS))
    assert set(retired) == {'top'}  # --top was removed: its entry says so and teaches no example (BACK-3018)
    for name, declaration in specs.items():
        if name in retired:
            assert schema['query_params'][name]['description'] == f'Removed: use {retired[name].replacement}'
            assert 'examples' not in schema['query_params'][name]
        else:
            assert schema['query_params'][name] == declaration.schema()
    assert specs['dir-depth'].minimum == 0 and 'env' in specs['kind'].choices
    assert {name: schema['query_params'][name]['examples'] for name in specs if name not in retired} == {
        'kind': ['--kind env'], 'tests': ['--tests exclude'], 'view': ['--view dir'], 'dir-depth': ['--view dir --dir-depth 2'],
        'limit': ['--limit 20'], 'exclude': [],
    }  # D20 words, as flags (BACK-2713); type, source_only, by and depth are their legacy words (BACK-2623); exclude: the shared walk control


def test_surface_typed_and_uri_inputs_share_scanner_result(tmp_path):
    source = tmp_path / 'code,a%26.py'
    source.write_text('import os\nVALUE = os.getenv("BINDING_TEST")\n', encoding='utf-8')
    typed = SurfaceAdapter(str(source), params={'type': 'env', 'source_only': False, 'depth': 0})
    uri = SurfaceAdapter(str(source), 'type=env&source_only=false&depth=0')
    assert typed.get_structure() == uri.get_structure()
    assert typed.get_structure()['total'] == 1


@pytest.mark.parametrize('query', ['type=0', 'type=typo', 'depth=1.5', 'depth=-1', 'source_only=garbage'])
def test_surface_rejects_malformed_values_at_declared_boundary(tmp_path, query):
    with pytest.raises(ValueError):
        SurfaceAdapter(str(tmp_path), query)


@pytest.mark.parametrize('value,expected', [('yes', True), ('1', True), ('no', False), ('0', False),
                                          ('true', True), ('false', False)])
def test_surface_boolean_spellings_are_shared(tmp_path, value, expected):
    adapter = SurfaceAdapter(str(tmp_path), 'source_only='+value)  # tests' legacy word (BACK-2623)
    declaration = next(spec for spec in SurfaceAdapter.PARAM_SPECS if spec.name == 'tests')
    assert declaration.read(adapter.query_params) == ('exclude' if expected else 'include')


def test_surface_presentation_top_is_not_consumed_by_analysis(tmp_path):
    with collect_query_keys() as log:
        adapter = SurfaceAdapter(str(tmp_path), 'type=env&top=0')
        assert not log.used
        result = adapter.get_structure()
        assert result['type'] == 'surface_scan'
        assert 'type' in log.used and 'top' not in log.used
        top = next(spec for spec in SurfaceAdapter.PARAM_SPECS if spec.name == 'top')
        assert top.read(adapter.query_params) == 0 and 'top' in log.used


@pytest.mark.parametrize('name', ['depth', 'top'])
@pytest.mark.parametrize('value', [True, False])
def test_surface_numeric_controls_reject_boolean_values(tmp_path, name, value):
    with pytest.raises(ValueError):
        SurfaceAdapter(str(tmp_path), params={name: value})


@pytest.mark.parametrize('name', ['depth', 'top'])
def test_surface_numeric_controls_reject_bare_presence(tmp_path, name):
    with pytest.raises(ValueError):
        SurfaceAdapter(str(tmp_path), name)


@pytest.mark.parametrize('value', [True, False])
def test_shared_numeric_helper_rejects_booleans(value):
    """BACK-1959 kept the shared helper's bool policy (True was 1); BACK-2727 made whole_number, which it reads,
    refuse a bool for every integer control, so the helper now refuses one as surface always did."""
    from reveal.utils.query_parser import nonnegative_display_limit

    with pytest.raises(ValueError, match='must be a non-negative integer'):
        nonnegative_display_limit(value)
