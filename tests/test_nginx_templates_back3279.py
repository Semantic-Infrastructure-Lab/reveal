"""The braces of a template in an nginx config open no block (BACK-3279).

``{{ name }}`` was a block in a block, so the row of ``upstream {{ name }} {`` was called ``{`` and held nothing; ``{% endif # note %}`` was
a brace that never closes, so what followed it was in no server and ``check`` called the file broken. A line of ``[% IF x %]`` or ``> if x
then`` was the start of the directive below it.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.cli

BODY = '''worker_processes 2;
http {{
  {open}
  gzip on;
  {close}
  ssl_protocols {value};
  {open}
  upstream {value} {{
    server {value}.internal:80 weight=2;
  }}
  {close}
  map $host {value} {{
    default 1;
  }}
  {open}
  server {{
    {open}
    listen 8443 ssl;
    {close}
    server_name {value}.example b.example;
    {open}
    location /{value} {{
      proxy_pass http://{value};
    }}
    {close}
  }}
  {close}
}}
'''
DIALECTS = {  # a tag that opens a condition, one that closes it, a value
    'none': ('', '', 'v1'),
    'Jinja': ('{% if x == "a" %}', '{% endif %}', '{{ v1 }}'),
    'Jinja, a note in the tag': ('{%- if x # the first -%}', '{% endif # x %}', '{{v1}}'),
    'Jinja, a comment': ('{# if x { #}', '{# ; #}', 'v1'),
    'Template Toolkit': ('[% IF x %]', '[% END %]', '[%v1%]'),
    'Template Toolkit, text after the tag': ('[%- IF x -%]', '[%- END -%] tcp_nodelay on;', '[% v.1 %]'),
    'Kong': ('> if x then', '> end', '${{v1}}'),
}


def write(tmp_path, text):
    path = tmp_path / 'nginx.conf'
    path.write_text(text, encoding='utf-8', newline='\n')
    return path.as_posix()


@pytest.mark.parametrize('dialect', DIALECTS)
def test_a_template_has_the_rows_of_the_config_it_makes(tmp_path, dialect):
    opens, closes, value = DIALECTS[dialect]
    result = run(write(tmp_path, BODY.format(open=opens, close=closes, value=value)), '--format', 'json')
    assert result.returncode == 0, result.stderr
    document = json.loads(result.stdout)
    assert document['meta']['warnings'] == []
    structure = document['structure']
    assert [(row['name'], row['line'], row['line_end'], row['servers']) for row in structure['upstreams']] == [
        (value, 8, 10, [{'address': f'{value}.internal:80', 'params': 'weight=2'}])]
    assert [(row['name'], row['line'], row['line_end']) for row in structure['maps']] == [(f'$host → {value}', 12, 14)]
    assert [(row['name'], row['line'], row['line_end'], row['domains'], row['ports'], row['is_ssl']) for row in structure['servers']] == [
        (f'{value}.example', 16, 26, [f'{value}.example', 'b.example'], [8443], True)]
    assert [(row['name'], row['line'], row['line_end'], row['server'], row['target']) for row in structure['locations']] == [
        (f'/{value}', 22, 24, f'{value}.example', f'http://{value}')]


@pytest.mark.parametrize('dialect', DIALECTS)
def test_the_audit_finds_what_a_template_sets(tmp_path, dialect):
    opens, closes, value = DIALECTS[dialect]
    result = run(write(tmp_path, BODY.format(open=opens, close=closes, value=value)), '--global-audit', '--format', 'json')
    assert result.returncode == 1, result.stderr
    assert {row['id'] for row in json.loads(result.stdout)['findings'] if row['present']} == {'gzip', 'ssl_protocols', 'worker_processes'}


def test_control_a_percent_or_an_angle_in_a_value_is_no_tag(tmp_path):
    text = ('server {\n  server_name a.example;\n  log_format x "{% a" \'> b\';\n  location ~ "^/a{2}%" {\n    return 200 "{{";\n  }\n'
            '  location /b {\n    root /srv/b;\n  }\n}\n')
    structure = json.loads(run(write(tmp_path, text), '--format', 'json').stdout)['structure']
    assert [(row['name'], row['line'], row['line_end']) for row in structure['locations']] == [('~ "^/a{2}%"', 4, 6), ('/b', 7, 9)]


@pytest.mark.parametrize('line', ['gzip off;', '{{ includes }}', '{{ includes }} {{ more }}', '[% includes %]'], ids=['control', 'Jinja', 'two', 'Template Toolkit'])
def test_a_line_of_placeholders_is_not_the_start_of_the_next_directive(tmp_path, line):
    text = f'http {{\n  {line}\n  sendfile on;\n  server {{\n    {line}\n    listen 81;\n  }}\n}}\n'
    structure = json.loads(run(write(tmp_path, text), '--format', 'json').stdout)['structure']
    assert structure['directives'] == {**({'gzip': 'off'} if line == 'gzip off;' else {}), 'sendfile': 'on'}
    assert [(row['line'], row['line_end'], row['port']) for row in structure['servers']] == [(4, 7, 81)]


@pytest.mark.parametrize('dialect', DIALECTS)
def test_a_placeholder_is_no_domain_to_check(tmp_path, dialect):
    opens, closes, value = DIALECTS[dialect]
    result = run(write(tmp_path, BODY.format(open=opens, close=closes, value=value)), '--extract', 'domains')
    own = ['ssl://v1.example'] if value == 'v1' else []
    assert (result.returncode, result.stdout.splitlines()) == (0, ['ssl://b.example'] + own)


@pytest.mark.parametrize('names, printed', [
    ('a.example www.a.example', ['a.example', 'www.a.example']), ('b\u00fccher.example under_score.example', ['b\u00fccher.example', 'under_score.example']),
    ('${DOMAIN}.test real.example', ['real.example']), ('@HOST@.x real.example', ['real.example']), ('$hostname.x real.example', ['real.example']),
    (r'~^www\.x$ real.example', ['real.example']), (r'"~^a\.(b|c){2}$" real.example', ['real.example']),
    ('*.a.example www.a.* 10.0.0.1 localhost _ real.example', ['real.example']),
    ('"q.example" \'r.example\'', ['q.example', 'r.example']), ('.dot.example', ['dot.example']),
], ids=['control: two names', 'control: other letters', 'shell', 'at signs', 'variable', 'regex', 'quoted regex', 'wildcards', 'quoted', 'a domain and its own'])
def test_only_a_name_a_live_check_can_ask_for_is_printed(tmp_path, names, printed):
    """``--extract domains`` is piped into ``reveal health --stdin``."""
    path = write(tmp_path, f'server {{\n  listen 443 ssl;\n  server_name {names};\n}}\n')
    result = run(path, '--extract', 'domains')
    assert (result.returncode, result.stdout.splitlines()) == (0, [f'ssl://{name}' for name in printed])
    assert run(path, '--extract', 'domains', '--canonical-only').stdout.splitlines() == [f'ssl://{printed[0]}']


@pytest.mark.parametrize('first, second, found', [
    ('10.0.0.1:80', '10.0.0.1:80', ["Upstream 'b' shares backend 10.0.0.1:80 with 'a'"]), ('10.0.0.1:80', '10.0.0.2:80', []),
    ('10.0.0.1:{{ x.port }}', '10.0.0.1:{{ y.port }}', []), ('{{ip}}:80', '{{ip}}:80', []), ('[% ip %]:80', '[% ip %]:80', []),
], ids=['control: one address', 'control: two addresses', 'two placeholders', 'one placeholder', 'Template Toolkit'])
def test_two_upstreams_share_a_backend_only_where_the_address_is_known(tmp_path, first, second, found):
    path = write(tmp_path, f'upstream a {{\n  server {first};\n}}\nupstream b {{\n  server {second};\n}}\n')
    document = json.loads(run('check', path, '--select', 'N001', '--format', 'json').stdout)
    assert [row['message'] for row in document['files'][0]['detections']] == found
