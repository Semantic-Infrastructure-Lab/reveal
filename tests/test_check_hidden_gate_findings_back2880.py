"""BACK-2880: a finding that matches the ``--fail-on`` gate but that ``--severity`` hides is disclosed; ``check`` never
prints "No issues found" beside the exit 1 it causes. Exit codes are unchanged (the filter is presentation only).
"""
import json

import pytest

from conftest import _run_reveal_direct

NOTE = '1 finding at or above --fail-on high is hidden by --severity critical'


@pytest.fixture
def fx(tmp_path, monkeypatch):
    (tmp_path / 'a.py').write_text('def f():\n    try:\n        pass\n    except:\n        pass\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize('target', ['a.py', '.'], ids=['file', 'directory'])
def test_hidden_gate_finding_is_named_in_text(fx, target):
    run = _run_reveal_direct('check', target, '--select', 'B001', '--severity', 'critical')
    assert run.returncode == 1
    assert 'No issues found' not in run.stdout, run.stdout
    assert NOTE in run.stdout, run.stdout


@pytest.mark.parametrize('target', ['a.py', '.'], ids=['file', 'directory'])
def test_hidden_gate_finding_is_a_json_warning(fx, target):
    run = _run_reveal_direct('check', target, '--select', 'B001', '--severity', 'critical', '--format', 'json')
    assert run.returncode == 1
    warnings = json.loads(run.stdout)['meta']['warnings']
    assert [w for w in warnings if w['type'] == 'findings_hidden' and w['count'] == 1], warnings


def test_default_filter_with_a_low_gate_is_disclosed(fx):
    (fx / 'b.py').write_text('x = "' + 'y' * 200 + '"\n', encoding='utf-8')
    run = _run_reveal_direct('check', 'b.py', '--select', 'E501', '--fail-on', 'low')
    assert run.returncode == 1
    assert 'No issues found' not in run.stdout, run.stdout
    assert 'hidden by --severity medium' in run.stdout


@pytest.mark.parametrize('extra', [[], ['--severity', 'high'], ['--severity', 'critical', '--fail-on', 'none']],
                         ids=['default', 'shown', 'no-gate'])
def test_control_no_note_when_nothing_gating_is_hidden(fx, extra):
    run = _run_reveal_direct('check', 'a.py', '--select', 'B001', *extra)
    assert 'is hidden by' not in run.stdout and 'are hidden by' not in run.stdout


@pytest.mark.mcp
def test_mcp_check_does_not_call_a_filtered_high_finding_clean(fx):
    from reveal import mcp_server
    text = mcp_server.mcp._tool_manager._tools['reveal_check'].fn(path='a.py', select='B001', severity='critical')
    assert 'No issues found' not in text, text
    assert 'hidden by' in text
