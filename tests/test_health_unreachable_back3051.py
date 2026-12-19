"""BACK-3051: a health target the probe could not reach or read is unavailable (exit 3), as health's exit table says.

The adapter says so with a top-level ``error`` on its failure answer (a refused connection, a host that does not
resolve). A failure answer without one carries verdicts about the target and stays a finding (exit 1): an expired
certificate, or a domain whose DNS answers that it does not exist (DNS resolution is one of the domain check's rows).
Each JSON entry's ``exit_code`` is that target's own under health's contract, never the child's legacy code.
"""
import io
import json
from argparse import Namespace
from contextlib import redirect_stdout
from unittest.mock import patch

import pytest

from reveal.cli.commands import health
from reveal.cli.commands.health import HealthResult

MYSQL_REFUSED = {'status': 'failure', 'exit_code': 2, 'checks': [],
                 'error': "Failed to connect to MySQL at 127.0.0.1:1\nError: (2003, 'Connection refused')",
                 'summary': {'total': 0, 'passed': 0, 'warnings': 0, 'failures': 0}}
SSL_NO_HOST = {'type': 'ssl_check', 'status': 'failure', 'exit_code': 2, 'error': '[Errno -2] Name or service not known',
               'checks': [{'name': 'connection', 'status': 'failure', 'message': '[Errno -2] Name or service not known'}]}
SSL_EXPIRED = {'type': 'ssl_check', 'status': 'failure', 'exit_code': 2,
               'checks': [{'name': 'certificate_expiry', 'status': 'failure', 'message': 'Certificate expired'},
                          {'name': 'hostname_match', 'status': 'pass'}]}
DOMAIN_NXDOMAIN = {'type': 'domain_health_check', 'status': 'failure', 'exit_code': 2,
                   'checks': [{'name': 'dns_resolution', 'status': 'failure', 'message': 'Domain does not resolve'}]}


@pytest.mark.parametrize('scheme, answer, verdict, said', [
    ('mysql', MYSQL_REFUSED, 'unavailable', 'could not reach the target: Failed to connect to MySQL at 127.0.0.1:1'),
    ('ssl', SSL_NO_HOST, 'unavailable', 'could not reach the target: [Errno -2]'),
    ('ssl', SSL_EXPIRED, 'finding', 'checks failed (1 failing)'),
    ('domain', DOMAIN_NXDOMAIN, 'finding', 'checks failed (1 failing)'),
])
def test_the_answer_decides_unreached_or_finding(scheme, answer, verdict, said):
    result = health._uri_health_result(scheme, 2, json.dumps(answer))
    assert result.verdict == verdict and said in result.summary


@pytest.mark.parametrize('answer, fail_on, code', [
    (MYSQL_REFUSED, None, 3), (MYSQL_REFUSED, 'none', 3), (SSL_EXPIRED, None, 1), (SSL_EXPIRED, 'none', 0)])
def test_unreached_is_never_advisory_and_a_finding_is(answer, fail_on, code):
    result = health._uri_health_result('ssl', 2, json.dumps(answer))
    assert health._overall_exit([result], fail_on or 'findings') == code


def test_each_entry_carries_its_own_exit_under_healths_contract():
    unreached = health._uri_health_result('mysql', 2, json.dumps(MYSQL_REFUSED))
    expired = health._uri_health_result('ssl', 2, json.dumps(SSL_EXPIRED))
    args = Namespace(targets=['mysql://h', 'ssl://a', 'ssl://b'], health_all=False, format='json', fail_on=None)
    out = io.StringIO()
    with patch.object(health, '_check_target', side_effect=[unreached, expired, HealthResult(0, 'ssl: healthy')]), \
            redirect_stdout(out), pytest.raises(SystemExit) as stop:
        health.run_health(args)
    data = json.loads(out.getvalue())
    assert [(r['verdict'], r['exit_code']) for r in data['results']] == [('unavailable', 3), ('finding', 1), ('healthy', 0)]
    assert stop.value.code == data['overall_exit'] == 3


@pytest.mark.parametrize('legacy, severity, line', [(2, 'failure', 'Health: FAIL'), (1, 'warning', 'Health: WARN')])
def test_the_text_verdict_reads_severity_not_the_entrys_exit(capsys, legacy, severity, line):
    """The entry's exit_code is 1 for any finding; whether the finding is a failure or a warning is its severity."""
    result = HealthResult(legacy, 'ssl: checks failed', 'ok', verdict='finding')
    args = Namespace(targets=['ssl://a'], health_all=False, format='text', fail_on=None)
    with patch.object(health, '_check_target', return_value=result), pytest.raises(SystemExit) as stop:
        health.run_health(args)
    out = capsys.readouterr().out
    assert line in out and stop.value.code == 1
    assert ('❌' in out) == (severity == 'failure')


def test_expiring_within_reaches_the_ssl_child_only():
    """BACK-3049: --expiring-within is health's control for ssl:// targets, forwarded to the ssl child's check."""
    seen = []

    def run(cmd, **kwargs):
        seen.append(cmd)
        return type('Done', (), {'returncode': 0, 'stdout': '{}', 'stderr': ''})()

    args = Namespace(expiring_within='7')
    with patch('subprocess.run', run):
        health._check_uri('ssl', 'ssl://a.example', args)
        health._check_uri('domain', 'domain://a.example', args)
    assert seen[0][seen[0].index('--expiring-within') + 1] == '7'
    assert '--expiring-within' not in seen[1]
