"""BACK-3265, BACK-3260: every on/off ``REVEAL_*`` variable takes the same words, and ``REVEAL_NO_CONFIG=1`` skips the
config files, not the other variables.

Before: ``REVEAL_BREADCRUMBS=off`` turned the hints on, in a pipe too (only 0, false and no were off);
``REVEAL_NO_CONFIG=true`` was ignored; ``REVEAL_NO_UPDATE_CHECK=0`` stopped the check; a word that means neither was
taken for one state in silence. ``REVEAL_NO_CONFIG=1`` dropped ``REVEAL_C901_THRESHOLD``, ``REVEAL_RULES_*``,
``REVEAL_IGNORE`` and ``REVEAL_BREADCRUMBS``, against the configuration guide and its CI recipe.

Each switch is judged by what the command does, never by the reader's return value.
"""

import asyncio
import contextlib
import importlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import reveal

from reveal.config import RevealConfig
from reveal.utils.env_settings import ENV_VARS

from conftest import _run_reveal_direct

ON = ('1', 'true', 'yes', 'on', 'TRUE', 'On', ' yes ')
OFF = ('0', 'false', 'no', 'off', 'FALSE', 'Off', ' no ')
NEITHER = ('maybe', '2', 'n', 'disabled')

SWITCHES = sorted(name for name, row in ENV_VARS.items() if row.kind == 'switch')
# A word that means neither state: these fail the request, the rest warn and use the default.
FAILS_THE_REQUEST = {'REVEAL_NO_CONFIG', 'REVEAL_BREADCRUMBS'}
DEFAULT_ON = {'REVEAL_DISK_CACHE'}
BLANK_IS_OFF = {'REVEAL_DISK_CACHE'}  # documented: an empty value turns the cache off

SOURCE = '''import os


def load(a):
    try:
        return os.path.join(a, "a long enough line")
    except:
        return None


def pick(a):
    if a == 1:
        return 1
    if a == 2:
        return 2
    return 3
'''


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A project whose config file turns B001 off, with no variable and no user config set."""
    for name in list(os.environ):
        if name.startswith('REVEAL_') and name != 'REVEAL_MAX_WORKERS':
            monkeypatch.delenv(name)
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    monkeypatch.setenv('REVEAL_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('REVEAL_DISK_CACHE', '0')
    root = tmp_path / 'proj'
    (root / 'src').mkdir(parents=True)
    (root / 'a.py').write_text(SOURCE, encoding='utf-8')
    (root / 'src' / 'gen.py').write_text(SOURCE, encoding='utf-8')
    (root / 'c.json').write_text('{"a": 1}\n', encoding='utf-8')
    (root / '.reveal.yaml').write_text('root: true\nrules:\n  disable: [B001]\n', encoding='utf-8')
    monkeypatch.chdir(root)
    RevealConfig.reset_request_cache()
    yield root
    RevealConfig.reset_request_cache()


def _run(*argv):
    RevealConfig.reset_request_cache()
    return _run_reveal_direct(*argv)


def _no_config(project, monkeypatch):
    run = _run('check', 'a.py', '--format', 'grep')
    return 'B001' in run.stdout, run


def _breadcrumbs(project, monkeypatch):
    run = _run('a.py')
    return 'Next: ' in run.stdout, run


def _no_update_check(project, monkeypatch):
    asked = []

    def urlopen(request, timeout=None):
        asked.append(request.full_url)
        raise OSError('no network in a test')
    monkeypatch.setattr('urllib.request.urlopen', urlopen)
    monkeypatch.setattr('reveal.config.get_cache_path', lambda name: project.parent / name)
    run = _run('a.py')
    return asked == [], run


def _perf_log(project, monkeypatch):
    log = project.parent / 'perf.jsonl'
    monkeypatch.setattr('reveal.main.PERF_LOG_PATH', log)
    run = _run('a.py')
    return log.exists(), run


def _disk_cache(project, monkeypatch):
    cache = project.parent / 'cache'
    monkeypatch.setenv('REVEAL_CACHE_DIR', str(cache))
    run = _run('a.py')
    return cache.exists(), run


# The server reads its variables once, when it starts, so each spelling gets a server of its own. *asked* is every URL
# the call opened: a tool call never looks for a newer reveal, whatever REVEAL_NO_UPDATE_CHECK says.
_MCP_CALL = '''
import asyncio, sys, urllib.request
from mcp.types import CallToolRequestParams
import reveal.config
from reveal import mcp_server
asked = []
def urlopen(request, timeout=None):
    asked.append(request.full_url)
    raise OSError('no network in a test')
urllib.request.urlopen = urlopen
reveal.config.get_cache_path = lambda name: __import__('pathlib').Path(sys.argv[1]).parent.parent / name
params = CallToolRequestParams(name='reveal_structure', arguments={'path': sys.argv[1]})
result = asyncio.run(mcp_server.mcp._handle_call_tool(None, params))
print(result.is_error, asked)
'''


def _mcp_call(project, **variables):
    env = {**os.environ, 'PYTHONPATH': str(Path(__file__).resolve().parents[1]), **variables}
    return subprocess.run([sys.executable, '-c', _MCP_CALL, str(project / 'a.py')], env=env, cwd=project,
                          capture_output=True, encoding='utf-8', timeout=120)


def _mcp_access_log(project, monkeypatch):
    """The server's module, run anew: a start of the server without a new interpreter. The last test starts real ones."""
    log = project.parent / 'access.jsonl'
    monkeypatch.setenv('REVEAL_MCP_ACCESS_LOG_PATH', str(log))
    monkeypatch.setattr('reveal.config.get_cache_path', lambda name: project.parent / name)
    from mcp.types import CallToolRequestParams

    import reveal.mcp_server
    asked, out, err = [], io.StringIO(), io.StringIO()

    def urlopen(request, timeout=None):
        asked.append(request.full_url)
        raise OSError('no network in a test')
    monkeypatch.setattr('urllib.request.urlopen', urlopen)
    monkeypatch.setattr(reveal, 'mcp_server', reveal.mcp_server)  # both are put back after the test
    monkeypatch.delitem(sys.modules, 'reveal.mcp_server')
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        server = importlib.import_module('reveal.mcp_server')
        params = CallToolRequestParams(name='reveal_structure', arguments={'path': str(project / 'a.py')})
        result = asyncio.run(server.mcp._handle_call_tool(None, params))
    assert (result.is_error, asked) == (False, []), err.getvalue()
    return log.exists(), SimpleNamespace(returncode=0, stdout=out.getvalue(), stderr=err.getvalue())


OBSERVE = {
    'REVEAL_NO_CONFIG': _no_config,
    'REVEAL_BREADCRUMBS': _breadcrumbs,
    'REVEAL_NO_UPDATE_CHECK': _no_update_check,
    'REVEAL_PERF_LOG': _perf_log,
    'REVEAL_DISK_CACHE': _disk_cache,
    'REVEAL_MCP_ACCESS_LOG': _mcp_access_log,
}


def test_every_switch_has_an_observation():
    """A new on/off variable is judged here too."""
    assert sorted(OBSERVE) == SWITCHES


@pytest.mark.parametrize('name', SWITCHES)
@pytest.mark.parametrize('word, state', [(word, True) for word in ON] + [(word, False) for word in OFF])
def test_every_switch_takes_every_word(project, monkeypatch, name, word, state):
    monkeypatch.setenv(name, word)
    observed, run = OBSERVE[name](project, monkeypatch)
    assert observed is state, run.stderr
    assert name not in run.stderr


@pytest.mark.parametrize('name', SWITCHES)
def test_an_unset_switch_is_its_default_and_a_blank_one_is_unset(project, monkeypatch, name):
    monkeypatch.delenv(name, raising=False)
    observed, _ = OBSERVE[name](project, monkeypatch)
    assert observed is (name in DEFAULT_ON)


@pytest.mark.parametrize('name', SWITCHES)
@pytest.mark.parametrize('blank', ['', '  '])
def test_a_blank_switch_is_unset_or_the_documented_off(project, monkeypatch, name, blank):
    monkeypatch.setenv(name, blank)
    observed, run = OBSERVE[name](project, monkeypatch)
    assert observed is (name in DEFAULT_ON and name not in BLANK_IS_OFF)
    assert name not in run.stderr


@pytest.mark.parametrize('name', SWITCHES)
@pytest.mark.parametrize('word', NEITHER)
def test_a_word_that_is_neither_is_said(project, monkeypatch, name, word):
    monkeypatch.setenv(name, word)
    observed, run = OBSERVE[name](project, monkeypatch)
    said = [line for line in run.stderr.splitlines() if f'{name}={word!r}' in line]
    assert len(said) == 1, run.stderr
    if name in FAILS_THE_REQUEST:
        assert run.returncode == 2
        assert 'Traceback' not in run.stderr
    else:
        assert run.returncode == 0
        assert observed is (name in DEFAULT_ON)


@pytest.mark.parametrize('name', ['REVEAL_NO_UPDATE_CHECK', 'REVEAL_DISK_CACHE'])
def test_the_json_answer_carries_the_warning(project, monkeypatch, name):
    monkeypatch.setenv(name, 'maybe')
    monkeypatch.setattr('reveal.config.get_cache_path', lambda cache: project.parent / cache)
    monkeypatch.setattr('urllib.request.urlopen', lambda *a, **k: (_ for _ in ()).throw(OSError('no network')))
    monkeypatch.setenv('REVEAL_CACHE_DIR', str(project.parent / 'cache'))
    run = _run('check', 'a.py', '--format', 'json')
    said = [entry for entry in json.loads(run.stdout)['meta']['warnings'] if f"{name}='maybe'" in entry['message']]
    assert len(said) == 1
    assert name not in run.stderr


# The routes that read configuration: each refuses a REVEAL_NO_CONFIG it cannot read, once, and answers nothing.
@pytest.mark.parametrize('argv', [
    ['a.py'], ['a.py', 'load'], ['.'], ['check', 'a.py'], ['check', '.'], ['ast', '.'], ['imports', '.'],
    ['metrics', '.'], ['overview', '.'], ['json://c.json'], ['reveal://config'],
], ids=' '.join)
def test_an_unreadable_no_config_fails_every_route(project, monkeypatch, argv):
    assert _run(*argv).returncode in (0, 1)
    monkeypatch.setenv('REVEAL_NO_CONFIG', 'maybe')
    run = _run(*argv)
    assert (run.returncode, run.stdout) == (2, '')
    assert run.stderr.count('REVEAL_NO_CONFIG=') == 1, run.stderr


@pytest.mark.parametrize('word, skipped', [('on', True), ('1', True), ('off', False), ('0', False)])
def test_metrics_reads_no_config_as_every_command_does(project, monkeypatch, word, skipped):
    """The quality file had a NO_CONFIG test of its own, with other words."""
    quality = project / '.reveal' / 'stats-quality.yaml'
    quality.parent.mkdir()
    quality.write_text('thresholds: [1]\n', encoding='utf-8')
    monkeypatch.setenv('REVEAL_NO_CONFIG', word)
    assert _run('metrics', 'a.py').returncode == (0 if skipped else 2)


# --- REVEAL_NO_CONFIG=1 keeps the environment layer (BACK-3260) ----------------------------------

# variable -> (a value that changes the answer, the command that shows it)
LAYER = {
    'REVEAL_RULES_DISABLE': ('B001', ['check', 'a.py', '--format', 'grep']),
    'REVEAL_RULES_SELECT': ('C', ['check', 'a.py', '--format', 'grep']),
    'REVEAL_IGNORE': ('src/gen.py', ['check', '.', '--format', 'grep']),
    'REVEAL_C901_THRESHOLD': ('1', ['check', 'a.py', '--format', 'grep', '--severity', 'low']),
    'REVEAL_E501_MAX_LENGTH': ('30', ['check', 'a.py', '--format', 'grep', '--severity', 'low']),
    'REVEAL_BREADCRUMBS': ('1', ['a.py']),
}
_FORMAT = {'REVEAL_FORMAT': ('json', ['a.py'])}  # read by the option itself, not by the layer


def test_every_variable_of_the_layer_is_covered():
    assert {name for name, row in ENV_VARS.items() if row.config_key} - set(_FORMAT) == set(LAYER)


@pytest.mark.parametrize('name', [*LAYER, *_FORMAT])
def test_no_config_keeps_the_variable(project, monkeypatch, name):
    value, argv = {**LAYER, **_FORMAT}[name]
    monkeypatch.setenv('REVEAL_NO_CONFIG', '1')
    without = _run(*argv)
    monkeypatch.setenv(name, value)
    kept = _run(*argv)
    monkeypatch.delenv('REVEAL_NO_CONFIG')
    (project / '.reveal.yaml').write_text('root: true\n', encoding='utf-8')  # no setting left in the file
    alone = _run(*argv)
    assert alone.stdout != without.stdout  # the variable shows in this command
    assert kept.stdout == alone.stdout


@pytest.mark.parametrize('pattern', ['src/gen.py', 'gen.py', 'src/', '/src'])
@pytest.mark.parametrize('argv', [
    ['check', '.', '--format', 'grep'], ['check', 'src', '--format', 'grep'], ['ast', '.', '--format', 'json'],
    ['.', '--files'], ['src/gen.py'],
], ids=' '.join)
def test_an_ignore_pattern_means_the_same_without_config_files(project, monkeypatch, pattern, argv):
    (project / '.git').mkdir()  # the root in both modes: a `root: true` that is not read declares none (BACK-3510)
    (project / '.reveal.yaml').write_text('root: true\n', encoding='utf-8')
    monkeypatch.setenv('REVEAL_IGNORE', pattern)
    with_files = _run(*argv)
    monkeypatch.setenv('REVEAL_NO_CONFIG', '1')
    assert _run(*argv).stdout == with_files.stdout


def test_no_config_still_skips_every_file(project, monkeypatch):
    """Control: the layer survives, the files do not."""
    user = project.parent / 'xdg' / 'reveal' / 'config.yaml'
    user.parent.mkdir(parents=True)
    user.write_text('rules:\n  disable: [C901]\n', encoding='utf-8')
    monkeypatch.setenv('REVEAL_NO_CONFIG', '1')
    monkeypatch.setenv('REVEAL_C901_THRESHOLD', '1')
    found = _run('check', 'a.py', '--format', 'grep', '--severity', 'low').stdout
    assert 'C901' in found and 'B001' in found


def test_a_bad_threshold_beside_no_config_fails(project, monkeypatch):
    monkeypatch.setenv('REVEAL_NO_CONFIG', '1')
    monkeypatch.setenv('REVEAL_C901_THRESHOLD', 'ten')
    run = _run('check', 'a.py')
    assert run.returncode == 2 and "REVEAL_C901_THRESHOLD='ten'" in run.stderr


@pytest.mark.parametrize('word', ['0', 'off', '1', ''])
def test_a_tool_call_never_checks_for_updates(project, word):
    """0 now means do check; a notice still has no place in a tool's answer."""
    run = _mcp_call(project, REVEAL_NO_UPDATE_CHECK=word)
    assert run.stdout.strip() == 'False []', run.stderr
