"""The fleet audit reads what nginx reads (BACK-2318, BACK-2322).

A commented-out directive counted as set, so a site with ``# add_header X-Frame-Options`` read as protected. The
http2 row missed ``http2 on;`` and http2 on a TLS port other than 443, and the HSTS row called a port-80-only site
unprotected though browsers ignore that header over plain HTTP.
"""
import pytest

from reveal.adapters.nginx.adapter import (_FLEET_CHECK_DEFS, _audit_site_content, _build_fleet_matrix,
                                           _extract_includes)

pytestmark = pytest.mark.component

EVERY_DIRECTIVE = """
    server_tokens off;
    add_header Strict-Transport-Security "max-age=1";
    add_header X-Content-Type-Options nosniff;
    add_header X-Frame-Options DENY;
    add_header X-XSS-Protection 1;
    limit_req zone=a;
    http2 on;
"""


def _tls(body, listen='443 ssl'):
    return f'server {{\n    listen {listen};\n{body}\n}}\n'


def test_a_commented_out_directive_is_not_set():
    commented = '\n'.join(f'# {line}' if line.strip() else line for line in EVERY_DIRECTIVE.split('\n'))
    checks = _audit_site_content(_tls(commented + '\n    # listen 443 ssl http2;'))
    assert set(checks) == {row[0] for row in _FLEET_CHECK_DEFS}
    assert not any(checks.values()), checks


def test_control_the_same_directives_uncommented_are_set():
    checks = _audit_site_content(_tls(EVERY_DIRECTIVE))
    assert all(checks.values()), checks


def test_a_hash_inside_a_quoted_value_is_not_a_comment():
    assert _audit_site_content(_tls('    set $a "#"; server_tokens off;'))['server_tokens'] is True


def test_a_commented_out_include_is_not_an_include():
    assert _extract_includes('# include snippets/old.conf;\ninclude snippets/ssl.conf;') == ['snippets/ssl.conf']


@pytest.mark.parametrize('listen,body,expected', [
    ('443 ssl http2', '', True),
    ('443 http2 ssl', '', True),
    ('9443 ssl http2', '', True),
    ('[::]:443 ssl http2', '', True),
    ('443 ssl', 'http2 on;', True),
    ('443 ssl', 'http2 off;', False),
    ('443 ssl', '', False),
    ('80 http2', '', None),
])
def test_http2_is_read_from_the_listener_or_the_directive(listen, body, expected):
    assert _audit_site_content(_tls(body, listen))['http2'] is expected


def test_hsts_applies_to_tls_sites_only():
    assert _audit_site_content('server { listen 80; }')['hsts'] is None
    assert _audit_site_content('server { listen 8443 ssl; }')['hsts'] is False


def test_consolidation_is_judged_on_the_sites_the_row_applies_to():
    """One of two TLS sites has HSTS and eight port-80 redirects cannot: that is half, not a tenth."""
    sites = [_tls('add_header Strict-Transport-Security x;'), _tls('')] + ['server { listen 80; }'] * 8
    records = [{'file': f'{n}.conf', 'domains': [], 'checks': _audit_site_content(text)}
               for n, text in enumerate(sites)]
    row = next(r for r in _build_fleet_matrix(records, len(records), {'hsts': False}) if r['id'] == 'hsts')
    assert (row['sites_with'], row['sites_without'], row['sites_not_applicable']) == (1, 1, 8)
    assert row['consolidation_opportunity'] is True


def test_no_applicable_site_is_no_consolidation_opportunity():
    records = [{'file': 'a.conf', 'domains': [], 'checks': _audit_site_content('server { listen 80; }')}]
    row = next(r for r in _build_fleet_matrix(records, 1, {'hsts': False}) if r['id'] == 'hsts')
    assert row['consolidation_opportunity'] is False
