"""Health must not manufacture child warnings by forwarding unsupported flags."""

from argparse import Namespace
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from conftest import _run_reveal_direct as run
from reveal.cli.commands.health import _check_uri


@pytest.mark.until_cut
@pytest.mark.parametrize('scheme', ['metrics', 'stats'])
@pytest.mark.parametrize('format', ['text', 'json'])
def test_clean_metrics_health_stays_complete(tmp_path, scheme, format):
    (tmp_path / 'clean.py').write_text('value = 1\n', encoding='utf-8')
    response = run('health', f'{scheme}://{tmp_path.as_posix()}', '--format', format)
    assert response.returncode == 0, (response.stdout, response.stderr)
    if format == 'json':
        answer = json.loads(response.stdout)
        assert answer['overall_exit'] == 0
        assert answer['results'][0]['outcome'] == 'ok'
        assert answer['results'][0]['verdict'] == 'healthy'
    else:
        assert 'healthy' in response.stdout
    # Text prints the note once; a JSON answer carries it instead (BACK-2659).
    note = {'stats': 'note: stats:// is deprecated', 'metrics': 'note: a metrics:// request is deprecated'}[scheme]
    assert response.stderr.count(note) == (format == 'text'), response.stderr
    assert response.stderr.count('deprecated') == (format == 'text'), response.stderr
    if format == 'json':
        noted = [w['message'] for w in answer['meta']['warnings'] if w.get('code') == 'retired_spelling']
        assert len(noted) == 1 and note.removeprefix('note: ') in noted[0], noted


@pytest.mark.until_cut
@pytest.mark.parametrize('scheme', ['metrics', 'stats'])
def test_degraded_metrics_health_stays_incomplete(tmp_path, scheme):
    (tmp_path / 'broken.py').write_text('def broken(\n', encoding='utf-8')
    uri = f'{scheme}://{tmp_path.as_posix()}'
    child = run(*(('metrics', tmp_path.as_posix()) if scheme == 'metrics' else (uri,)), '--format', 'json')
    # stats:// retains its legacy process policy; health still reads its parse loss.
    assert child.returncode == (3 if scheme == 'metrics' else 0)
    assert any(warning['type'] == 'parse_recovered'
               for warning in json.loads(child.stdout)['meta']['warnings'])
    response = run('health', uri, '--format', 'json')
    assert response.returncode == 3
    answer = json.loads(response.stdout)
    assert answer['overall_exit'] == 3
    assert answer['results'][0]['verdict'] in ('incomplete', 'failed')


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
    assert command[3:] == [f'{scheme}://fixture.invalid', *flags, '--format=json']
    assert process.call_args.kwargs['timeout'] == 120
