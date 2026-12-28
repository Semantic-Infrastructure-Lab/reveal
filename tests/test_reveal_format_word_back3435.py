"""BACK-3435: a ``REVEAL_FORMAT`` that is no format fails the request, once, on every route.

Before: the note was printed at every parser build (3 or 4 times on a file read), it offered the removed ``typed``, and
the command answered in text with exit 0, so a script that expects JSON read text. ``REVEAL_FORMAT=typed`` was taken and
then refused as a retired ``--format``.
"""

import json
import os

import pytest

from conftest import _run_reveal_direct

ROUTES = [
    ['a.py'], ['a.py', 'load'], ['a.py', 'load', '--view', 'boundary'], ['.'], ['.', '--grep', 'load'],
    ['check', 'a.py'], ['check', '.'], ['ast', '.'], ['imports', '.'], ['calls', '.', '--callers', 'load'],
    ['metrics', '.'], ['overview', '.'], ['json://c.json'], ['env://PATH'], ['help://quick'], ['reveal://config'],
    ['@list.txt'],
]
NOT_A_FORMAT = ['bogus', 'typed', 'JSON', 'dot']


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith('REVEAL_') and name != 'REVEAL_MAX_WORKERS':
            monkeypatch.delenv(name)
    monkeypatch.setenv('REVEAL_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('REVEAL_DISK_CACHE', '0')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    root = tmp_path / 'proj'
    root.mkdir()
    (root / 'a.py').write_text('def load(a):\n    return a\n\n\ndef use():\n    return load(1)\n', encoding='utf-8')
    (root / 'c.json').write_text('{"a": 1}\n', encoding='utf-8')
    (root / 'list.txt').write_text('a.py\nc.json\n', encoding='utf-8')
    monkeypatch.chdir(root)
    return root


@pytest.mark.parametrize('argv', ROUTES, ids=' '.join)
@pytest.mark.parametrize('word', NOT_A_FORMAT)
def test_a_word_that_is_no_format_fails_once(monkeypatch, argv, word):
    monkeypatch.setenv('REVEAL_FORMAT', word)
    run = _run_reveal_direct(*argv)
    assert (run.returncode, run.stdout) == (2, ''), run.stderr
    assert run.stderr == f"error: REVEAL_FORMAT={word!r} is not one of text, json, grep; fix or unset REVEAL_FORMAT\n"


@pytest.mark.parametrize('argv', ROUTES, ids=' '.join)
@pytest.mark.parametrize('typed', [['--format', 'json'], ['--format=json'], ['--output', 'json']], ids=' '.join)
def test_a_typed_format_means_the_variable_is_not_read(monkeypatch, argv, typed):
    plain = _run_reveal_direct(*argv, *typed)
    monkeypatch.setenv('REVEAL_FORMAT', 'bogus')
    run = _run_reveal_direct(*argv, *typed)
    assert run.returncode == plain.returncode
    assert 'REVEAL_FORMAT' not in run.stderr
    if argv != ['reveal://config']:  # it lists the variables that are set
        assert json.loads(run.stdout).keys() == json.loads(plain.stdout).keys()


@pytest.mark.parametrize('word', ['json', 'text', 'grep', ''])
def test_a_format_is_the_default(monkeypatch, word):
    """Control."""
    monkeypatch.setenv('REVEAL_FORMAT', word)
    by_variable = _run_reveal_direct('a.py')
    monkeypatch.delenv('REVEAL_FORMAT')
    typed = _run_reveal_direct('a.py', *(['--format', word] if word else []))
    assert (by_variable.returncode, by_variable.stderr) == (0, '')
    drop = lambda text: [line for line in text.splitlines() if '"command"' not in line]  # noqa: E731
    assert drop(by_variable.stdout) == drop(typed.stdout)


def test_a_format_the_command_does_not_render_keeps_its_note(monkeypatch):
    """Control: grep is a format; a command without it says so and answers in text."""
    monkeypatch.setenv('REVEAL_FORMAT', 'grep')
    run = _run_reveal_direct('overview', '.')
    assert run.returncode == 0
    assert run.stderr.count('REVEAL_FORMAT=grep is not supported by') == 1


def test_a_request_that_is_wrong_itself_says_only_that(monkeypatch):
    monkeypatch.setenv('REVEAL_FORMAT', 'bogus')
    run = _run_reveal_direct('a.py', '--no-such-flag')
    assert run.returncode == 2
    assert '--no-such-flag' in run.stderr and 'REVEAL_FORMAT=' not in run.stderr


@pytest.mark.parametrize('argv', [['--help'], ['--version'], ['check', '--help']], ids=' '.join)
def test_help_and_version_read_no_format(monkeypatch, argv):
    monkeypatch.setenv('REVEAL_FORMAT', 'bogus')
    run = _run_reveal_direct(*argv)
    assert run.returncode == 0 and 'REVEAL_FORMAT=' not in run.stderr


def test_reveal_run_refuses_it_too(monkeypatch):
    server = pytest.importorskip('reveal.mcp_server')
    monkeypatch.setenv('REVEAL_FORMAT', 'bogus')
    result = server.reveal_run(['a.py'])
    text = getattr(result, 'content', result)
    text = text if isinstance(text, str) else text[0].text
    assert text.count('REVEAL_FORMAT=') == 1 and 'load' not in text
    assert 'load' in str(server.reveal_structure('a.py'))  # pins text, so the variable is not read


def test_the_config_loader_does_not_claim_it(monkeypatch):
    """The variable is the option's default; no setting of the merged config comes from it."""
    monkeypatch.setenv('REVEAL_FORMAT', 'json')
    monkeypatch.setenv('REVEAL_C901_THRESHOLD', '20')
    sources = json.loads(_run_reveal_direct('reveal://config').stdout)['sources']
    assert sources['env_vars'] == {'REVEAL_C901_THRESHOLD': '20'}
    assert sources['other_env_vars']['REVEAL_FORMAT'] == 'json'
