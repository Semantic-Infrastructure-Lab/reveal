"""scripts/release_sweep.py (BACK-2934): what it calls a failure, and that it can see one.

The sweep itself is a by-hand release step (it installs a wheel and asks thousands of requests); these pin the
verdicts it decides with, and run its fuzz part against a stand-in that crashes and one that answers.
"""
import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / 'scripts' / 'release_sweep.py'
pytestmark = pytest.mark.component


@pytest.fixture(scope='module')
def sweep():
    spec = importlib.util.spec_from_file_location('release_sweep', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _answer(rc=0, out='', err=''):
    return {'rc': rc, 'out': out, 'err': err}


@pytest.mark.parametrize('args,answer,verdict', [
    ([], _answer(0, 'fine'), None),
    ([], _answer(2, '', 'Error: Path not found'), None),
    ([], _answer(3, '', 'lost a file'), None),  # an honest loss
    ([], _answer(1, '', 'Traceback (most recent call last):'), 'traceback'),
    ([], _answer(139), 'exit-code'),
    ([], _answer('hang'), 'hang'),
    ([], _answer(2, '', "Error: 'NoneType' object is not iterable"), 'python-error'),
    (['--format', 'json'], _answer(0, '{"a": 1}'), None),
    (['--format', 'json'], _answer(0, 'not json'), 'bad-json'),
    (['--format', 'json'], _answer(2, '', 'refused'), None),
    (['json', 'j.json'], _answer(0, 'text about json'), None),  # the noun, not the format
])
def test_judge(sweep, args, answer, verdict):
    assert sweep.judge(args, answer) == verdict


@pytest.mark.parametrize('kind,value,answer,plain,verdict', [
    ('integer', 'abc', _answer(2), _answer(0), None),
    ('integer', 'abc', _answer(0), _answer(0), 'read: accepted as a number'),
    ('string', 'zzz', _answer(3), _answer(0), 'exit-3'),
    ('string', 'zzz', _answer(3), _answer(3), None),
    ('string', '', _answer(0), _answer(0), 'read: accepted an empty value'),
])
def test_judge_value(sweep, kind, value, answer, plain, verdict):
    assert sweep.judge_value(kind, value, answer, plain) == verdict


@pytest.mark.parametrize('cli,is_error,message,verdict', [
    (_answer(2, '', 'no such ref'), True, 'no such ref', None),
    (_answer(2, '', 'no such ref'), True, 'Internal error', 'masked'),
    (_answer(2, '', 'no such ref'), False, 'an answer', 'masked'),
    (_answer(0, 'an answer'), False, 'an answer', None),
])
def test_judge_mcp(sweep, cli, is_error, message, verdict):
    assert sweep.judge_mcp(cli, is_error, message) == verdict


def test_the_control_is_flagged(sweep, tmp_path):
    assert sweep.control(tmp_path) == 'traceback'


@pytest.mark.parametrize('code,flagged', [("raise ValueError('x')", True), ("print('{}')", False)])
def test_fuzz_reports_a_crash_and_only_a_crash(sweep, tmp_path, monkeypatch, code, flagged):
    monkeypatch.setattr(sweep, 'EXTENSIONS', ['.py'])
    monkeypatch.setattr(sweep, 'NAMES', ())
    monkeypatch.setattr(sweep, 'BODIES', {'empty': b''})
    monkeypatch.setattr(sweep, 'DIRECTORY_REQUESTS', ('check {}',))
    count, rows = sweep.fuzz({'reveal': [sys.executable, '-c', code]}, tmp_path)
    assert count == 3
    assert [r['verdict'] for r in rows] == (['traceback'] * 3 if flagged else [])


def test_children_never_see_the_real_home(sweep, tmp_path):
    env = sweep.child_environment(tmp_path)
    assert env['HOME'] == str(tmp_path) and env['XDG_CONFIG_HOME'].startswith(str(tmp_path))
    assert 'PYTHONPATH' not in env and Path(env['XDG_CACHE_HOME']) != tmp_path
