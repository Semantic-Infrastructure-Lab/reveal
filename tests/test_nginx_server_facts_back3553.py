"""An nginx server's name, domains and certificate are read from its own block, all of it and nothing after it (BACK-3553).

They were read from the 30 lines after ``server {`` to the first line that is only ``}``, the end of a location as often as of the server:
a ``server_name`` below a location was lost, and a server on one line took the name of the next.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.cli

NEXT = 'server {\n    server_name next.example.com;\n    listen 443 ssl;\n    ssl_certificate /etc/next.pem;\n}\n'
A = ('a.example.com', ['a.example.com'], None, None)
CASES = {
    'first in the block': ('server {\n    server_name a.example.com;\n}\n', A),
    'after a location': ('server {\n    location / {\n        return 200;\n    }\n    server_name a.example.com;\n    ssl_certificate /etc/a.pem;\n    ssl_certificate_key /etc/a.key;\n}\n',
                         ('a.example.com', ['a.example.com'], '/etc/a.pem', '/etc/a.key')),
    'far down the block': ('server {\n' + '    # note\n' * 40 + '    server_name a.example.com;\n}\n', A),
    'on one line': ('server { server_name a.example.com; listen 82; }\n', A),
    'a server without a name': ('server { listen 82; }\n', ('unknown', [], None, None)),
    'names on two lines': ('server {\n    server_name a.example.com\n                b.example.com;\n}\n', ('a.example.com', ['a.example.com', 'b.example.com'], None, None)),
    'two directives': ('server {\n    server_name a.example.com;\n    server_name b.example.com;\n}\n', ('a.example.com', ['a.example.com', 'b.example.com'], None, None)),
    'a commented name': ('server {\n    # server_name old.example.com;\n    server_name a.example.com; # server_name x.example.com;\n}\n', A),
    'never closed': ('server {\n    server_name a.example.com;\n    location / {\n        root /srv/a;\n', A),
}


@pytest.mark.parametrize('case', CASES)
def test_a_server_is_described_by_its_own_block(tmp_path, case):
    text, expected = CASES[case]
    path = tmp_path / 'nginx.conf'
    path.write_text(text + NEXT, encoding='utf-8', newline='\n')
    result = run(path.as_posix(), '--format', 'json')
    assert result.returncode == 0, result.stderr
    first, second = [(row['name'], row['domains'], row['cert_path'], row['key_path']) for row in json.loads(result.stdout)['structure']['servers']]
    assert first == expected
    assert second == ('next.example.com', ['next.example.com'], '/etc/next.pem', None)
