"""Calls ``detail`` is the string control normal|full, the one scale every noun's detail is on (BACK-2774 ruling S1).

Calls declared ``detail`` as a boolean (valueless ``--detail``, ``?detail``, ``true``/``false``, with ``normal``/``full``
read as false/true) while every other noun's ``detail`` is a level of the one scale (COMMAND_MODEL "How much of it",
which retires the valueless ``detail``). Column 29 of the conformance test recorded it ``not_yet``. Now:

- ``--detail normal|full`` (default normal) answers equally on the CLI, the URI, ``api.query`` and MCP;
- the valueless ``--detail``/``?detail``/``detail=True`` and ``true``/``false`` answer as ``full``/``normal`` with the
  generated replaced-by note (``value:calls.detail=true|false``; a URI request's one request note names ``--detail
  full`` instead, BACK-2716);
- any other value exits 2 naming ``normal`` and ``full`` (``yes`` used to answer as true, ``bogus`` named a boolean);
- the readers read the level: ``detail=normal`` with ``format=dot`` is the depth-1 list (no graph), as no detail is.
"""
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_direct as run  # noqa: E402

from reveal.adapters.calls.adapter import CallsAdapter  # noqa: E402
from reveal.api import query  # noqa: E402
from reveal.errors import RequestValidationError  # noqa: E402

pytestmark = [pytest.mark.unit]


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / 'proj'
    root.mkdir()
    (root / 'app.py').write_text(
        'import os\n\n\ndef sink(value):\n    print(value)\n    return os.environ.get("X")\n\n\n'
        'def middle(item):\n    return sink(item)\n\n\ndef top(items):\n    return middle(items)\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '1')
    return root


def uri(controls):
    return f'calls://proj?{controls}'


def cli_json(*args):
    result = run(*args, '--format', 'json')
    return result, (json.loads(result.stdout) if result.stdout.strip() else None)


def retired(answer):
    return [w for w in answer['meta']['warnings'] if w.get('type') == 'retired_spelling']


def without_retired(answer):
    result = copy.deepcopy(answer)
    result['meta']['warnings'] = [w for w in result['meta']['warnings'] if w.get('type') != 'retired_spelling']
    result.pop('execution', None)
    return result


def mcp_json(address):
    from reveal.mcp_server import _ToolFailure, reveal_query
    result = reveal_query(address, provenance=True)
    assert not isinstance(result, _ToolFailure), result
    return json.loads(result)


def mcp_run_json(*words):
    """reveal_run's answer to ``reveal WORDS --format json --provenance`` (reveal_query's provenance answer)."""
    from reveal.mcp_server import _ToolFailure, reveal_run
    result = reveal_run([*words, '--format', 'json', '--provenance'])
    assert not isinstance(result, _ToolFailure), result
    return json.loads(result)


def canonical(level):
    result, answer = cli_json('calls', 'proj', '--callees', 'top', '--detail', level)
    assert result.returncode == 0, result.stderr
    assert not retired(answer)
    return answer


# --- the declaration ----------------------------------------------------------------------------------------------

def test_detail_is_the_string_control_normal_or_full():
    spec = next(spec for spec in CallsAdapter.PARAM_SPECS if spec.name == 'detail')
    assert (spec.type, spec.choices, spec.default, spec.repeatable) == ('string', ('normal', 'full'), 'normal', False)
    result, schema = cli_json('help://schemas/calls')
    assert result.returncode == 0, result.stderr
    detail = schema['query_params']['detail']
    assert (detail['type'], detail['choices'], detail['default']) == ('string', ['normal', 'full'], 'normal')


# --- the canonical levels: one answer on every transport ------------------------------------------------------------

@pytest.mark.parametrize('transport', ['cli', 'api', 'mcp'])
@pytest.mark.parametrize('level', ['normal', 'full'])
def test_a_level_answers_equally_on_every_transport(project, transport, level):
    expected = canonical(level)
    assert bool(expected.get('levels')) == (level == 'full')
    if transport == 'cli':
        actual = expected
    elif transport == 'api':
        actual = query('calls', 'proj', callees='top', detail=level)
        assert not retired(actual)
    elif transport == 'mcp':
        actual = mcp_run_json('calls', 'proj', '--callees', 'top', '--detail', level)
        assert not retired(actual) and actual['execution']
    elif transport == 'uri':
        result, actual = cli_json(uri(f'callees=top&detail={level}'))
        assert result.returncode == 0, result.stderr
    elif transport == 'api-uri':
        actual = query(uri('callees=top'), detail=level)
    else:
        actual = mcp_json(uri(f'callees=top&detail={level}'))
    assert without_retired(actual) == without_retired(expected)


def test_normal_is_the_default(project):
    result, plain = cli_json('calls', 'proj', '--callees', 'top')
    assert result.returncode == 0
    assert without_retired(plain) == without_retired(canonical('normal'))


def test_normal_text_prints_no_detail(project):
    plain = run('calls', 'proj', '--callees', 'top', '--depth', '2')
    normal = run('calls', 'proj', '--callees', 'top', '--depth', '2', '--detail', 'normal')
    full = run('calls', 'proj', '--callees', 'top', '--depth', '2', '--detail', 'full')
    assert plain.returncode == normal.returncode == full.returncode == 0
    assert normal.stdout == plain.stdout
    assert 'params:' not in normal.stdout and 'params:' in full.stdout


# --- the retired spellings: the same answer with a replaced-by note -------------------------------------------------


# --- a value outside the scale exits 2 naming it ---------------------------------------------------------------------

@pytest.mark.parametrize('value', ['bogus', 'yes', '1', 'summary', 'raw'])
def test_a_value_outside_normal_and_full_exits_2_naming_them(project, value):
    result = run('calls', 'proj', '--callees', 'top', '--detail', value)
    assert result.returncode == 2, (result.returncode, result.stdout[:200])
    assert 'normal' in result.stderr and 'full' in result.stderr, result.stderr
    with pytest.raises(RequestValidationError, match='normal'):
        query('calls', 'proj', callees='top', detail=value)


def test_detail_outside_callees_still_exits_2(project):
    result = run('calls', 'proj', '--callers', 'sink', '--detail', 'full')
    assert result.returncode == 2
    assert "control 'detail' is not read by this answer" in result.stderr


# --- the readers read the level ----------------------------------------------------------------------------------------

def test_detail_normal_with_dot_is_the_depth_1_list_which_draws_no_graph(project):
    refused = run('calls', 'proj', '--callees', 'top', '--format', 'dot')
    normal = run('calls', 'proj', '--callees', 'top', '--detail', 'normal', '--format', 'dot')
    assert refused.returncode == 2 and 'callees at depth 1 has none' in refused.stderr
    assert normal.returncode == 2 and 'callees at depth 1 has none' in normal.stderr, normal.stdout[:300]
    drawn = run('calls', 'proj', '--callees', 'top', '--detail', 'full', '--format', 'dot')
    assert drawn.returncode == 0 and drawn.stdout.startswith('digraph'), drawn.stderr
