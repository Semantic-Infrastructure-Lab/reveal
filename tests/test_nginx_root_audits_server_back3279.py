"""``--check-acl`` and ``--extract acme-roots`` name the server a root is in, as the outline does (BACK-3279).

Both followed the braces line by line too: a root in a server whose ``{`` is on the next line was listed under the server before it, and a
root outside every server under the last one.
"""
import pytest

from conftest import _run_reveal_direct as run
from reveal.analyzers import nginx

pytestmark = pytest.mark.cli

A = 'server {\n  listen 80;\n  server_name a.example;\n  root /srv/a;\n}\n'
B = 'server\n{\n  server_name b.example;\n  root /srv/b;\n  location %s/.well-known/acme-challenge/\n  {\n    %s\n  }\n}\n'


@pytest.fixture
def rows(tmp_path, monkeypatch):
    """The lines of the text answer that name a folder."""
    monkeypatch.setattr(nginx, '_check_nobody_access', lambda root: {'status': 'ok', 'message': ''})

    def ask(text, *argv):
        path = tmp_path / 'nginx.conf'
        path.write_text(text, encoding='utf-8', newline='\n')
        result = run(path.as_posix(), *argv)
        assert result.returncode == 0, result.stderr
        return [line.split() for line in result.stdout.splitlines() if '/srv/' in line]
    return ask


@pytest.mark.parametrize('text, expected', [
    (A, [('/srv/a', 'a.example')]),
    (A + B % ('', 'root /srv/acme;'), [('/srv/a', 'a.example'), ('/srv/b', 'b.example'), ('/srv/acme', 'b.example')]),
    (A + 'server { server_name b.example; root /srv/b; location / { root\n /srv/c; } }\n',
     [('/srv/a', 'a.example'), ('/srv/b', 'b.example'), ('/srv/c', 'b.example')]),
    ('http {\n' + A + 'root /srv/h;\n}\n', [('/srv/a', 'a.example'), ('/srv/h', 'unknown')]),
], ids=['control', 'its brace on the next line', 'on one line', 'outside every server'])
def test_a_root_is_listed_under_its_server(rows, text, expected):
    assert [(row[0], row[1].strip('()')) for row in rows(text, '--check-acl')] == expected


@pytest.mark.parametrize('text, expected', [
    ('server {\n  listen 80;\n  server_name a.example;\n  location /.well-known/acme-challenge/ {\n    root /srv/acme;\n  }\n}\n', ('a.example', '/srv/acme')),
    (A + B % ('', 'alias "/srv/acme";'), ('b.example', '/srv/acme')),
    (A + B % ('^~ ', 'root /srv/acme;'), ('b.example', '/srv/acme')),
    (A + B % ('= ', 'return 200;'), ('b.example', '/srv/b')),
], ids=['control', 'its brace on the next line', 'a prefix match that stops the search', "the server's own root"])
def test_a_challenge_is_listed_under_its_server(rows, text, expected):
    assert [(row[0], row[1]) for row in rows(text, '--extract', 'acme-roots')] == [expected]
