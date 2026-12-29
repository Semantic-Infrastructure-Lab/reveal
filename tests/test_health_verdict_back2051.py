"""Every health producer classifies into the closed verdict set (BACK-2051 slice 4).

``healthy`` | ``finding`` (a completed, negative domain verdict) | ``not_applicable`` |
``unavailable`` (the target could not be reached or read) | ``incomplete`` (usable but
partial or capped evidence) | ``failed`` (the check could not produce its answer). Numeric
child exit codes do not establish this: a child exiting 2 may carry a real domain verdict or
may have crashed.
"""
import json
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest

from conftest import _run_reveal_in
from reveal.cli.commands import health
from reveal.cli.commands.health import HEALTH_VERDICTS, HealthResult, _uri_health_result

_CHECK_FAIL = {'type': 'ssl_check', 'status': 'failure', 'exit_code': 2,
               'checks': [{'name': 'connection', 'status': 'failure', 'severity': 'critical'}]}
# The batch / file:// shape: a `results` list of per-certificate rows, no `checks` list (BACK-2288).
_FILE_CERT_FAIL = {'type': 'ssl_cert_file_validation', 'status': 'failure', 'exit_code': 2,
                   'summary': {'total': 1, 'passed': 0, 'warnings': 0, 'failures': 1},
                   'results': [{'cert_path': 'expired.pem', 'status': 'failure', 'issue': 'EXPIRED 11 days ago'}]}
_CHECK_WARN = {'type': 'domain_health_check', 'status': 'warning', 'exit_code': 1, 'checks': []}
_CHECK_PASS = {'type': 'domain_health_check', 'status': 'pass', 'exit_code': 0, 'checks': []}


def test_verdict_set_is_closed():
    assert set(HEALTH_VERDICTS) == {'healthy', 'finding', 'not_applicable', 'unavailable', 'incomplete', 'failed'}


@pytest.mark.parametrize('data, code, verdict, exit_code', [
    ({}, 0, 'healthy', 0),
    (_CHECK_PASS, 0, 'healthy', 0),
    ({}, 1, 'finding', 1),                                   # completed answer, child exit 1
    (_CHECK_WARN, 1, 'finding', 1),
    (_CHECK_FAIL, 2, 'finding', 2),                          # exit 2 carrying a real verdict is not a crash
    (_CHECK_FAIL, 0, 'finding', 2),                          # nor is a verdict the exit code did not carry
    (_FILE_CERT_FAIL, 2, 'finding', 2),                      # an expired file cert is a finding, not INCOMPLETE
    (_FILE_CERT_FAIL, 0, 'finding', 2),
    ({'applicable': False}, 0, 'not_applicable', 1),
    ({'meta': {'warnings': [{'type': 'parse_recovered'}]}}, 0, 'incomplete', 1),
    ({'meta': {'errors': ['broken']}}, 0, 'incomplete', 1),
    ({'error': 'cannot answer'}, 1, 'failed', 1),
    ({}, 2, 'failed', 2),                                    # exit 2, no verdict: a crash or usage error
    ({}, -9, 'failed', 2),
    ([], 0, 'failed', 2),
])
def test_uri_children_classify_by_the_answer_not_the_exit_code(data, code, verdict, exit_code):
    result = _uri_health_result('ssl', code, json.dumps(data))
    assert (result.verdict, result.exit_code) == (verdict, exit_code)


@pytest.mark.parametrize('error', ['Certificate file not found: x.pem', 'Failed to parse certificate file x.pem'])
def test_unreadable_cert_file_is_lost_evidence_not_a_finding(error):
    data = dict(_FILE_CERT_FAIL, results=[{'cert_path': 'x.pem', 'status': 'failure', 'error': error}])
    result = _uri_health_result('ssl', 2, json.dumps(data))
    assert (result.verdict, result.exit_code) == ('failed', 2)


def test_failure_status_without_a_check_list_is_not_a_finding():
    # `status: failure` alone (no checks/results list) is not a completed check answer.
    result = _uri_health_result('ssl', 2, json.dumps({'type': 'x', 'status': 'failure', 'exit_code': 2}))
    assert (result.verdict, result.exit_code) == ('failed', 2)


def test_uri_child_that_printed_no_json_is_failed():
    result = _uri_health_result('ssl', 2, 'Traceback (most recent call last)', 'boom')
    assert (result.verdict, result.exit_code) == ('failed', 2)


def test_missing_and_unreadable_targets_are_unavailable(tmp_path):
    args = type('A', (), {'select': None})()
    assert health._check_target(str(tmp_path / 'nope'), args).verdict == 'unavailable'
    conf = tmp_path / 'site.conf'
    conf.write_text('server {}\n', encoding='utf-8')
    with patch.object(Path, 'read_text', side_effect=OSError('denied')):
        assert health._check_target(str(conf), args).verdict == 'unavailable'


def test_nginx_findings_and_clean_config(tmp_path):
    args = type('A', (), {'select': None})()
    conf = tmp_path / 'site.conf'
    conf.write_text('server {\n}\n', encoding='utf-8')
    with patch('reveal.rules.RuleRegistry.check_file', return_value=[object()]):
        assert health._check_target(str(conf), args).verdict == 'finding'
    with patch('reveal.rules.RuleRegistry.check_file', return_value=[]):
        assert health._check_target(str(conf), args).verdict == 'healthy'


def test_legacy_construction_derives_a_safe_verdict():
    # Existing callers build HealthResult(code, summary[, outcome]); an unknown outcome never reads as clean.
    assert HealthResult(0, 'ok').verdict == 'healthy'
    assert HealthResult(1, 'warn').verdict == 'finding'
    assert HealthResult(2, 'x', 'failed').verdict == 'failed'
    assert HealthResult(0, 'x', 'mystery').verdict == 'failed'


# --- aggregation: facts, never the numeric maximum of child codes --------------------------------

import io
import os
import sqlite3
import subprocess
import sys
from argparse import Namespace
from contextlib import redirect_stdout


def _finding(code=1):
    return HealthResult(code, 'f', 'ok', verdict='finding')


_HEALTHY = HealthResult(0, 'h')
_NOT_APPLICABLE = HealthResult(1, 'n/a', 'not_applicable')
_UNAVAILABLE = HealthResult(1, 'gone', 'failed', verdict='unavailable')
_INCOMPLETE = HealthResult(1, 'partial', 'partial')
_FAILED = HealthResult(2, 'boom', 'failed')


def _run(results, fail_on=None):
    args = Namespace(targets=[f't{i}' for i in range(len(results))], health_all=False, format='text',
                     select=None, fail_on=fail_on)
    with patch.object(health, '_check_target', side_effect=results), redirect_stdout(io.StringIO()):
        with pytest.raises(SystemExit) as exit_info:
            health.run_health(args)
    return exit_info.value.code


@pytest.mark.parametrize('results, fail_on, expected', [
    ([_HEALTHY], None, 0),
    ([_finding(1)], None, 1),
    ([_finding(2)], None, 1),                       # a severe finding is a finding, not the usage code
    ([_finding(1), _finding(2)], 'findings', 1),
    ([_NOT_APPLICABLE], None, 0),                   # not applicable alone never fails a run
    ([_NOT_APPLICABLE, _HEALTHY], None, 0),
    ([_UNAVAILABLE], None, 3),
    ([_INCOMPLETE], None, 3),
    ([_FAILED], None, 3),
    ([_finding(2), _FAILED], None, 3),              # lost evidence beats a findings gate
    ([_finding(1), _INCOMPLETE], 'findings', 3),
    ([_finding(2)], 'none', 0),
    ([_finding(1), _HEALTHY], 'none', 0),
    ([_finding(1), _FAILED], 'none', 3),            # none never hides a failure
    ([_UNAVAILABLE], 'none', 3),
])
def test_overall_code_comes_from_verdicts(results, fail_on, expected):
    assert _run(results, fail_on) == expected


def test_one_target_raising_is_failed_and_does_not_end_the_others():
    code = _run([_finding(1), RuntimeError('x')])
    assert code == 3


@pytest.mark.cli
def test_a_row_holds_only_what_a_health_check_establishes(tmp_path):
    """``scan_budget`` was null in every row once health scanned no files; a key that never says anything is not frozen
    at 1.0 (BACK-3523). Every route a target takes builds the same row."""
    (tmp_path / 'ok.conf').write_text('server { listen 80; server_name x.com; }\n', encoding='utf-8')
    db = tmp_path / 'app.db'
    sqlite3.connect(db).close()
    run = _run_reveal_in(tmp_path, 'health', 'ok.conf', 'gone.conf', 'sqlite://app.db', '--format', 'json')
    rows = json.loads(run.stdout)['results']
    assert [row['target'] for row in rows] == ['ok.conf', 'gone.conf', 'sqlite://app.db']
    for row in rows:
        assert set(row) == {'target', 'exit_code', 'summary', 'outcome', 'verdict', 'severity'}, row


def test_json_overall_exit_is_the_process_code_and_rows_carry_verdicts():
    args = Namespace(targets=['a', 'b'], health_all=False, format='json', select=None, fail_on=None)
    out = io.StringIO()
    with patch.object(health, '_check_target', side_effect=[_finding(2), _UNAVAILABLE]), redirect_stdout(out):
        with pytest.raises(SystemExit) as exit_info:
            health.run_health(args)
    data = json.loads(out.getvalue())
    assert data['overall_exit'] == exit_info.value.code == 3
    assert [r['verdict'] for r in data['results']] == ['finding', 'unavailable']


def _banner(rows):
    out = io.StringIO()
    with redirect_stdout(out):
        health._render_results(rows)
    return out.getvalue()


def test_banner_follows_verdicts():
    row = lambda r, t='x': {'target': t, **__import__('dataclasses').asdict(r)}  # noqa: E731
    assert 'Health: PASS' in _banner([row(_HEALTHY), row(_NOT_APPLICABLE)])
    assert 'Health: WARN' in _banner([row(_finding(1))])
    assert 'Health: FAIL' in _banner([row(_finding(2))])
    assert 'Health: INCOMPLETE' in _banner([row(_finding(1)), row(_INCOMPLETE)])
    assert 'Health: INCOMPLETE' in _banner([row(_UNAVAILABLE)])


def test_banner_still_reads_rows_without_a_verdict():
    assert 'Health: FAIL' in _banner([{'target': 'code', 'exit_code': 2, 'summary': 'code: 7 violations'}])
    assert 'Health: PASS' in _banner([{'target': 'code', 'exit_code': 0, 'summary': 'code: healthy'}])


def _cli(*args):
    env = {**os.environ, 'REVEAL_DISK_CACHE': '0'}
    return subprocess.run([sys.executable, '-m', 'reveal', *args], capture_output=True, text=True,
                          env=env, timeout=180, check=False, encoding='utf-8')


def test_real_cli_codes(tmp_path):
    database = tmp_path / 'ok.db'
    connection = sqlite3.connect(database)
    connection.execute('create table t (id integer primary key)')
    connection.commit()
    connection.close()
    assert _cli('health', f'sqlite://{database.as_posix()}').returncode == 0
    gone = _cli('health', str(tmp_path / 'missing'))
    assert gone.returncode == 3
    refused = _cli('health', 'ssl://127.0.0.1:9')
    assert refused.returncode == 3                  # a refused connection never reached the cert: unavailable (BACK-3051)
    assert _cli('health', 'ssl://127.0.0.1:9', '--fail-on', 'none').returncode == 3  # lost evidence is never advisory
    assert _cli('health', str(tmp_path / 'missing'), '--fail-on', 'none').returncode == 3
    assert _cli('health').returncode == 2           # no target: usage
