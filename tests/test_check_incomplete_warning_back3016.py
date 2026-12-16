"""An incomplete ``check`` answer carries one ``analysis_incomplete`` warning, as every noun does (BACK-3016).

COMMAND_MODEL "Transports": an incomplete answer says so in itself on every transport, because MCP,
file sinks and batches have no exit code. ``check`` exited 3 when a directory could not be listed,
but its JSON ``meta.warnings`` was ``[]`` (the loss was only in ``summary.scan_disclosures``), and a
recovered parse carried ``parse_recovered`` without ``analysis_incomplete``, where ``ast``,
``metrics`` and ``imports`` carry both.
"""
import json
import os
import sys

import pytest

from conftest import _run_reveal_direct as run

unix_user = pytest.mark.skipif(
    sys.platform == 'win32' or (hasattr(os, 'geteuid') and os.geteuid() == 0),
    reason='chmod 000 does not hide a directory on Windows or from root')


def _warnings(result):
    return json.loads(result.stdout)['meta']['warnings']


@unix_user
def test_directory_loss_names_the_directory_in_one_analysis_incomplete(tmp_path, monkeypatch):
    (tmp_path / 'ok.py').write_text('x = 1\n', encoding='utf-8')
    locked = tmp_path / 'locked'
    locked.mkdir()
    (locked / 'b.py').write_text('y = 2\n', encoding='utf-8')
    locked.chmod(0o000)
    try:
        monkeypatch.chdir(tmp_path)
        result = run('check', '.', '--format', 'json')
    finally:
        locked.chmod(0o755)
    assert result.returncode == 3, result.stderr
    incomplete = [w for w in _warnings(result) if w.get('type') == 'analysis_incomplete']
    assert len(incomplete) == 1, _warnings(result)
    assert incomplete[0]['directories'] == ['locked']


def test_a_recovered_parse_also_says_incomplete(tmp_path, monkeypatch):
    (tmp_path / 'bad.py').write_text('def f(:\n    pass\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    result = run('check', '.', '--format', 'json')
    assert result.returncode == 3, result.stderr
    types = [w.get('type') for w in _warnings(result)]
    assert types.count('analysis_incomplete') == 1 and 'parse_recovered' in types, types


def test_exit_zero_keeps_the_warning(tmp_path, monkeypatch):
    # --exit-zero changes the exit code, not what the answer is built from.
    (tmp_path / 'bad.py').write_text('def f(:\n    pass\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    result = run('check', '.', '--format', 'json', '--exit-zero')
    assert result.returncode == 0
    assert 'analysis_incomplete' in [w.get('type') for w in _warnings(result)]


def test_control_a_complete_check_has_no_incomplete_warning(tmp_path, monkeypatch):
    (tmp_path / 'ok.py').write_text('x = 1\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    result = run('check', '.', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert 'analysis_incomplete' not in [w.get('type') for w in _warnings(result)]
