"""Real Trace call chains prove canonical API overlay admission.

trace (trace://, the TraceAdapter) was retired for ``calls PATH --callees FUNC --depth N --detail full``. The admission
rules it had are checked on that replacement: typed controls reach the walk, depth is 1..5 and refused before analysis, a non-canonical keyword is refused, a selector is literal.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api

SOURCE = ('def main():\n    first()\n\ndef first():\n    second()\n\ndef second():\n'
          '    third()\n\ndef third():\n    fourth()\n\ndef fourth():\n    return 1\n'
          '\ndef alternate():\n    return 2\n')


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'app.py').write_text(SOURCE, encoding='utf-8')
    return tmp_path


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
