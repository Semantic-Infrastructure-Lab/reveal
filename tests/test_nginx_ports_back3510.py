"""An nginx server's ``port`` is the number of its first ``listen`` and ``ports`` the number of each (BACK-3510, BACK-3543 point 13).

``port`` was a sentence (``443 (SSL)``) made from the last ``listen`` read, a socket's path when that was one, and ``80`` for 8080.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.cli

CASES = {
    'one': ('listen 80;', 80, [80], False),
    'the first of two': ('listen 443 ssl;\n    listen 80;', 443, [443, 80], True),
    'the first of two, plain first': ('listen 80;\n    listen 443 ssl;', 80, [80, 443], True),
    'a port that starts with 80': ('listen 8080;', 8080, [8080], False),
    'a port that starts with 443': ('listen 4430;', 4430, [4430], True),
    'ssl on another port': ('listen 8443 ssl;', 8443, [8443], True),
    'an address': ('listen 127.0.0.1:8080 default_server;', 8080, [8080], False),
    'ipv6': ('listen 443 ssl;\n    listen [::]:443 ssl;', 443, [443, 443], True),
    'an address without a port is on 80': ('listen 127.0.0.1;', 80, [80], False),
    'a socket is left out': ('listen unix:/run/a.sock;\n    listen 81;', 81, [81], False),
    'only a socket': ('listen unix:/run/a.sock;', None, [], False),
    'a template variable': ('listen ${PORT};', None, [], False),
    'none': ('root /srv/a;', None, [], False),
    'a comment is no listen': ('# listen 81;\n    listen 80; # listen 82;', 80, [80], False),
    'two on one line': ('listen 80; listen 81;', 80, [80, 81], False),
    'after a location': ('location / {\n        return 200;\n    }\n    listen 81;', 81, [81], False),
    'far down the block': ('# note\n' * 40 + '    listen 81;', 81, [81], False),
}


def write(tmp_path, body):
    path = tmp_path / 'nginx.conf'
    path.write_text(f'http {{\n  server {{\n    server_name a.example.com;\n    {body}\n  }}\n  server {{\n    server_name b.example.com;\n'
                    '    listen 9090;\n  }\n}\n', encoding='utf-8', newline='\n')
    return path


def servers(path):
    result = run(path.as_posix(), '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)['structure']['servers']


@pytest.mark.parametrize('case', CASES)
def test_port_is_the_first_number_and_ports_every_one(tmp_path, case):
    body, port, ports, _ = CASES[case]
    first, second = servers(write(tmp_path, body))
    assert (first['port'], first.get('ports')) == (port, ports)
    assert (second['port'], second.get('ports')) == (9090, [9090])


@pytest.mark.parametrize('case', [case for case in CASES if case != 'far down the block'])
def test_is_ssl_is_what_it_was(tmp_path, case):
    body, _, _, is_ssl = CASES[case]
    assert servers(write(tmp_path, body))[0]['is_ssl'] is is_ssl


def test_a_server_on_one_line(tmp_path):
    path = tmp_path / 'nginx.conf'
    path.write_text('http {\n  server { listen 82; server_name a.example.com; }\n  server { listen 83; }\n}\n', encoding='utf-8')
    assert [(row['port'], row.get('ports')) for row in servers(path)] == [(82, [82]), (83, [83])]


@pytest.mark.parametrize('case, label', [
    ('one', '[80]'), ('the first of two', '[443 (SSL)]'), ('ssl on another port', '[8443]'), ('an address', '[127.0.0.1:8080]'), ('only a socket', '[unix:/run/a.sock]'),
    ('none', '[unknown]'),
])
def test_text_keeps_its_form(tmp_path, case, label):
    path = write(tmp_path, CASES[case][0])
    assert f'a.example.com {label}' in run(path.as_posix()).stdout
    assert f'{path.as_posix()}:2:a.example.com {label}' in run(path.as_posix(), '--format', 'grep').stdout.splitlines()
