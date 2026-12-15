"""Calls binds canonical API overlays before choosing its operation.

A ``calls://`` URI is refused at the cut, and with it the overlay of keywords on a URI query: those tests carry
``until_cut``. The noun form, ``api.query('calls', PATH, **flags)``, keeps the answers and refusals they protected.
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct
from conftest import without_retirement_notes
from reveal.api import query as _api_query


def query(*args, **kwargs):
    """api.query without its retirement notes: legacy and canonical spellings answer alike (BACK-2654)."""
    return without_retirement_notes(_api_query(*args, **kwargs))
from reveal.adapters.calls.adapter import CallsAdapter


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'app.py').write_text(
        'def sink(a=1): return a\ndef middle(): return sink()\ndef top(): return middle()\n',
        encoding='utf-8')
    return tmp_path


def ask(project, controls='', **kwargs):
    return query(f'calls://{project.as_posix()}' + ('?' + controls if controls else ''), **kwargs)


@pytest.mark.until_cut
@pytest.mark.parametrize('mode,name,control,value', [
    ('callers', 'sink', 'depth', 2), ('callees', 'top', 'depth', 2),
    ('callees', 'top', 'detail', True), ('rank', 'callers', 'top', 1)])
def test_actual_answers_equal_uri_and_generated_cli(project, mode, name, control, value):
    controls = f'{mode}={name}&{control}={str(value).lower()}'
    expected = ask(project, controls)
    assert ask(project, **{mode: name, control: value}) == expected
    command = ['calls', str(project), f'--{mode}', name, f'--{control}']
    if value is not True:
        command.append(str(value))
    cli = _run_reveal_direct(*command, '--format', 'json')
    assert cli.returncode == 0, cli.stderr
    assert without_retirement_notes(json.loads(cli.stdout)) == expected
    if mode == 'callers':
        assert expected['depth'] == 2 and expected['total_callers'] == 2
    elif mode == 'rank':
        assert len(expected['entries']) == 1


@pytest.mark.until_cut
@pytest.mark.parametrize('value,expected', [(None, 1), (2, 2), (5, 5)])
def test_depth_overrides_and_defaults(project, value, expected):
    assert ask(project, 'callers=sink&depth=3', depth=value) == ask(project, f'callers=sink&depth={expected}')


@pytest.mark.until_cut
def test_a_zero_depth_override_is_refused(project):
    # it answered as depth 1 (the clamp); a depth outside 1..5 is an invalid request (BACK-2793)
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError, match=r'depth must be 1\.\.5, got 0'):
        ask(project, 'callers=sink&depth=3', depth=0)


@pytest.mark.until_cut
def test_false_zero_and_none_are_effective(project):
    assert ask(project, 'rank=callers&top=1', top=0) == ask(project, 'rank=callers&top=0')
    assert ask(project, 'callees=top&detail=true', detail=False) == ask(project, 'callees=top')
    assert ask(project, 'callees=top&detail=true', detail=None) == ask(project, 'callees=top')
    assert ask(project, 'callers=sink', callers=None, callees='top') == ask(project, 'callees=top')


@pytest.mark.until_cut
@pytest.mark.parametrize('kwargs,exception,match', [
    ({'unknown': True}, TypeError, 'unknown'), ({'depth': True}, ValueError, 'depth'),
    ({'depth': '1.5'}, ValueError, 'depth'), ({'top': -1}, ValueError, 'limit must be a non-negative integer'),
    ({'callees': 'top'}, ValueError, 'one answer per request'), ({'detail': True}, ValueError, 'detail')])
def test_invalid_and_contradictory_controls_reject(project, kwargs, exception, match):
    with pytest.raises(exception, match=match):
        ask(project, 'callers=sink', **kwargs)


@pytest.mark.until_cut
def test_overlay_mode_validates_after_binding_but_uri_values_validate_first(project):
    # The URI mode forbids detail, and an override cannot hide that invalid request (BACK-2692); the same overlay on a
    # valid URI changes the mode and permits it.
    with pytest.raises(ValueError, match='detail'):
        ask(project, 'callers=sink&detail=true', callers=None, callees='top')
    assert ask(project, 'callers=sink', callers=None, callees='top', detail=True) == ask(project, 'callees=top&detail')
    with pytest.raises(ValueError, match='depth'):
        ask(project, 'callers=sink&depth=bad', depth=2)
    with pytest.raises(TypeError, match='depth'):
        CallsAdapter(str(project), 'callers=sink').get_structure(depth=2)


@pytest.mark.until_cut
def test_repeated_requests_see_edit_and_preserve_required_loss(project, monkeypatch):
    assert ask(project, callers='sink')['total_callers'] == 1
    (project / 'app.py').write_text('def sink(): return 1\ndef other(): return 2\n', encoding='utf-8')
    assert ask(project, callers='sink')['total_callers'] == 0
    import builtins
    original = builtins.open
    denied = []
    def opened(file, *args, **kwargs):
        if isinstance(file, (str, Path)) and Path(file) == project / 'app.py':
            denied.append(True)
            raise PermissionError('SOURCE_DENIED')
        return original(file, *args, **kwargs)
    (project / 'app.py').write_text('def sink(): return 3\n', encoding='utf-8')
    monkeypatch.setattr(builtins, 'open', opened)
    from failed_answers import failed_query
    answer = failed_query(f'calls://{project.as_posix()}', callers='sink')  # the CLI's exit 3, raised (BACK-2788)
    assert denied
    assert any(w.get('type') == 'analysis_failed' and 'PermissionError' in str(w) and 'incomplete' in w.get('message', '')
               for w in answer['meta']['warnings']), answer


# --- the noun form: api.query('calls', PATH, **flags) is `reveal calls PATH --flags` ---------------------------------

def noun(project, **kwargs):
    """The noun form's answer, which names no retired spelling."""
    answer = _api_query('calls', str(project), **kwargs)
    assert not [w for w in answer['meta']['warnings'] if w.get('code') == 'retired_spelling'], answer['meta']
    return answer


@pytest.mark.parametrize('mode,name,control,value', [
    ('callers', 'sink', 'depth', 2), ('callees', 'top', 'depth', 2),
    ('callees', 'top', 'detail', 'full'), ('sort', '-callers', 'limit', 1)])
def test_noun_answers_equal_the_generated_cli(project, mode, name, control, value):
    expected = noun(project, **{mode: name, control: value})
    assert not expected.get('error')
    cli = _run_reveal_direct('calls', str(project), f'--{mode}={name}', f'--{control}={value}', '--format', 'json')
    assert cli.returncode == 0, cli.stderr
    assert json.loads(cli.stdout) == expected
    if mode == 'callers':
        assert expected['type'] == 'calls_query' and expected['depth'] == 2 and expected['total_callers'] == 2
    elif mode == 'sort':  # rank=callers&top=1
        assert expected['type'] == 'calls_ranking' and len(expected['entries']) == 1
    else:
        assert expected['type'] == 'calls_callees'


@pytest.mark.parametrize('value,expected', [(None, 1), (2, 2), (5, 5)])
def test_noun_depth_and_its_default(project, value, expected):
    answer = noun(project, callers='sink', depth=value)
    assert answer['depth'] == expected
    assert answer == noun(project, callers='sink', **({} if value is None else {'depth': expected}))


def test_noun_zero_depth_is_refused(project):
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError, match=r'depth must be 1\.\.5, got 0'):
        noun(project, callers='sink', depth=0)


def test_noun_zero_and_none_are_effective(project):
    # top=0 showed no rows; --limit 0 is no cap: both of the two callees are ranked.
    uncapped = noun(project, sort='-callers', limit=0)
    assert len(uncapped['entries']) == uncapped['total_unique_callees'] == 2
    assert len(noun(project, sort='-callers', limit=1)['entries']) == 1  # control: a cap of one is a cap
    assert noun(project, callees='top', detail=None) == noun(project, callees='top')
    assert noun(project, callers=None, callees='top') == noun(project, callees='top')


@pytest.mark.parametrize('kwargs,exception,match', [
    ({'unknown': True}, 'UnsupportedOverrideError', "unsupported control 'unknown'"),
    ({'depth': True}, 'RequestValidationError', "depth must be a whole number, got 'true'"),
    ({'depth': '1.5'}, 'RequestValidationError', "depth must be a whole number, got '1.5'"),
    ({'limit': -1}, 'RequestValidationError', 'limit must be a non-negative integer'),
    ({'callees': 'top'}, 'RequestValidationError', 'one answer per request'),
    ({'detail': 'full'}, 'UnreadControlError', "control 'detail' is not read by this answer")])
def test_noun_invalid_and_contradictory_controls_reject(project, kwargs, exception, match):
    from reveal import errors
    with pytest.raises(getattr(errors, exception), match=match):
        _api_query('calls', str(project), callers='sink', **kwargs)


def test_noun_repeated_requests_see_edit_and_preserve_required_loss(project, monkeypatch):
    assert noun(project, callers='sink')['total_callers'] == 1
    (project / 'app.py').write_text('def sink(): return 1\ndef other(): return 2\n', encoding='utf-8')
    assert noun(project, callers='sink')['total_callers'] == 0
    import builtins
    original = builtins.open
    denied = []
    def opened(file, *args, **kwargs):
        if isinstance(file, (str, Path)) and Path(file) == project / 'app.py':
            denied.append(True)
            raise PermissionError('SOURCE_DENIED')
        return original(file, *args, **kwargs)
    (project / 'app.py').write_text('def sink(): return 3\n', encoding='utf-8')
    monkeypatch.setattr(builtins, 'open', opened)
    from failed_answers import failed_query
    answer = failed_query('calls', str(project), callers='sink')  # the CLI's exit 3, raised (BACK-2788)
    assert denied
    assert any(w.get('type') == 'analysis_failed' and 'PermissionError' in str(w) and 'incomplete' in w.get('message', '')
               for w in answer['meta']['warnings']), answer


def test_plugin_dispatch_remains_class_local(project, monkeypatch):
    from reveal.adapters import base
    class Plugin(CallsAdapter):
        @classmethod
        def from_uri(cls, scheme, resource, element=None):
            return cls(str(project), 'callers=sink')
        def get_structure(self, **kwargs):
            return kwargs
        def get_element(self, name, **kwargs):
            return {'name': name, **kwargs}
    original = base.get_adapter_class
    monkeypatch.setattr(base, 'get_adapter_class', lambda scheme: Plugin if scheme == 'plugin' else original(scheme))
    assert query('plugin://x', arbitrary=False) == {'arbitrary': False}
    assert query('plugin://x', element_name='sink', arbitrary=0) == {'name': 'sink', 'arbitrary': 0}
