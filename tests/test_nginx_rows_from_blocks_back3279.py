"""The rows of an nginx outline are its blocks, wherever their braces and newlines stand (BACK-3279).

They came from a loop over lines: a block whose ``{`` was on the next line had no row and its locations were credited to the server
before it, and of a block written on one line what it holds was lost; exit 0, no warning.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.cli

KINDS = ('servers', 'locations', 'upstreams', 'maps')
FIRST = '  server {\n    listen 81;\n    server_name a.example;\n    location /a {\n      root /srv/a;\n    }\n  }\n'
A = [('a.example', 2, 8)]
IN_A = ('/a', 5, 7, 'a.example', 'static: /srv/a')
CASES = {
    'the usual form': (
        '  server {\n    listen 82;\n    server_name b.example;\n    location /b {\n      proxy_pass http://b;\n    }\n  }\n',
        {'servers': A + [('b.example', 9, 15)], 'locations': [IN_A, ('/b', 12, 14, 'b.example', 'http://b')]}),
    'a brace on the next line': (
        '  server\n  {\n    listen 82;\n    server_name b.example;\n    location /b\n    {\n      proxy_pass\n        http://b;\n    }\n  }\n',
        {'servers': A + [('b.example', 9, 18)], 'locations': [IN_A, ('/b', 13, 17, 'b.example', 'http://b')]}),
    'a server on one line': (
        '  server { listen 82; server_name b.example; location /b { root /srv/b; } location /c { root /srv/c; } }\n',
        {'servers': A + [('b.example', 9, 9)],
         'locations': [IN_A, ('/b', 9, 9, 'b.example', 'static: /srv/b'), ('/c', 9, 9, 'b.example', 'static: /srv/c')]}),
    'two servers on one line': (
        '  server { listen 82; server_name b.example; } server { listen 83; server_name c.example; location /c { return 200; } }\n',
        {'servers': A + [('b.example', 9, 9), ('c.example', 9, 9)], 'locations': [IN_A, ('/c', 9, 9, 'c.example', None)]}),
    'a server that opens where another closes': (
        '  server {\n    server_name b.example;\n  } server {\n    server_name c.example;\n    location /c {\n      root /srv/c;\n    }\n  }\n',
        {'servers': A + [('b.example', 9, 11), ('c.example', 11, 16)], 'locations': [IN_A, ('/c', 13, 15, 'c.example', 'static: /srv/c')]}),
    'a location in a location': (
        '  server {\n    server_name b.example;\n    location /b {\n      location ~\n        \\.php$ {\n        root /srv/p;\n      }\n    }\n  }\n',
        {'servers': A + [('b.example', 9, 17)],
         'locations': [IN_A, ('/b', 11, 16, 'b.example', None), ('~ \\.php$', 12, 15, 'b.example', 'static: /srv/p')]}),
    'a map over two lines': ('  map $a\n      $b {\n    default 1;\n  }\n  map "$a $c" $d { default 2; }\n',
                             {'servers': A, 'locations': [IN_A], 'maps': [('$a → $b', 9, 12), ('"$a $c" → $d', 13, 13)]}),
}
UPSTREAMS = {
    'the usual form': ('  upstream back {\n    server 10.0.0.1:80 weight=2;\n    server 10.0.0.2:80;\n    keepalive 8;\n  }\n', (9, 13)),
    'on one line': ('  upstream back { server 10.0.0.1:80 weight=2; server 10.0.0.2:80; keepalive 8; }\n', (9, 9)),
    'a brace and a value on the next line': (
        '  upstream back\n  {\n    server\n      10.0.0.1:80\n      weight=2; server 10.0.0.2:80; # server 10.0.0.3:80;\n    keepalive 8;\n  }\n', (9, 15)),
}


@pytest.fixture
def answer(tmp_path):
    def ask(text, *argv):
        path = tmp_path / 'nginx.conf'
        path.write_text('http {\n' + FIRST + text + '}\n', encoding='utf-8', newline='\n')
        result = run(path.as_posix(), *argv)
        assert result.returncode == 0, result.stderr
        return result.stdout
    return ask


def structure_of(answer, text):
    document = json.loads(answer(text, '--format', 'json'))
    assert document['meta']['warnings'] == []
    return document['structure']


@pytest.mark.parametrize('case', CASES)
def test_each_block_has_its_row_and_its_server(answer, case):
    text, expected = CASES[case]
    structure = structure_of(answer, text)
    found = {kind: [(row['name'], row['line'], row['line_end']) + ((row['server'], row.get('target')) if kind == 'locations' else ())
                    for row in structure.get(kind, [])] for kind in KINDS}
    assert found == {**dict.fromkeys(KINDS, []), **expected}


@pytest.mark.parametrize('case', UPSTREAMS)
def test_an_upstream_lists_its_own_servers(answer, case):
    text, (first, last) = UPSTREAMS[case]
    row, = structure_of(answer, text)['upstreams']
    assert (row['name'], row['line'], row['line_end']) == ('back', first, last)
    assert row['servers'] == [{'address': '10.0.0.1:80', 'params': 'weight=2'}, {'address': '10.0.0.2:80'}]
    assert row['settings'] == {'keepalive': '8'}


def test_a_server_picked_by_name_has_its_own_locations(answer):
    text, _ = CASES['a brace on the next line']
    for name, paths in (('a.example', ['/a']), ('b.example', ['/b'])):
        structure = json.loads(answer(text, '--server-name', name, '--format', 'json'))['structure']
        assert [row['name'] for row in structure['locations']] == paths


@pytest.mark.parametrize('name, first, last', [('b.example', 9, 18), ('/b', 13, 17), ('server:2', 9, 18), ('location:2', 13, 17)])
def test_a_block_is_read_by_the_name_or_number_of_its_row(answer, name, first, last):
    document = json.loads(answer(CASES['a brace on the next line'][0], name, '--format', 'json'))
    assert (document['line_start'], document['line_end']) == (first, last)


def test_a_path_over_two_lines_is_read_by_the_name_its_row_has(answer):
    document = json.loads(answer(CASES['a location in a location'][0], '~ \\.php$', '--format', 'json'))
    assert (document['line_start'], document['line_end']) == (12, 15)


def test_control_what_opens_no_block_has_no_row(answer):
    structure = structure_of(answer, '  # server { server_name b.example; location /b { root /b; } }\n  log_format x "server { location /c { } }";\n')
    assert [[row['name'] for row in structure.get(kind, [])] for kind in KINDS] == [['a.example'], ['/a'], [], []]


@pytest.mark.parametrize('above', ['include mime.types;', 'include mime.types', 'user www;\ninclude mime.types'], ids=['control', 'first', 'second'])
def test_a_missing_semicolon_above_a_block_does_not_cost_its_row(tmp_path, above):
    """nginx refuses the file; the reader sees a server, as a person does, and not a block named ``include``."""
    path = tmp_path / 'nginx.conf'
    path.write_text(above + '\nserver {\n  listen 81;\n  server_name a.example;\n}\n', encoding='utf-8', newline='\n')
    structure = json.loads(run(path.as_posix(), '--format', 'json').stdout)['structure']
    first = above.count('\n') + 2
    assert [(row['name'], row['line'], row['line_end'], row['port']) for row in structure['servers']] == [('a.example', first, first + 3, 81)]
