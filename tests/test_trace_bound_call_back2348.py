"""Retired Trace binds API controls without changing its evidence or lifetime.

trace:// is refused (``reveal calls PATH --callees FUNC --depth N --detail full``); the adapter's own binding (direct
constructors and methods) is checked here.
"""
import inspect
from types import SimpleNamespace

import pytest

from reveal import api
from reveal.adapters.trace import TraceAdapter
from reveal.adapters.factory import uses_bound_query_call
from reveal.utils.results import AnalysisCompleteness, FailureCause

SOURCE = ('def main():\n    first()\n'
          'def first():\n    second()\n'
          'def second():\n    third()\n'
          'def third():\n    return 1\n'
          'def other():\n    finish()\n'
          'def finish():\n    return 2\n')


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'chain.py').write_text(SOURCE, encoding='utf-8')
    return tmp_path


def query(project, controls='from=main&depth=1', **kwargs):
    return api.query(f'trace://{project}?{controls}', **kwargs)


def names(result):
    return [frame['name'] for frame in result['frames']]


@pytest.mark.parametrize('method', ['get_structure', '_get_structure'])
def test_direct_public_and_private_method_kwargs_reject(project, method):
    adapter = TraceAdapter(str(project), 'from=main')
    with pytest.raises(TypeError, match='depth'):
        getattr(adapter, method)(depth=3)


def test_working_constructor_keeps_frames(project):
    native = TraceAdapter(str(project), params={'root': 'main', 'depth': 3}).get_structure()
    assert native['depth'] == 3 and 'third' in names(native)
    assert names(native) == ['main', 'first', 'second', 'third']


def test_absent_root_and_lost_source_recover_on_reused_adapter(project, monkeypatch):
    from reveal.adapters.ast import analysis
    # The answer's own facts say why an absent root is an invalid request.
    absent = TraceAdapter(str(project), 'from=absent').get_structure()
    assert not absent['frames'][0]['resolved']
    assert TraceAdapter.execution_facts(absent).failures == frozenset({FailureCause.INVALID_REQUEST})
    adapter = TraceAdapter(str(project), 'from=main&depth=3')
    clean = adapter.get_structure()
    original = analysis.create_element_dict
    def fail(*args, **kwargs):
        raise OSError('TRACE_REQUIRED_SOURCE_UNAVAILABLE')
    with monkeypatch.context() as fault:
        fault.setattr(analysis, 'create_element_dict', fail)
        result = adapter.get_structure()
        assert TraceAdapter.execution_facts(result).completeness is AnalysisCompleteness.FAILED
        warning, = [w for w in result['meta']['warnings'] if w.get('type') == 'analysis_failed']
        assert warning['count'] == 1 and warning['files'] == [(project / 'chain.py').as_posix()]
    assert analysis.create_element_dict is original
    assert adapter.get_structure() == clean
    assert adapter.composed_meta() is None


def test_custom_subclass_factory_is_not_inherited_adoption(project, monkeypatch):
    class Plugin(TraceAdapter):
        @classmethod
        def from_uri(cls, scheme, resource, element=None):
            return SimpleNamespace(get_structure=lambda **kwargs: {'resource': resource, 'kwargs': kwargs})
    monkeypatch.setattr('reveal.adapters.base.get_adapter_class', lambda scheme: Plugin)
    assert api.query('plugin://literal?path', root='custom') == {
        'resource': 'literal?path', 'kwargs': {'root': 'custom'}}
    assert not uses_bound_query_call(Plugin)


def test_actual_callables_and_siblings(project):
    assert uses_bound_query_call(TraceAdapter)
    assert list(inspect.signature(TraceAdapter.get_structure).parameters) == ['self']
    assert list(inspect.signature(TraceAdapter._get_structure).parameters) == ['self']
    assert {spec.name for spec in TraceAdapter.PARAM_SPECS} == {'from', 'depth'}
    assert api.query('surface', str(project), kind='env')['total'] == 0
    assert api.query('contracts', str(project), abstract_only=True)['total_contracts'] == 0
    assert [row['name'] for row in api.query('ast', str(project), kind='function')['results']] == [
        'main', 'first', 'second', 'third', 'other', 'finish']
