"""Every view that promises to mask secrets masks the same ones (BACK-3144).

The expected answer comes from what is planted, never from Reveal: each secret holds its own canary, and no
view may print one. Each section also holds a harmless value that must be printed, so a view that leaves
the section out does not pass as one that masks it: ``claude config`` once did.
"""
import functools
import json
import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.conformance


def canary(case):
    """A secret unlike any known token format, so only its name or its place can give it away."""
    return 'Zq7' + case.encode().hex() + 'Qz'


# Named values: planted in the environment and in each configuration file.
BY_NAME = [
    'API_KEY', 'API_KEYS', 'KEYS', 'AUTH_TOKEN', 'DB_PASS', 'PGPASSWORD', 'MYSQL_PWD', 'PASSPHRASE', 'SSH_PRIVATE',
    'SENTRY_DSN', 'DATABASE_URL', 'DB_CONNECTION_STRING', 'PG_CONNSTR', 'SESSION_COOKIE', 'SLACK_WEBHOOK_URL',
]
BY_VALUE = {
    'PLAIN_URL': 'postgres://user:{}@host/db',
    'PLAIN_JDBC': 'jdbc:mysql://user:{}@host/db',
    'PLAIN_NO_USER': 'redis://:{}@host:6379/0',
    'PLAIN_SLASH': 'postgres://user:{}/x@host/db',
    'PLAIN_ADO': 'Server=x;User Id=u;Password={};',
    'PLAIN_QUERY': 'postgres://user@host/db?password={}',
    'PLAIN_OPTS': '-Xmx1g -Ddb.password={}',
}
NAMED = {**{name: canary(name) for name in BY_NAME},
         **{name: text.format(canary(name)) for name, text in BY_VALUE.items()}}

# How a secret sits in an MCP server entry or a hook, with no variable name of its own.
SHAPES = {
    'flag, then value': ['--token', '{}'],
    'flag=value': ['--api-key={}'],
    'header argument': ['--header', 'Authorization: Bearer {}'],
    'key header argument': ['-H', 'X-Api-Key: {}'],
    'docker -e': ['-e', 'GITHUB_TOKEN={}'],
    'flag in a command': 'tool --password {} run',
    'flag=value in a command': 'tool --token={} run',
    'assignment in a command': 'DB_PASS={} tool',
    'quoted header in a command': 'curl -H "Authorization: Bearer {}" https://example.com',
    'basic header in a command': "curl -H 'Authorization: Basic {}' https://example.com",
    'url parameter': 'https://example.com/mcp?api_key={}&page=2',
}


def _planted(case, shape):
    return [part.format(canary(case)) for part in shape] if isinstance(shape, list) else shape.format(canary(case))


SHAPED = {case: _planted(case, shape) for case, shape in SHAPES.items()}
LISTED = [canary('list under a secret name')]
IN_FILES = [*NAMED, *SHAPED, 'list under a secret name']

HARMLESS = {
    'EDITOR': 'vim-visible', 'PLAIN_SITE': 'https://example.com/visible?page=2', 'NOTE': 'password rotation is monthly',
}
HARMLESS_ARGS = ['-y', '@scope/server-visible', '--port=8123', 'author=visible', '--root', '/srv/visible']


def _server():
    return {'env': {**NAMED, **HARMLESS}, 'args': HARMLESS_ARGS, 'api_keys': LISTED,
            **{f'shape{i}': value for i, value in enumerate(SHAPED.values())}}


def _toml(table):
    """The planted server as TOML; its strings and lists are spelled the same in JSON."""
    lines = ['[mcp_servers.s]'] + [f'{k} = {json.dumps(v)}' for k, v in table.items() if k != 'env']
    return '\n'.join([*lines, '[mcp_servers.s.env]', *(f'{k} = {json.dumps(v)}' for k, v in table['env'].items())])


VIEWS = {
    'env': (['env'], list(NAMED), [*HARMLESS.values()]),
    'claude settings': (['claude', 'settings'], IN_FILES, [*HARMLESS.values(), *HARMLESS_ARGS]),
    'claude settings --key': (['claude', 'settings', '--key', 'mcpServers'], IN_FILES, [*HARMLESS.values(), *HARMLESS_ARGS]),
    'claude config --key': (['claude', 'config', '--key', 'mcpServers'], IN_FILES, [*HARMLESS.values(), *HARMLESS_ARGS]),
    'codex config': (['codex', 'config'], IN_FILES, [*HARMLESS.values(), *HARMLESS_ARGS]),
    'codex config --key': (['codex', 'config', '--key', 'mcp_servers.s'], IN_FILES, [*HARMLESS.values(), *HARMLESS_ARGS]),
}


@pytest.fixture(scope='module')
def answer(tmp_path_factory):
    home = tmp_path_factory.mktemp('home')
    claude, codex = home / '.claude', home / '.codex'
    claude.mkdir()
    codex.mkdir()
    document = json.dumps({'mcpServers': {'s': _server()}})
    (claude / 'settings.json').write_text(document, encoding='utf-8')
    (home / '.claude.json').write_text(document, encoding='utf-8')
    (codex / 'config.toml').write_text(_toml(_server()), encoding='utf-8')
    env = {**os.environ, 'REVEAL_CLAUDE_HOME': str(claude), 'REVEAL_CLAUDE_JSON': str(home / '.claude.json'),
           'REVEAL_CODEX_HOME': str(codex)}

    @functools.lru_cache(maxsize=None)
    def run(view, form):
        planted = {**NAMED, **HARMLESS} if view == 'env' else {}
        done = subprocess.run([sys.executable, '-m', 'reveal', *VIEWS[view][0], '--format', form],
                              capture_output=True, text=True, encoding='utf-8', env={**env, **planted}, timeout=120)
        assert done.returncode == 0, done.stderr
        return done.stdout + done.stderr
    return run


def leaked(text, cases):
    return [case for case in cases if canary(case) in text]


@pytest.mark.parametrize('form', ['text', 'json'])
@pytest.mark.parametrize('view', VIEWS)
def test_no_planted_secret_is_printed(answer, view, form):
    assert leaked(answer(view, form), VIEWS[view][1]) == []


@pytest.mark.parametrize('form', ['text', 'json'])
@pytest.mark.parametrize('view', VIEWS)
def test_the_section_holding_the_secrets_is_printed(answer, view, form):
    text = answer(view, form)
    assert [value for value in VIEWS[view][2] if value not in text] == []


def test_the_check_sees_every_secret_in_an_unmasked_file():
    """The broken control: with no masking at all, every planted case is reported."""
    assert leaked(json.dumps(_server()), IN_FILES) == IN_FILES
    assert leaked(_toml(_server()), IN_FILES) == IN_FILES
