"""BACK-3079, BACK-3080: every N rule sees the servers the shared nginx parser sees, at any nesting,
and they agree on what a TLS listener is."""
import importlib
import re
from pathlib import Path

import pytest

import reveal.rules.infrastructure as infrastructure
from reveal.rules.infrastructure import nginx_directive_line, nginx_server_blocks, nginx_server_name

RULES = ['N002', 'N003', 'N004', 'N007', 'N008', 'N009', 'N010', 'N011', 'N012']
# Every shape that hid a server from a one-level regex, with the same directives at server level.
INNER = {
    'flat': '',
    'if in location': 'location / { if ($a) { return 301 /x; } }',
    'three deep': 'location / { location /a { if ($b) { return 403; } } }',
    'quoted brace': 'location ~ "^/(a|b){2}$" { return 200 "}"; }',
    'commented brace': 'location / {\n # }\n return 200; }',
}


def run(code, content, path='/nonexistent/site.conf'):
    rule = getattr(importlib.import_module(f'reveal.rules.infrastructure.{code}'), code)()
    return rule.check(str(path), None, content)


def server(inner='', listen='443 ssl', name='deep.example.com'):
    return f'server {{\n    listen {listen};\n    server_name {name};\n    {inner}\n}}\n'


@pytest.mark.parametrize('inner', INNER.values(), ids=INNER)
@pytest.mark.parametrize('code,line', [('N002', 2), ('N008', 2), ('N009', 1), ('N011', 2), ('N012', 1)])
def test_a_nested_block_does_not_hide_its_server(code, line, inner):
    assert [d.line for d in run(code, server(inner))] == [line]


@pytest.mark.parametrize('inner', INNER.values(), ids=INNER)
def test_n007_n010_and_n004_see_it_too(inner, tmp_path):
    cert = tmp_path / 'bad.pem'
    cert.write_text('not a cert', encoding='utf-8')
    rule = importlib.import_module('reveal.rules.infrastructure.N007').N007()
    seen = []
    rule._check_ocsp_url = lambda path: seen.append(path) or 'missing'
    found = rule.check('/x/site.conf', None, server(f'ssl_stapling on;\n ssl_certificate /c.pem;\n {inner}'))
    assert (seen, [d.line for d in found]) == (['/c.pem'], [4])

    (tmp_path / 'snip.conf').write_text('add_header X-XSS-Protection "1";\n', encoding='utf-8')
    assert len(run('N010', server(f'include snip.conf;\n {inner}'), tmp_path / 'site.conf')) == 1

    acme = 'location /.well-known/acme-challenge/ { root %s; }\n'
    both = server(acme % '/a' + inner, name='a.com') + server(acme % '/b' + inner, name='b.com')
    assert len(run('N004', both)) == 1


def test_a_commented_out_server_is_not_one():
    text = ''.join('# ' + line + '\n' for line in server().splitlines())
    assert {code: run(code, text) for code in RULES} == {code: [] for code in RULES}


@pytest.mark.parametrize('code', ['N002', 'N004', 'N008', 'N010', 'N011', 'N012'])
def test_an_empty_server_name_does_not_crash(code, tmp_path):
    (tmp_path / 'snip.conf').write_text('add_header X-XSS-Protection "1";\n', encoding='utf-8')
    run(code, server('include snip.conf;', name=' '), tmp_path / 'site.conf')


@pytest.mark.parametrize('modifier', ['', '= ', '^~ ', '~ '])
def test_n004_reads_every_acme_location_spelling(modifier):
    one = 'location ' + modifier + '/.well-known/acme-challenge/ {{ root {}; }}'
    assert len(run('N004', server(one.format('/a'), name='a.com') + server(one.format('/b'), name='b.com'))) == 1


# listen arguments -> (N002 calls it TLS, N008 calls it HTTPS, N011 wants http2)
LISTEN = {
    '443 ssl': (1, 1, 1), '443 ssl http2': (1, 1, 0), '443 http2 ssl': (1, 1, 0),
    '443 ssl reuseport http2': (1, 1, 0), '443 ssl reuseport': (1, 1, 1), '443': (1, 1, 0),
    '10.0.0.1:443 ssl': (1, 1, 1), '[::]:443 ssl': (1, 1, 1), '*:443 ssl': (1, 1, 1),
    '8443 ssl': (1, 1, 1), '443 quic reuseport': (1, 1, 0),
    '8443': (0, 0, 0), '80': (0, 0, 0), '10.0.0.1:8443': (0, 0, 0), '[::1]': (0, 0, 0),
    'unix:/run/ssl443.sock': (0, 0, 0), '80 default_server': (0, 0, 0),
}


@pytest.mark.parametrize('listen', LISTEN)
def test_one_rule_for_a_tls_listener(listen):
    assert tuple(len(run(c, server(listen=listen))) for c in ('N002', 'N008', 'N011')) == LISTEN[listen]


def test_the_reported_listen_line_is_the_tls_one():
    text = 'server {\n  listen 80;\n  listen 443 ssl;\n}\n'
    assert [run(c, text)[0].line for c in ('N002', 'N008', 'N011')] == [3, 3, 3]


def test_n003_reads_a_deeply_nested_proxy_and_inherits_headers():
    headers = 'proxy_set_header X-Real-IP $a; proxy_set_header X-Forwarded-For $b;'
    deep = 'location / {\n if ($a) { set $x 1; }\n location /api {\n  if ($b) { set $c 1; }\n  proxy_pass http://b;\n }\n}'
    found = run('N003', server(deep))
    assert [(d.line, "'/api'" in d.message) for d in found] == [(8, True)]
    assert run('N003', server(deep.replace('location / {', 'location / {' + headers))) == []
    # nginx drops every inherited header once a location sets one of its own.
    own = deep.replace('location / {', 'location / {' + headers).replace('proxy_pass', 'proxy_set_header Host $h; proxy_pass')
    assert len(run('N003', server(own))) == 1
    # A sibling's headers do not cover it.
    sibling = 'location / { location /a { ' + headers + ' proxy_pass http://a; } location /b { proxy_pass http://b; } }'
    assert ["'/b'" in d.message for d in run('N003', server(sibling))] == [True]


def test_n005_fallback_reads_a_real_http_block():
    text = 'http {\n send_timeout 1s;\n server { location / { return 200; } }\n}\n'
    assert run('N005', text)


def test_no_rule_defines_its_own_block_regex():
    """The shared parser is the one owner of what a block is: a private brace regex is how eight copies drifted."""
    folder = Path(infrastructure.__file__).parent
    offenders = [p.name for p in sorted(folder.glob('N*.py'))
                 if re.search(r'''r['"][^'"\n]*\\\{''', p.read_text(encoding='utf-8'))]
    assert offenders == []


def test_shared_block_readers():
    split, bare = nginx_server_blocks('# server { a; }\nserver\n{\n  server_name a.com b.com;\n  root /x;\n}\nserver { }\n')
    assert (split.line, split.body_line, bare.line) == (2, 3, 7)
    assert (nginx_server_name(split), nginx_server_name(bare)) == ('a.com', None)
    assert (nginx_directive_line(split, 'root'), nginx_directive_line(split, 'listen')) == (5, 2)
    # A name set inside a nested block is not the server's own.
    nested, = nginx_server_blocks('server { location / { server_name x; } }')
    assert nginx_server_name(nested) is None
