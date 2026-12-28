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


@pytest.mark.parametrize('other', [['--check-conflicts'], []])
def test_a_read_that_does_not_filter_still_refuses_it(conf, other):
    refused = _run_reveal_direct(conf, *other, '--only-failures')
    assert refused.returncode == 2 and '--only-failures is not read by' in refused.stderr, refused.stderr
