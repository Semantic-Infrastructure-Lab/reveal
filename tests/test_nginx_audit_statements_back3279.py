"""``--global-audit`` reads directives as nginx does: a ``;`` ends one, a newline does not (BACK-3279).

It matched each check at the start of a line, and took ``http`` for a block only with its ``{`` on the same line, so a directive that
was set was reported missing, exit 1.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.cli

NAMES = {'server_tokens', 'hsts', 'xcto', 'xfo', 'ssl_protocols', 'resolver', 'limit_req_zone', 'client_max_body_size', 'gzip', 'worker_processes'}
SERVER = '  server {\n    listen 80;\n  }\n'
CASES = {
    'one on a line': ('http {\n  server_tokens off;\n  gzip on;\n' + SERVER + '}\n', {'server_tokens', 'gzip'}),
    'two on a line': ('http {\n  server_tokens off; gzip on;\n' + SERVER + '}\n', {'server_tokens', 'gzip'}),
    'the value on the next line': ('http {\n  ssl_protocols\n      TLSv1.3;\n  add_header\n      X-Frame-Options DENY;\n' + SERVER + '}\n',
                                   {'ssl_protocols', 'xfo'}),
    'a comment inside a directive': ('http {\n  gzip # compress\n    on;\n}\n', {'gzip'}),
    'the brace on the next line': ('http\n{\n  server_tokens off;\n  gzip on;\n' + SERVER + '}\n', {'server_tokens', 'gzip'}),
    'the block on one line': ('worker_processes 1; http { server_tokens off; gzip on; server { listen 80; } }\n',
                              {'worker_processes', 'server_tokens', 'gzip'}),
    'after a block on its line': ('events { } worker_processes\n  2;\nhttp {\n  map $a $b { default 1; } resolver 1.1.1.1;\n}\n',
                                  {'worker_processes', 'resolver'}),
    'a quoted name, a header in another case': ('http {\n  add_header "x-frame-options" DENY;\n}\n', {'xfo'}),
    'a brace in a quoted value': ('http {\n  log_format a "}";\n  gzip on;\n}\n', {'gzip'}),
}
NOT_SET = {
    'the other value': 'http {\n  server_tokens on; gzip off;\n}\n',
    'inside a server': 'http {\n  server { server_tokens off; gzip on; add_header X-Frame-Options DENY; }\n}\n',
    'inside a server, its brace on the next line': 'http\n{\n  server\n  {\n    server_tokens off;\n    gzip on;\n  }\n}\n',
    'a comment': 'http {\n  # server_tokens off; gzip on;\n  sendfile on; # gzip on;\n}\n',
    'the text of a string': 'http {\n  log_format a "x; gzip on; y";\n}\n',
    'the other context': 'server_tokens off; gzip on;\nhttp {\n  worker_processes 1;\n}\n',
    'no http block': 'events { }\n',
}


def present(tmp_path, text):
    path = tmp_path / 'nginx.conf'
    path.write_text(f'{text}# listen 80\n', encoding='utf-8', newline='\n')  # a word that says a .conf is nginx's
    result = run(path.as_posix(), '--global-audit', '--format', 'json')
    assert result.returncode == 1, result.stderr
    document = json.loads(result.stdout)
    assert document['meta']['warnings'] == []
    assert {row['id'] for row in document['findings']} == NAMES
    return {row['id'] for row in document['findings'] if row['present']}


@pytest.mark.parametrize('case', CASES)
def test_a_directive_that_is_set_is_present(tmp_path, case):
    text, expected = CASES[case]
    assert present(tmp_path, text) == expected


@pytest.mark.parametrize('case', NOT_SET)
def test_control_a_directive_that_is_not_set_there_is_missing(tmp_path, case):
    assert present(tmp_path, NOT_SET[case]) == set()
