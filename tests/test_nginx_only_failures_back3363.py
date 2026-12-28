"""--only-failures filters the nginx file audits that read it (BACK-3363).

The path-read option table sent it "nowhere", so ``reveal F.conf --global-audit --only-failures`` exited 2
"is not read by the file view" though three nginx handlers read it, the guides print the command, and 0.136.0
answered. An audit that does not read it is still refused.
"""
import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.component

CONF = ('http {\n  server_tokens off;\n  server {\n    listen 80;\n    server_name a.example;\n'
        '    location / {\n      return 200;\n    }\n  }\n}\n')


@pytest.fixture
def conf(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'nginx.conf').write_text(CONF, encoding='utf-8')
    return 'nginx.conf'


@pytest.mark.parametrize('audit', ['--global-audit', '--validate-nginx-acme', '--cpanel-certs'])
def test_an_audit_that_reads_only_failures_takes_it(conf, audit):
    plain = _run_reveal_direct(conf, audit)
    filtered = _run_reveal_direct(conf, audit, '--only-failures')
    assert 'is not read by' not in filtered.stderr, filtered.stderr
    assert filtered.returncode == plain.returncode, (plain.returncode, filtered.returncode, filtered.stderr)


def test_the_global_audit_filter_changes_the_rows(conf):
    plain = _run_reveal_direct(conf, '--global-audit', '--format', 'json')
    filtered = _run_reveal_direct(conf, '--global-audit', '--only-failures', '--format', 'json')
    # Exit 2 is this audit's own code for gaps found; a refusal has no document on stdout.
    assert filtered.returncode == plain.returncode and '"only_failures": true' in filtered.stdout, filtered.stderr
    assert '"present": true' in plain.stdout and '"present": true' not in filtered.stdout
    assert filtered.stdout and filtered.stdout != plain.stdout, 'the filter was accepted and changed nothing'


def _two_sites():
    return ''.join(f'''
server {{
  listen 443 ssl;
  server_name {name}.example;
  ssl_certificate /etc/ssl/{name}.pem;
  root /srv/{name};
  location /.well-known/acme-challenge/ {{
    root /srv/{name};
  }}
}}
''' for name in ('good', 'bad'))


@pytest.mark.parametrize('audit', ['--validate-nginx-acme', '--cpanel-certs'])
def test_the_certificate_audits_hide_the_row_that_is_no_failure(conf, tmp_path, monkeypatch, audit):
    """No network and no /var/cpanel: the live check, the ACL and the disk certificate are stand-ins."""
    from reveal.adapters.nginx import handlers
    from reveal.adapters.ssl import certificate
    from reveal.analyzers import nginx
    (tmp_path / conf).write_text(_two_sites(), encoding='utf-8')

    def health(domain, **_):
        good = domain == 'good.example'
        return {'status': 'pass' if good else 'failure', 'checks': [],
                'certificate': {'days_until_expiry': 60 if good else -3, 'serial_number': domain}}
    monkeypatch.setattr(certificate, 'check_ssl_health', health)
    monkeypatch.setattr(nginx, '_check_nobody_access', lambda root: {'status': 'ok', 'message': ''})
    # --cpanel-certs filters on the certificate being on disk, so the row that has one is the one that stays.
    monkeypatch.setattr(handlers, '_load_disk_cert', lambda path, load: (
        {'status': 'ok', 'expiry': 60, 'serial': 'other', 'not_after': None} if 'bad.example' in path else
        {'status': 'missing', 'expiry': None, 'serial': None, 'not_after': None}))
    plain = _run_reveal_direct(conf, audit)
    filtered = _run_reveal_direct(conf, audit, '--only-failures')
    assert 'good.example' in plain.stdout and 'bad.example' in plain.stdout, plain.stdout + plain.stderr
    assert 'good.example' not in filtered.stdout and 'bad.example' in filtered.stdout, filtered.stdout
    assert filtered.returncode == plain.returncode == 2


@pytest.mark.parametrize('other', [['--check-conflicts'], []])
def test_a_read_that_does_not_filter_still_refuses_it(conf, other):
    refused = _run_reveal_direct(conf, *other, '--only-failures')
    assert refused.returncode == 2 and '--only-failures is not read by' in refused.stderr, refused.stderr
