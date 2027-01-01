"""A ``.conf`` is nginx's when nginx's own blocks are in it, wherever their ``{`` stands.

The detector asked for one of seven strings (``server {``, ``listen ``, ...), so a main config of ``events {}`` and
``http`` was read as an INI file: an empty outline, and ``--global-audit`` refused it as no nginx config.
"""
import json
import time

import pytest

from conftest import _run_reveal_direct as run
from reveal.registry import get_analyzer
from reveal.utils.nginx_conf import conf_blocks

NGINX = {
    'http on two lines': 'events {}\nhttp\n{\n  server_tokens off;\n  gzip on;\n}\n',
    'http with includes': 'user www;\nhttp {\n  include conf.d/*.conf;\n}\n',
    'http after a statement': 'worker_processes 2; http { gzip on; }\n',
    'events alone': 'events { worker_connections 1024; }\n',
    'a missing ;': 'http {\n  gzip on\n}\n',
    'empty blocks': 'events\n{\n}\nhttp\n{\n  # nothing yet\n}\n',
    'server on two lines': 'server\n{\n  root /srv/a;\n}\n',
    'stream': 'stream {\n  include stream.d/*.conf;\n}\n',
    'mail': 'mail {\n  server_name mail.example.com;\n}\n',
    'map': 'map $http_upgrade $connection_upgrade {\n  default upgrade;\n  "" close;\n}\n',
    'map of a string': 'map "$host:$uri" $target\n{\n  default 1;\n}\n',
    'geo': 'geo $blocked {\n  default 0;\n  10.0.0.0/8 1;\n}\n',
    'split_clients': 'split_clients "${remote_addr}a" $variant {\n  50% .one;\n  * "";\n}\n',
    'types': 'types {\n  text/html html;\n}\n',
    'a regex location': 'location ~ \\.php$ {\n  fastcgi_pass php;\n}\n',
    'a named location': 'location @app\n{\n  return 404;\n}\n',
    'a commented header': '# main config\nhttp # the site\n{\n  gzip on;\n}\n',
}

NOT_NGINX = {
    'ini': '[http]\nport = 80\n[events]\nsize = 3\n',
    'ini with ; comments': '; http settings\n[http]\n; the { opens nothing\nport = 80\n',
    'ini with a brace value': '[log]\nhttp = {date; level}\nmap = {a; b}\nlocation = {a; b}\n',
    'ini that names a block in a value': '[help]\ntext = write http { gzip on; }\n',
    'ini with a commented block': '[a]\n# http { gzip on; }\nb = 1\n',
    'properties': 'http.port=80\nevents.size=3\n',
    'hocon': 'http {\n  port = 8080\n}\nevents {\n  size = 3\n}\n',
    'named.conf': 'server 10.0.0.1 {\n  keys { k; };\n};\noptions {\n  directory "/var/named";\n};\n',
    'nftables': 'table inet filter {\n  map ports {\n    type inet_service : verdict;\n  }\n}\n',
    'logrotate': '/var/log/http {\n  daily\n}\n',
}

# The words the detector once looked for anywhere in the text, in files that are not nginx's
WORDS_ALONE = {
    'php-fpm': '[www]\n; the address to listen on\n;\nlisten = 127.0.0.1:9000\n;\nuser = www\n',
    'postgresql': "# what to listen on\nlisten_addresses = '*'\nport = 5432\n",
    'a package mirror list': '[general]\nupstream = noble\nbase = upstream mirror\n',
    'a certificate key': '[tls]\nssl_certificate = /etc/a.pem\n',
    'a brace value': '[log]\nupstream = {a; b}\n',
    'a comment': '[a]\n# server { listen 80; location / { proxy_pass http://b; } }\nb = 1\n',
}
# A file nginx includes may have no block
DIRECTIVES_ALONE = {
    'listen': 'listen 443 ssl;\n',
    'listen and a tab': 'listen\t443 ssl;\n',
    'ssl': '# shared\nssl_certificate /etc/a.pem;\nssl_certificate_key /etc/a.key;\n',
    'proxy': 'proxy_set_header Host $host; proxy_pass http://app;\n',
}


def _write(folder, name, text):
    path = folder / name
    path.write_text(text, encoding='utf-8', newline='\n')
    return path


@pytest.mark.parametrize('name', ['site.conf', 'nginx.conf'])
@pytest.mark.parametrize('case', NGINX)
def test_a_conf_with_nginx_blocks_is_nginx(tmp_path, case, name):
    assert get_analyzer(str(_write(tmp_path, name, NGINX[case]))).__name__ == 'NginxAnalyzer'


@pytest.mark.parametrize('case', NOT_NGINX)
def test_control_another_conf_is_not(tmp_path, case):
    assert get_analyzer(str(_write(tmp_path, 'app.conf', NOT_NGINX[case]))).__name__ == 'IniAnalyzer'


@pytest.mark.parametrize('case', WORDS_ALONE)
def test_a_word_of_nginx_does_not_make_an_ini_file_nginx(tmp_path, case):
    assert get_analyzer(str(_write(tmp_path, 'app.conf', WORDS_ALONE[case]))).__name__ == 'IniAnalyzer'


@pytest.mark.parametrize('case', DIRECTIVES_ALONE)
def test_a_file_of_nginx_directives_is_nginx(tmp_path, case):
    assert get_analyzer(str(_write(tmp_path, 'tls.conf', DIRECTIVES_ALONE[case]))).__name__ == 'NginxAnalyzer'


@pytest.mark.cli
def test_the_audit_answers_on_a_main_config_with_no_server(tmp_path):
    result = run(_write(tmp_path, 'nginx.conf', NGINX['http on two lines']).as_posix(), '--global-audit', '--format', 'json')
    assert result.returncode == 1, result.stderr
    assert {row['id'] for row in json.loads(result.stdout)['findings'] if row['present']} == {'server_tokens', 'gzip'}


# What nginx does not read says nothing, however long it is: the detector's window is over what it does read
SAMPLE = '# server {\n#     listen 80;\n#     location / { proxy_pass http://old; }\n# }\n'
SITE = 'server {\n  listen 443 ssl;\n  server_name real.test;\n}\n'
LONG_HEADERS = {
    'comments': SAMPLE * 100,
    'indented comments': '    # a note on this site\n\t# and one more\n' * 200,
    'blank lines': '\n' * 6000,
    'blank lines of spaces': ('  ' * 40 + '\n') * 100,
    'comments and blank lines': '# a note\n\n' * 1000,
    'comments after the first directive': 'user www;\n' + SAMPLE * 100,
    'very many comments': SAMPLE * 2500,
}


@pytest.mark.parametrize('case', LONG_HEADERS)
def test_a_long_comment_header_does_not_hide_the_server(tmp_path, case):
    assert len(LONG_HEADERS[case]) > 4096
    assert get_analyzer(str(_write(tmp_path, 'site.conf', LONG_HEADERS[case] + SITE))).__name__ == 'NginxAnalyzer'


@pytest.mark.parametrize('case', LONG_HEADERS)
def test_control_a_long_comment_header_does_not_make_an_ini_file_nginx(tmp_path, case):
    header = LONG_HEADERS[case].replace('user www;', 'user = www')
    assert get_analyzer(str(_write(tmp_path, 'app.conf', header + NOT_NGINX['ini']))).__name__ == 'IniAnalyzer'


@pytest.mark.parametrize('before, analyzer', [(3900, 'NginxAnalyzer'), (4200, 'IniAnalyzer')])
def test_the_window_is_4_kb_of_what_nginx_reads(tmp_path, before, analyzer):
    """Directives that are not nginx's alone, then a server: within 4 KB it is seen, past it the file is not read on."""
    directives = ('env A=1;\n' * 600)[:before - before % 9]
    assert get_analyzer(str(_write(tmp_path, 'main.conf', directives + SITE))).__name__ == analyzer


@pytest.mark.cli
def test_a_site_under_a_long_comment_header_has_its_outline_and_domains(tmp_path):
    path = _write(tmp_path, 'site.conf', LONG_HEADERS['comments'] + SITE).as_posix()
    outline = json.loads(run(path, '--format', 'json').stdout)
    assert outline['analyzer']['language'] == 'nginx'
    assert [(row['name'], row['line']) for row in outline['structure']['servers']] == [('real.test', 401)]
    domains = run(path, '--extract', 'domains')
    assert (domains.returncode, domains.stdout.splitlines()) == (0, ['ssl://real.test'])


def test_a_long_word_costs_no_more_than_its_length():
    """A key or a certificate in a value: the search for a Lua block started again at each of its letters."""
    started = time.process_time()
    assert [block.name for block in conf_blocks('A' * 60_000 + ';\nserver { listen 80; }\n')] == ['server']
    assert time.process_time() - started < 2  # 6 s before, some ms now


def test_control_a_lua_block_is_still_found():
    found, = conf_blocks('content_by_lua_block { local s = "}" }\n')
    assert (found.name, found.body) == ('content_by_lua_block', ' local s = "}" ')
