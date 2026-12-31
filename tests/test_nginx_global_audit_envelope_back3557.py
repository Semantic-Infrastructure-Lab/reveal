"""``reveal nginx.conf --global-audit`` answers as the rest of reveal does: the envelope, ``check``'s severity words, the four exits (BACK-3557).

Its JSON had no ``contract_version``, ``source`` or ``meta``, wrote ``"HIGH"`` for ``check``'s ``"high"``, and a missing directive exited 2, which
means an invalid request, while a ``.conf`` that is not nginx's exited 1, which means findings.
"""
import json

import pytest

from conftest import _run_reveal_direct as run
from reveal.reveal_types import CONTRACT_VERSION

pytestmark = pytest.mark.cli

GAPS = 'worker_processes auto;\nhttp {\n    server_tokens off;\n    server {\n        listen 80;\n    }\n}\n'
CLEAN = '''worker_processes auto;
http {
    server_tokens off;
    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Content-Type-Options nosniff;
    add_header X-Frame-Options SAMEORIGIN;
    ssl_protocols TLSv1.2 TLSv1.3;
    resolver 8.8.8.8;
    limit_req_zone $binary_remote_addr zone=main:10m rate=10r/s;
    client_max_body_size 20m;
    gzip on;
    server { listen 80; }
}
'''
SEVERITIES = {'hsts': 'high', 'xcto': 'medium', 'xfo': 'medium', 'server_tokens': 'medium', 'ssl_protocols': 'medium', 'client_max_body_size': 'low',
              'limit_req_zone': 'low', 'resolver': 'low', 'gzip': 'info', 'worker_processes': 'info'}


@pytest.fixture
def audit(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def ask(text, *argv, flag='--global-audit'):
        (tmp_path / 'nginx.conf').write_text(text, encoding='utf-8', newline='\n')
        return run('nginx.conf', flag, *argv)
    return ask


def envelope(document):
    return {key: document.get(key) for key in ('contract_version', 'type', 'source', 'source_type', 'meta')}


def expected(kind, warnings=(), errors=()):
    return {'contract_version': CONTRACT_VERSION, 'type': kind, 'source': 'nginx.conf', 'source_type': 'file',
            'meta': {'warnings': list(warnings), 'errors': list(errors)}}


@pytest.mark.parametrize('argv, missing_only', [((), False), (('--only-failures',), True)], ids=['all', 'only failures'])
def test_the_document_has_the_envelope_and_lower_case_severities(audit, argv, missing_only):
    document = json.loads(audit(GAPS, '--format', 'json', *argv).stdout)
    assert envelope(document) == expected('nginx_global_audit')
    listed = {key: word for key, word in SEVERITIES.items() if not (missing_only and key in ('server_tokens', 'worker_processes'))}
    assert [(row['id'], row['severity']) for row in document['findings']] == list(listed.items())
    assert (document['has_failures'], document['only_failures']) == (True, missing_only)


@pytest.mark.parametrize('argv', [(), ('--format', 'json')], ids=['text', 'json'])
@pytest.mark.parametrize('text, code', [(GAPS, 1), (CLEAN, 0)], ids=['a gap', 'no gap'])
def test_a_missing_directive_is_a_finding(audit, text, code, argv):
    assert audit(text, *argv).returncode == code


def test_text_keeps_its_severity_labels(audit):
    rows = [line.split() for line in audit(GAPS).stdout.splitlines()[2:]]
    assert [row[-4] for row in rows] == ['HIGH'] + ['MED'] * 4 + ['LOW'] * 3 + ['INFO'] * 2


def test_a_conf_that_is_not_nginx_is_an_invalid_request(audit):
    message = '--global-audit is only supported for nginx config files.'
    text, answer = audit('[a]\nb = 1\n'), audit('[a]\nb = 1\n', '--format', 'json')
    assert (text.returncode, answer.returncode) == (2, 2)
    assert text.stdout == '' and message in text.stderr
    document = json.loads(answer.stdout)
    assert envelope(document) == expected('nginx_global_audit', errors=[{'code': 'invalid_request', 'message': message}])
    assert document['error'] == message


@pytest.mark.parametrize('argv', [(), ('--format', 'json'), ('--only-failures',)], ids=['text', 'json', 'only-failures'])
@pytest.mark.parametrize('text', [GAPS + '}\n', CLEAN + '}\n', CLEAN + 'server {\n'], ids=['gaps', 'no gap', 'unterminated'])
def test_a_config_that_does_not_balance_is_not_audited_in_full(audit, text, argv):
    """Incomplete beats findings (D6): the directives it found, and those it did not, may be wrong."""
    assert audit(text, *argv).returncode == 3


def test_text_does_not_call_an_unbalanced_config_clean(audit):
    assert '✅ No missing directives.' in audit(CLEAN, '--only-failures').stdout
    assert audit(CLEAN + '}\n', '--only-failures').stdout.splitlines()[-1] == '⚠️  No missing directives found; audit incomplete'


def test_a_config_that_does_not_balance_says_so(audit):
    broken = GAPS + '}\n'
    document = json.loads(audit(broken, '--format', 'json').stdout)
    assert [warning['type'] for warning in document['meta']['warnings']] == ['unbalanced_braces', 'analysis_incomplete']
    assert document['meta']['errors'] == [] and document['has_failures'] is True
    assert 'Braces do not balance' in audit(broken).stderr
    assert 'Braces do not balance' not in audit(GAPS).stderr


@pytest.mark.parametrize('text, domains', [
    ('server {\n    server_name a.example;\n    location /.well-known/acme-challenge/ {\n        root /srv/a;\n    }\n}\n', ['a.example']),
    ('server {\n    server_name a.example;\n}\n', []),
], ids=['a challenge', 'none'])
def test_the_acme_audit_has_the_envelope_and_its_own_exit(audit, monkeypatch, text, domains):
    """It asks live hosts, outside the freeze: exit 2 on a failure stays. The live check and the ACL are stand-ins."""
    from reveal.adapters.ssl import certificate
    from reveal.analyzers import nginx
    monkeypatch.setattr(certificate, 'check_ssl_health', lambda domain, **_: {'status': 'failure', 'checks': [], 'certificate': {'days_until_expiry': -3}})
    monkeypatch.setattr(nginx, '_check_nobody_access', lambda root: {'status': 'ok', 'message': ''})
    result = audit(text, '--format', 'json', flag='--validate-nginx-acme')
    document = json.loads(result.stdout)
    assert envelope(document) == expected('nginx_acme_audit')
    assert [row['domain'] for row in document['domains']] == domains
    assert result.returncode == (2 if domains else 0)
