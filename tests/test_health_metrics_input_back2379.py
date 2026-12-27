"""Health must not manufacture child warnings by forwarding unsupported flags."""

from argparse import Namespace
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from conftest import _run_reveal_direct as run
from reveal.cli.commands.health import _check_uri


@pytest.mark.expects_refusal
@pytest.mark.parametrize('target,replacement', [
    ('metrics://{}', 'reveal metrics {}'), ('ast://{}', 'reveal ast {}'),
    ('metrics://{}?view=hotspots', 'reveal metrics {} --view hotspots')])
def test_at_the_cut_an_analysis_uri_is_refused_naming_its_command(tmp_path, monkeypatch, target, replacement):
    """health drives resource probes; an analysis-only URI is a retiring spelling wherever it is typed (D20). It ran a
    child that was refused instead, so health called it a critical failure of the target, exit 3 (BACK-2955)."""
    from reveal.cli import invocation
    monkeypatch.setattr(invocation, 'REQUEST_STAGE', 'error')
    (tmp_path / 'clean.py').write_text('value = 1\n', encoding='utf-8')
    where = tmp_path.as_posix()
    with patch('subprocess.run', side_effect=AssertionError('no child runs for a refused target')):
        response = run('health', target.format(where))
    assert response.returncode == 2, (response.stdout, response.stderr)
    assert response.stdout == ''
    assert response.stderr.strip().endswith(f'use {replacement.format(where)}.'), response.stderr


def test_a_resource_uri_is_no_retiring_spelling(tmp_path):
    """Control: a resource target keeps answering, with no note."""
    import sqlite3
    db = tmp_path / 'app.db'
    with sqlite3.connect(db) as connection:
        connection.execute('CREATE TABLE t (id INTEGER PRIMARY KEY)')
    connection.close()
    response = run('health', f'sqlite://{db.as_posix()}')
    assert response.returncode == 0, (response.stdout, response.stderr)
    assert 'deprecated' not in response.stderr


@pytest.mark.parametrize('scheme,flags', [
    ('ssl', ['--check', '--advanced', '--only-failures']),
    ('mysql', ['--check', '--advanced', '--only-failures']),
    ('domain', ['--check', '--only-failures']),
])
def test_ops_children_keep_supported_check_controls(scheme, flags):
    child = SimpleNamespace(returncode=0, stdout='{}', stderr='')
    with patch('subprocess.run', return_value=child) as process:
        answer = _check_uri(scheme, f'{scheme}://fixture.invalid', Namespace())
    assert answer.verdict == 'healthy'
    command = process.call_args.args[0]
    assert command[1:] == ['-P', '-m', 'reveal', f'{scheme}://fixture.invalid', *flags, '--format=json']  # -P: BACK-3155
    assert process.call_args.kwargs['timeout'] == 120
