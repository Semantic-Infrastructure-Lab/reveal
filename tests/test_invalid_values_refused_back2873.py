"""BACK-2873, BACK-2882, BACK-2883, BACK-2884: a value reveal cannot honour is an invalid request (exit 2), never a
default, a silently dropped control or a mangled answer.
"""
import json

import pytest

from conftest import _run_reveal_direct


@pytest.fixture
def fx(tmp_path, monkeypatch):
    (tmp_path / 'src').mkdir()
    (tmp_path / 'src' / 'a.py').write_text('import os\nimport sys\n\n\ndef f():\n    return os, sys\n', encoding='utf-8')
    (tmp_path / 'd.md').write_text('# T\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _refused(argv, *needles):
    run = _run_reveal_direct(*argv)
    assert run.returncode == 2, (argv, run.returncode, run.stdout, run.stderr)
    for needle in needles:
        assert needle in run.stderr, (argv, needle, run.stderr)


@pytest.mark.parametrize('argv', [
    ['check', 'src', '--severity', 'bogus'], ['check', 'src/a.py', '--severity', 'hgih'],
    ['check', 'src', '--severity='], ['src/a.py', '--check', '--severity', 'bogus'],
], ids=['directory', 'file', 'empty', 'legacy-flag'])
def test_unknown_severity(fx, argv):
    _refused(argv, '--severity', 'low, medium, high, critical')


def test_severity_stays_case_insensitive(fx):
    assert _run_reveal_direct('check', 'src', '--severity', 'HIGH').returncode == 0


@pytest.mark.mcp
def test_mcp_check_refuses_an_unknown_severity(fx):
    from mcp.server.mcpserver.exceptions import ToolError
    from reveal import mcp_server
    with pytest.raises(ToolError, match='low, medium, high, critical'):
        mcp_server.mcp._tool_manager._tools['reveal_check'].fn(path='src', severity='bogus')


@pytest.mark.parametrize('value', ['abc', '-5', '', '10-rows', 'x-lines', '1.5'])
def test_pack_budget(fx, value):
    _refused(['pack', 'src', f'--budget={value}'], 'budget')


@pytest.mark.parametrize('value, key, expected', [('500', 'budget_tokens', 500), ('40-lines', 'budget_lines', 40),
                                                  ('300-tokens', 'budget_tokens', 300), ('0', 'budget_tokens', 0)])
def test_pack_budget_spellings_that_answer(fx, value, key, expected):
    run = _run_reveal_direct('pack', 'src', '--budget', value, '--format', 'json')
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout)['meta'][key] == expected


@pytest.mark.parametrize('argv, name', [
    (['pack', 'src', '--against='], 'against'), (['pack', 'src', '--focus='], 'focus'),
    (['ast', 'src', '--reveal-type='], 'reveal-type'), (['markdown', '.', '--backlinks='], 'backlinks'),
])
def test_empty_named_value(fx, argv, name):
    _refused(argv, name, 'needs a value')


@pytest.mark.parametrize('argv, flag', [
    (['src/a.py', '--max-items', '-1'], '--max-items'), (['src/a.py', '--max-snippet-chars', '-1'], '--max-snippet-chars'),
    (['src', '--grep', 'os', '--max-items', '-1'], '--max-items'), (['src', '--dir-limit', '-1'], '--dir-limit'),
    (['src', '--max-entries', '-1'], '--max-entries'), (['src', '--depth', '-1'], '--depth'),
    (['d.md', '--related', '--related-depth', '-3'], '--related-depth'),
    (['d.md', '--related', '--related-limit', '-3'], '--related-limit'),
    (['check', 'src', '--limit', '-1'], '--limit'), (['check', 'src', '--max-items', '-1'], '--max-items'),
    (['check', 'src', '--max-snippet-chars', '-1'], '--max-snippet-chars'),
    (['calls', 'src', '--callers', 'f', '--max-items', '-1'], '--max-items'),
])
def test_negative_cap(fx, argv, flag):
    _refused(argv, flag, '0 or more')


@pytest.mark.parametrize('argv', [['src', '--dir-limit', '0'], ['src', '--max-entries', '0'], ['check', 'src', '--limit', '0']])
def test_zero_still_answers(fx, argv):
    assert _run_reveal_direct(*argv).returncode == 0


def test_api_refuses_a_negative_cap(fx):
    from reveal import api
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError, match='max-items must be 0 or more'):
        api.analyze('src/a.py', max_items=-1)


@pytest.mark.parametrize('resource', ['sessions', 'session/zz'])
def test_claude_base_path_that_is_not_there(fx, resource):
    _refused(['claude', resource, '--base-path', 'nodir'], '--base-path', 'nodir', 'not found')
