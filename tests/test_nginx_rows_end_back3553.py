"""Every row of an nginx outline says where its block ends, so a ``--grep`` hit inside has its element and a read is whole (BACK-3553).

``servers``, ``locations`` and ``upstreams`` rows had no ``line_end``; a ``maps`` row had ``line_start`` for ``line`` and its first line as
its last. A hit in any of them had no element, and ``server:1`` read one line.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.cli

CONF = '''worker_processes auto;
http {
    map $http_upgrade $connection_upgrade {
        default upgrade;
        ''      close;
    }
    upstream backend {
        server 127.0.0.1:8000;
        keepalive 8;
    }
    server {
        server_name a.example.com;
        location / {
            proxy_pass http://backend;
        }
        location /one { root /srv/one; }
        location ~ "^/q{2}$" {
            if ($x) { return 403; }
            add_header X "}";  # }
            root /srv/q;
        }
        location /lua {
            content_by_lua_block {
                ngx.say("}")
            }
        }
        root /srv/a;
    }
    server { listen 82; server_name c.example.com; }
}
'''
ROWS = {
    'maps': [('$http_upgrade → $connection_upgrade', 3, 6)],
    'upstreams': [('backend', 7, 10)],
    'servers': [('a.example.com', 11, 28), ('c.example.com', 29, 29)],
    'locations': [('/', 13, 15), ('/one', 16, 16), ('~ "^/q{2}$"', 17, 21), ('/lua', 22, 26)],
}


def write(tmp_path, text):
    path = tmp_path / 'nginx.conf'
    path.write_text(text, encoding='utf-8', newline='\n')
    return path.as_posix()


def answer(*argv):
    result = run(*argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def rows(structure, category):
    return [(row['name'], row.get('line'), row.get('line_end')) for row in structure[category]]


@pytest.mark.parametrize('category', ROWS)
def test_a_row_says_its_first_and_its_last_line(tmp_path, category):
    structure = answer(write(tmp_path, CONF))['structure']
    assert rows(structure, category) == ROWS[category]
    assert not any('line_start' in row for row in structure[category])


@pytest.mark.parametrize('text, servers, locations', [
    ('server {\n  server_name a.example.com;\n  location / {\n    root /srv/a;\n\n', [('a.example.com', 1, 4)], [('/', 3, 4)]),
    ('server {\n  server_name a.example.com;\n  location / {\n    root /srv/a;\n  }\n}\n}\nserver {\n  server_name b.example.com;\n}\n',
     [('a.example.com', 1, 6), ('b.example.com', 8, 10)], [('/', 3, 5)]),
], ids=['never closed: to the end of the text', 'closed once too often'])
def test_a_config_that_does_not_balance(tmp_path, text, servers, locations):
    document = answer(write(tmp_path, text))
    assert 'unbalanced_braces' in [warning['code'] for warning in document['meta']['warnings']]
    assert (rows(document['structure'], 'servers'), rows(document['structure'], 'locations')) == (servers, locations)


def test_a_hit_is_under_the_innermost_block(tmp_path):
    document = answer(write(tmp_path, CONF), '--grep', 'auto|upgrade;|keepalive|proxy_pass|/srv/|ngx|listen')
    assert [(group['name'], group['kind'], group['lines']) for group in document['groups']] == [
        (None, None, [1]), ('$http_upgrade → $connection_upgrade', 'map', [4]), ('backend', 'upstream', [9]), ('a.example.com', 'server', [27]),
        ('/', 'location', [14]), ('/one', 'location', [16]), ('~ "^/q{2}$"', 'location', [20]), ('/lua', 'location', [24]),
        ('c.example.com', 'server', [29])]
    assert document['elements_matched'] == 8


@pytest.mark.parametrize('element, first, last', [
    ('server:1', 11, 28), ('a.example.com', 11, 28), ('c.example.com', 29, 29), ('location:3', 17, 21), ('upstream:1', 7, 10), ('/one', 16, 16),
    ('$http_upgrade → $connection_upgrade', 3, 6),
])
def test_a_read_of_a_row_is_the_whole_block(tmp_path, element, first, last):
    document = answer(write(tmp_path, CONF), element)
    assert (document['line_start'], document['line_end']) == (first, last)
    assert document['content'].split('\n') == CONF.split('\n')[first - 1:last]


@pytest.mark.parametrize('text, element, first, last', [
    ('location /static {\n    root /srv/a;\n}\nlocation / {\n    return 200;\n}\n', '/', 4, 6),
    ('server {\n    location /a { return 200; } location /b {\n        return 201;\n    }\n}\n', '/b', 2, 4),
], ids=['no server around it', 'the second on its line'])
def test_a_location_the_outline_does_not_list_is_still_read_by_its_path(tmp_path, text, element, first, last):
    document = answer(write(tmp_path, text), element)
    assert (document['line_start'], document['line_end']) == (first, last)
