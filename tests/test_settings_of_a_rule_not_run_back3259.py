"""BACK-3259: a bad setting of a rule that is not run does not fail, whatever keeps the rule from running.

``rules.disable`` and a profile that selects other rules already excused it. ``rules.select: [B]`` beside an unusable
``rules.C901.threshold`` exited 2 although C901 did not run, and so did a bad setting of D002, which is off by default.
"""
import io
import json

import pytest

from reveal.utils.request_cache import reset_request_caches

from conftest import _run_reveal_direct

BARE_EXCEPT = 'def f(a):\n    try:\n        return a\n    except:\n        return None\n'
C901, D002 = {'C901': {'threshold': 'high'}}, {'D002': {'severity': 'x'}}
EVERY = {'files': '**/*'}


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    for name in ('REVEAL_NO_CONFIG', 'REVEAL_CONFIG', 'REVEAL_RULES_SELECT'):
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / 'proj'
    root.mkdir()
    for number in range(8):
        (root / f'a{number}.py').write_text(BARE_EXCEPT, encoding='utf-8')
    monkeypatch.chdir(root)
    yield root
    reset_request_caches()


def _configure(root, settings):
    (root / '.reveal.yaml').write_text(json.dumps({'root': True, **settings}), encoding='utf-8')


def _run(monkeypatch, *argv):
    reset_request_caches()
    monkeypatch.setattr('sys.stdin', io.StringIO('a0.py\na1.py\n'))
    run = _run_reveal_direct(*argv)
    assert 'Traceback' not in run.stderr, run.stderr[-900:]
    return run


# What keeps the rule from running: the settings, the variable REVEAL_RULES_SELECT.
NOT_RUN = {
    'select names others': ({'rules': {'select': ['B'], **C901}}, None),
    'an override selects others': ({'rules': C901, 'overrides': [{**EVERY, 'rules': {'select': ['B']}}]}, None),
    'the variable selects others': ({'rules': C901}, 'B'),
    'off by default': ({'rules': D002}, None),
    'off by default, a prefix covers it': ({'rules': {'select': ['B', 'D'], **D002}}, None),
    'its bad setting is in an override': ({'rules': {'select': ['B']}, 'overrides': [{**EVERY, 'rules': C901}]}, None),
}
# The exit code is what the bare except gives.
COMMANDS = {('check', 'a0.py'): 1, ('check', '.'): 1, ('check', '--stdin'): 1, ('metrics', 'a0.py'): 0, ('metrics', '.'): 0}


@pytest.mark.parametrize('argv', sorted(COMMANDS), ids=' '.join)
@pytest.mark.parametrize('case', sorted(NOT_RUN))
def test_it_does_not_fail(project, monkeypatch, case, argv):
    settings, variable = NOT_RUN[case]
    _configure(project, settings)
    if variable:
        monkeypatch.setenv('REVEAL_RULES_SELECT', variable)
    run = _run(monkeypatch, *argv)
    assert run.returncode == COMMANDS[argv], run.stderr[-300:]


def test_a_configured_selection_and_a_profile_agree(project, monkeypatch):
    def finds(settings, *flags):
        _configure(project, settings)
        run = _run(monkeypatch, 'check', '.', *flags, '--format', 'json')
        assert run.returncode == 1, run.stderr[-300:]
        return sorted((part['file'], finding['rule_code']) for part in json.loads(run.stdout)['files'] for finding in part['detections'])
    for bad in (C901, D002):
        assert finds({'rules': {'select': ['B'], **bad}}) == finds({'rules': bad, 'profiles': {'mine': {'select': ['B']}}}, '--profile', 'mine')


# --- controls: a rule that runs -------------------------------------------------------------------------------

RUN = {
    'nothing selected': ({'rules': C901}, (), 'C901.threshold'),
    'selected by prefix': ({'rules': {'select': ['C'], **C901}}, (), 'C901.threshold'),
    'typed': ({'rules': {'select': ['B'], **C901}}, ('--select', 'C901'), 'C901.threshold'),
    'typed, off by default': ({'rules': D002}, ('--select', 'D002'), 'D002.severity'),
    'off by default, named': ({'rules': {'select': ['D002'], **D002}}, (), 'D002.severity'),
    'off by default, turned on': ({'rules': {'D002': {'enabled': True, 'severity': 'x'}}}, (), 'D002.severity'),
}


@pytest.mark.parametrize('target', ['a0.py', '.', '--stdin'])
@pytest.mark.parametrize('case', sorted(RUN))
def test_a_bad_setting_of_a_rule_that_runs_still_fails(project, monkeypatch, case, target):
    settings, flags, key = RUN[case]
    _configure(project, settings)
    run = _run(monkeypatch, 'check', target, *flags)
    assert run.returncode == 2 and f'rules.{key}: ' in run.stderr, (run.returncode, run.stderr[-300:])


@pytest.mark.parametrize('value', ['yes', 1, 0, None, []], ids=json.dumps)
def test_an_enabled_that_says_neither_on_nor_off_fails(project, monkeypatch, value):
    """Whether D002 runs hangs on it."""
    _configure(project, {'rules': {'D002': {'enabled': value}}})
    run = _run(monkeypatch, 'check', '.')
    assert run.returncode == 2 and 'rules.D002.enabled: ' in run.stderr, (run.returncode, run.stderr[-300:])
