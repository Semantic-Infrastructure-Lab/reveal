"""Real Trace call chains prove canonical API overlay admission.

trace (trace://, the TraceAdapter) retires at the cut for ``calls PATH --callees FUNC --depth N --detail full``; its tests
run under ``until_cut`` until then. The admission rules they prove are checked on that replacement below: typed controls
reach the walk, depth is 1..5 and refused before analysis, a non-canonical keyword is refused, a selector is literal.
"""
import copy
import json

import pytest

from conftest import _run_reveal_direct, without_retirement_notes
from reveal import api
from reveal.adapters.trace import TraceAdapter
from reveal.utils.query_parser import collect_query_keys, peek_query_items

SOURCE = ('def main():\n    first()\n\ndef first():\n    second()\n\ndef second():\n'
          '    third()\n\ndef third():\n    fourth()\n\ndef fourth():\n    return 1\n'
          '\ndef alternate():\n    return 2\n')


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'app.py').write_text(SOURCE, encoding='utf-8')
    return tmp_path


UNTIL_CUT = pytest.mark.until_cut  # trace:// and the TraceAdapter retire (scheme:trace)


def callees(root, **controls):
    controls.setdefault('callees', 'main')
    return api.query('calls', str(root), detail='full', **controls)


def test_calls_api_depth_matches_the_command(project):
    shallow = callees(project, depth=1)
    expected = callees(project, depth=3)
    command = _run_reveal_direct('calls', str(project), '--callees', 'main', '--depth', '3', '--detail', 'full',
                                 '--format', 'json')
    assert command.returncode == 0, command.stderr
    assert json.loads(command.stdout) == expected
    assert expected['type'] == 'calls_callees' and expected['depth'] == 3
    assert len(expected['levels']) == 3 > len(shallow['levels']) == 1
    assert [edge['callee'] for level in expected['levels'] for edge in level['callees']] == ['first', 'second', 'third']


def test_calls_callees_keyword_changes_the_actual_root(project):
    answer = callees(project, callees='alternate')
    assert answer['target'] == 'alternate' and answer['levels'] == []
    assert [match['function'] for match in answer['matches']] == ['alternate']


@pytest.mark.parametrize('value,expected', [(None, 1), (1, 1), (5, 5)])
def test_calls_depth_none_and_in_range(project, value, expected):
    answer = callees(project, depth=value)
    assert answer['depth'] == expected
    assert answer == callees(project, **({} if value is None else {'depth': expected}))


@pytest.mark.parametrize('value', [0, -2, 8])
def test_calls_depth_outside_one_to_five_is_refused(project, value):
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError, match=f'depth must be 1\\.\\.5, got {value}'):
        callees(project, depth=value)


@pytest.mark.parametrize('value', [False, True, '1.5', '1e2'])
def test_calls_invalid_depth_rejects_before_analysis(project, monkeypatch, value):
    from reveal.adapters.calls import adapter as calls_adapter
    walked = []
    for name in ('walk_callees', 'callee_levels'):
        original = getattr(calls_adapter, name)
        monkeypatch.setattr(calls_adapter, name, lambda *a, _original=original, **k: walked.append(True) or _original(*a, **k))
    with pytest.raises(ValueError, match='depth must be a whole number'):
        callees(project, depth=value)
    assert walked == []
    callees(project, depth=2)
    assert walked  # positive control: the hooks see a walk


@pytest.mark.parametrize('key', ['from', 'from_', 'nonsense'])
def test_calls_api_rejects_noncanonical_keywords(project, key):
    with pytest.raises(TypeError, match=f"unsupported control '{key}'"):
        callees(project, **{key: 'alternate'})


def test_calls_typed_percent_selector_is_literal(project):
    path = project / 'literal%20+name.py'
    path.write_text('def literal_entry():\n    return 1\n', encoding='utf-8')
    entry = path.name + ':literal_entry'
    answer = callees(project, callees=entry)
    assert answer['target'] == entry
    assert [(m['function'], m['file'].replace('\\', '/').rpartition('/')[2]) for m in answer['matches']] == [
        ('literal_entry', path.name)]


def uri(root, query='from=main'):
    return f'trace://{root.as_posix()}' + ('?' + query if query else '')


def without_retirement(answer):
    answer = copy.deepcopy(answer)
    answer['meta']['warnings'] = [entry for entry in answer['meta'].get('warnings', [])
                                  if entry.get('code') != 'retired_spelling']
    if answer['meta'] == {'warnings': []}:
        answer.pop('meta')
    return answer


@UNTIL_CUT
def test_api_depth_matches_working_uri_constructor_command_actual_frames(project):
    shallow = api.query(uri(project, 'from=main&depth=1'))
    expected = without_retirement_notes(api.query(uri(project, 'from=main&depth=3')))  # the trace:// note (BACK-2654)
    constructor = TraceAdapter(str(project), params={'root': 'main', 'depth': 3}).get_structure()
    command = _run_reveal_direct('trace', str(project), '--from', 'main', '--depth', '3', '--format', 'json')
    assert command.returncode == 0
    assert expected == constructor == without_retirement(json.loads(command.stdout))
    assert len(expected['frames']) > len(shallow['frames'])
    assert without_retirement_notes(api.query(uri(project, 'from=main&depth=1'), depth=3)) == expected


@UNTIL_CUT
def test_canonical_from_overlay_changes_actual_root(project):
    answer = api.query(uri(project), **{'from': 'alternate'})
    assert answer['root'] == 'alternate'
    assert answer['frames'][0]['name'] == 'alternate' and answer['frames'][0]['resolved']
    assert len(answer['frames']) == 1


@UNTIL_CUT
@pytest.mark.parametrize('value,expected', [(None, 2), (1, 1), (5, 5)])
def test_depth_none_and_in_range_overrides(project, value, expected):
    query = uri(project, 'from=main&depth=3')
    assert api.query(query)['depth'] == 3
    answer = api.query(query, depth=value)
    assert answer == api.query(uri(project, f'from=main&depth={expected}'))


@UNTIL_CUT
@pytest.mark.parametrize('value', [0, -2, 8])
def test_depth_outside_one_to_five_is_refused(project, value):
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError, match=f'depth must be 1\\.\\.5, got {value}'):  # was clamped (BACK-2793)
        api.query(uri(project, 'from=main&depth=3'), depth=value)


@UNTIL_CUT
@pytest.mark.parametrize('value', [False, True, '1.5', '1e2'])
def test_invalid_depth_rejects_before_analysis(project, monkeypatch, value):
    from reveal.adapters import trace
    original = trace._build_trace
    calls = []
    def build(*args, **kwargs):
        calls.append(True)
        return original(*args, **kwargs)
    monkeypatch.setattr(trace, '_build_trace', build)
    with pytest.raises(ValueError, match='depth'):
        api.query(uri(project), depth=value)
    assert calls == []


@UNTIL_CUT
@pytest.mark.parametrize('key', ['root', 'from_', 'nonsense'])
def test_api_rejects_noncanonical_aliases_and_unknowns(project, key):
    with pytest.raises(TypeError, match=key):
        api.query(uri(project), **{key: 'alternate'})


@UNTIL_CUT
def test_original_uri_validates_before_override_and_selector_stays_required(project):
    with pytest.raises(ValueError, match='depth'):
        api.query(uri(project, 'from=main&depth=1.5'), depth=3)
    with pytest.raises(ValueError, match='from'):
        api.query(uri(project, ''), **{'from': 'main'})
    with pytest.raises(ValueError, match='from'):
        api.query(uri(project), **{'from': None})


@UNTIL_CUT
def test_direct_method_rejects_constructor_alias_remains_supported(project):
    adapter = TraceAdapter(str(project), params={'root': 'main', 'depth': 1})
    with pytest.raises(TypeError, match='depth'):
        adapter.get_structure(depth=3)
    assert adapter.get_structure()['depth'] == 1


@UNTIL_CUT
def test_typed_percent_selector_is_literal_and_resource_codec_applies(project):
    path = project / 'literal%20+name.py'
    path.write_text('def literal_entry():\n    return 1\n', encoding='utf-8')
    entry = path.name + ':literal_entry'
    answer = api.query(uri(project), **{'from': entry})
    assert answer['root'] == entry and answer['frames'][0]['resolved']
    decoded = project / 'literal space'
    decoded.mkdir()
    (decoded / 'app.py').write_text(SOURCE, encoding='utf-8')
    encoded = project / 'literal%20space'
    answer = api.query(uri(encoded), depth=1)
    assert answer['source'] == decoded.as_posix()
    assert answer['frames'][0]['resolved']


@UNTIL_CUT
def test_constructs_once_inside_host_request_and_preserves_carrier(project, monkeypatch):
    from reveal.adapters import trace
    from reveal.utils.request_cache import in_host_request
    original_init, original_build = TraceAdapter.__init__, trace._build_trace
    initialized, requests = [], []
    def initialize(self, *args, **kwargs):
        initialized.append(True)
        original_init(self, *args, **kwargs)
    def build(*args, **kwargs):
        requests.append(in_host_request())
        return original_build(*args, **kwargs)
    with collect_query_keys() as keys:
        owner = TraceAdapter(str(project), 'from=main&depth=1')
        before = list(peek_query_items(owner.query_params))
        clean = owner.get_structure()
        assert {'from', 'depth'} <= keys.used
        monkeypatch.setattr(TraceAdapter, '__init__', initialize)
        monkeypatch.setattr(trace, '_build_trace', build)
        assert api.query(uri(project), depth=3)['depth'] == 3
        assert initialized == requests == [True]
        assert owner.get_structure() == clean
        assert list(peek_query_items(owner.query_params)) == before


@UNTIL_CUT
def test_reused_composition_diagnostics_clear_after_real_reader_repair(project, monkeypatch):
    import builtins
    from pathlib import Path
    original = builtins.open
    denied = []
    def opened(file, *args, **kwargs):
        if isinstance(file, (str, Path)) and Path(file) == project / 'app.py':
            denied.append(True)
            raise PermissionError('TRACE_READER_DENIED')
        return original(file, *args, **kwargs)
    owner = TraceAdapter(str(project), 'from=main')
    clean = owner.get_structure()
    with monkeypatch.context() as context:
        context.setattr(builtins, 'open', opened)
        first = owner.get_structure()
        assert denied and first['meta']['warnings']
        assert owner.get_structure() == first
    assert owner.get_structure() == clean


@UNTIL_CUT
def test_custom_subclass_structure_and_element_forwarding_remain(project, monkeypatch):
    from reveal.adapters import base
    class Plugin(TraceAdapter):
        @classmethod
        def from_uri(cls, scheme, resource, element=None):
            return cls(resource, 'from=main')
        def get_structure(self, **kwargs):
            return {'received': kwargs}
        def get_element(self, name, **kwargs):
            return {'name': name, 'received': kwargs}
    original = base.get_adapter_class
    monkeypatch.setattr(base, 'get_adapter_class', lambda scheme: Plugin if scheme == 'trace-plugin' else original(scheme))
    assert api.query(f'trace-plugin://{project.as_posix()}', root=False) == {'received': {'root': False}}
    assert api.query(f'trace-plugin://{project.as_posix()}', element_name='entry', depth=0) == {
        'name': 'entry', 'received': {'depth': 0}}


@UNTIL_CUT
def test_trace_nested_and_interrupted_composition_restore_diagnostic_lifetime(project, monkeypatch):
    owner = TraceAdapter(str(project), 'from=main')
    clean = owner.get_structure()
    outer_warning = {'type': 'outer_control', 'message': 'outer analysis warning'}
    with owner.composition_run():
        owner.fold_meta({'warnings': [outer_warning]})
        assert owner.get_structure() == clean
        assert owner.composed_meta()['warnings'] == [outer_warning]
    assert owner.composed_meta() is None
    def interrupted():
        owner.record_composed_error('trace_control', project, OSError('interrupted source'))
        raise RuntimeError('TRACE_INTERRUPTED')
    with monkeypatch.context() as context:
        context.setattr(owner, '_get_structure', interrupted)
        with pytest.raises(RuntimeError, match='TRACE_INTERRUPTED'):
            owner.get_structure()
    assert owner.composed_meta() is None
    assert owner.get_structure() == clean
