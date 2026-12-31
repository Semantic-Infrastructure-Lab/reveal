"""A password in the address a command is asked about is printed by no command, scheme, format or log (BACK-3276, BACK-3249).

The password is planted in the request itself, so the expected answer needs no knowledge of any view: it may be in
nothing the run writes. Every registered scheme is asked, so a new adapter is covered when it registers.
"""
import io
import json
import socket
import subprocess
import sys
from argparse import Namespace

import pytest

from conftest import _run_reveal_direct
import reveal.adapters  # noqa: F401 -- registers every scheme
from reveal.adapters.base import list_supported_schemes
from reveal.cli.invocation import COMMANDS
from reveal.main import main
from reveal.utils.json_utils import write_also_json, write_text_artifact
from reveal.utils.request_masking import masked, note_request, request_masking
from reveal.utils.secrets import redact_secrets
from reveal.utils.shown_names import MessageStream

pytestmark = [pytest.mark.conformance, pytest.mark.expects_refusal]

PASSWORD = 'Zq7canary9Qz'
WORD = 'opensesame'  # nothing about it says password, so only where it stands can
HOST = 'db.invalid:1/x'
FORMS = [[], ['--format', 'json'], ['--check'], ['--check', '--format', 'json'], ['--format', 'json', '--provenance']]


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    def refuse(*args, **kwargs):
        raise ConnectionRefusedError('offline in this test')
    for name in ('connect', 'connect_ex', 'sendto'):
        monkeypatch.setattr(socket.socket, name, refuse)
    monkeypatch.setattr(socket, 'getaddrinfo', refuse)
    monkeypatch.setenv('REVEAL_NO_UPDATE_CHECK', '1')
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def run(capsys, monkeypatch):
    def answer(*words, stdin=''):
        monkeypatch.setattr(sys, 'stdin', io.StringIO(stdin))
        try:
            main(['reveal', *words])
        except SystemExit:
            pass
        done = capsys.readouterr()
        assert (done.out + done.err).strip(), words  # it said something, so a leak had somewhere to show
        return done.out + done.err
    return answer


@pytest.fixture
def health_child_in_process(monkeypatch):
    """``health`` asks its target in a child reveal. Here the child's command line is run in this process, 600 times without
    600 interpreters; ``test_the_child_that_health_starts_prints_no_piece_of_the_address`` starts the real one."""
    start = subprocess.run

    def ask(command, **options):
        if command[1:4] != ['-P', '-m', 'reveal']:
            return start(command, **options)
        done = _run_reveal_direct(*command[4:])
        return subprocess.CompletedProcess(command, done.returncode, done.stdout, done.stderr)
    monkeypatch.setattr(subprocess, 'run', ask)


@pytest.mark.parametrize('scheme', sorted(list_supported_schemes()))
def test_no_scheme_prints_the_password_of_its_target(run, scheme):
    target = f'{scheme}://bob:{PASSWORD}@{HOST}'
    forms = [form for form in FORMS if scheme != 'reveal' or '--check' not in form]  # that one checks all of reveal
    assert [form for form in forms if PASSWORD in run(target, *form)] == []
    assert [form for form in FORMS[:2] if PASSWORD in run('--stdin', *form, stdin=target + '\n')] == []


# How an address can hold a password. A parser that splits it at another place than the user meant prints a piece.
SHAPES = {
    'host only': 'bob:{}@h.invalid', 'path': 'bob:{}@h.invalid/x', 'port': 'bob:{}@h.invalid:1', 'query': 'bob:{}@h.invalid?x=1',
    'no user': ':{}@h.invalid', 'slash after': 'bob:{}/x@h.invalid', 'slash before': 'bob:x/{}@h.invalid',
    '@ before': 'bob:p@{}@h.invalid', '@ after': 'bob:{}@p@h.invalid', 'two @': 'bob:p@q@{}@h.invalid', '@ in the user': 'bob@corp:{}@h.invalid',
    'escaped @ before': 'bob:x%40{}@h.invalid', 'colon before': 'bob:x:{}@h.invalid', 'question mark before': 'bob:x?{}@h.invalid',
    'hash before': 'bob:x#{}@h.invalid', 'another address inside': 'nginx://bob:{}@h.invalid',
}


@pytest.mark.parametrize('shape', SHAPES)
@pytest.mark.parametrize('scheme', sorted(list_supported_schemes()))
def test_no_scheme_prints_a_piece_of_an_address_that_holds_the_password(run, health_child_in_process, scheme, shape):
    leaks = []
    for secret in (PASSWORD, WORD):
        target = f'{scheme}://{SHAPES[shape].format(secret)}'
        for words in ([target], [target, '--format', 'json'], ['health', target]):
            if secret.lower() in run(*words).lower():
                leaks.append(words)
    assert leaks == []


@pytest.fixture
def children(monkeypatch):
    """Every child reveal this process starts: what it wrote itself, before the parent read, dropped or masked any of it."""
    start, wrote = subprocess.run, []

    def ask(command, **options):
        done = start(command, **options)
        if command[1:4] == ['-P', '-m', 'reveal']:
            wrote.append(done.stdout + done.stderr)
        return done
    monkeypatch.setattr(subprocess, 'run', ask)
    return wrote


REACH_A_CHILD = [shape for shape, address in SHAPES.items() if '?' not in address]  # a query string is refused before one starts


@pytest.mark.parametrize('scheme, shape', [
    (scheme, REACH_A_CHILD[at % len(REACH_A_CHILD)]) for at, scheme in enumerate(sorted(list_supported_schemes()))])
def test_the_child_that_health_starts_prints_no_piece_of_the_address(run, children, scheme, shape):
    """The real process, for one shape of each scheme: its start, its streams and its log lines are not this process's."""
    leaks = []
    for secret in (PASSWORD, WORD):
        children.clear()
        text = run('health', f'{scheme}://{SHAPES[shape].format(secret)}')
        assert len(children) == (0 if 'request was removed' in text else 1), text  # a code scheme is refused before a child starts
        leaks += [where for where, said in (('parent', text), *(('child', wrote) for wrote in children))
                  if secret.lower() in said.lower()]
    assert leaks == []


@pytest.mark.parametrize('shape', SHAPES)
def test_a_configuration_view_masks_every_shape(shape):
    """The config views and the logs have no request to go by: the address in the text is all they see."""
    shown = redact_secrets(f'psql "postgres://{SHAPES[shape].format(PASSWORD)}" -c visible')
    assert PASSWORD not in shown and shown.endswith('" -c visible') and '@h.invalid' in shown


@pytest.mark.parametrize('text', [
    'https://example.com/a@b', 'https://example.com:8443/x', 'git@github.com:org/repo.git', 'ssh://git@github.com:22/org/x@v1',
    'see http://h:80/x and mail a@example.com', 'mysql://db.invalid/x', 'git://C:/work/file.py@HEAD',
])
def test_an_address_without_a_password_is_printed_as_it_is(text):
    assert redact_secrets(text) == text


@pytest.mark.parametrize('password', ['status', '1234567', 'a'])
def test_a_password_that_is_a_common_word_or_number_does_not_garble_the_answer(run, password):
    """Keys and numbers of the document are not the password, though they are spelled like it."""
    answer, plain = (json.JSONDecoder().raw_decode(run(target, '--format', 'json'))[0]
                     for target in (f'json://bob:{password}@db.invalid', 'json://db.invalid'))
    assert set(answer) == set(plain) and f'bob:{password}@' not in json.dumps(answer)
    with request_masking([f'mysql://bob:{password}@db']):
        assert masked('{"status": 1234567, "a": "data@example.com"}') == '{"status": 1234567, "a": "data@example.com"}'


@pytest.mark.parametrize('noun', sorted(COMMANDS))
def test_no_command_prints_the_password_of_its_target(run, noun):
    target = f'mysql://bob:{PASSWORD}@{HOST}'
    assert [form for form in FORMS[:2] if PASSWORD in run(noun, target, *form)] == []


@pytest.mark.parametrize('target', [
    f'mysql://bob:{PASSWORD}/x@db.invalid', f'mysql://bob:{PASSWORD}?x@db.invalid', f'mysql://bob:{PASSWORD}#x@db.invalid',
    f'mysql://:{PASSWORD}@db.invalid', f'mysql:/bob:{PASSWORD}@db.invalid', f'nosuch://bob:{PASSWORD}@db.invalid',
    f'mysql://bob:%5B{PASSWORD}@db.invalid', f'mysql://bob:"{PASSWORD}é@db.invalid',
])
def test_a_password_that_breaks_the_address_is_not_printed(run, target):
    assert PASSWORD not in run(target) + run(target, '--format', 'json')


@pytest.mark.parametrize('words, stdin, config', [
    (['TARGET'], '', ''), (['--stdin'], 'TARGET\n', ''), (['--all'], '', 'health:\n  targets: [TARGET]\n'),
])
@pytest.mark.parametrize('form', [[], ['--format', 'json']])
def test_health_names_its_target_without_the_password(run, tmp_path, words, stdin, config, form):
    def fill(text):
        return text.replace('TARGET', f'mysql://bob:{PASSWORD}@db.invalid')
    if config:
        (tmp_path / '.reveal.yaml').write_text(fill(config), encoding='utf-8')
    text = run('health', *map(fill, words), *form, stdin=fill(stdin))
    assert PASSWORD not in text and 'mysql://bob:***@db.invalid' in text


def test_a_file_asked_for_beside_the_answer_is_masked_too(tmp_path):
    source = f'mysql://bob:{PASSWORD}@db.invalid'
    with request_masking([source]):
        write_also_json({'source': source}, Namespace(also_json=str(tmp_path / 'answer.json')))
        write_text_artifact(tmp_path / 'answer.txt', source)
    for name in ('answer.json', 'answer.txt'):
        text = (tmp_path / name).read_text(encoding='utf-8')
        assert 'bob:***@db.invalid' in text and PASSWORD not in text


def test_the_perf_log_and_the_mcp_access_log_hold_no_password(run, tmp_path, monkeypatch):
    log = tmp_path / 'perf.jsonl'
    monkeypatch.setattr('reveal.main.PERF_LOG_PATH', log)
    run(f'mysql://bob:{PASSWORD}@db.invalid', '--perf')
    assert json.loads(log.read_text(encoding='utf-8'))['argv'][0] == 'mysql://bob:***@db.invalid'

    server = pytest.importorskip('reveal.mcp_server')
    access = tmp_path / 'access.jsonl'
    monkeypatch.setattr(server, '_MCP_ACCESS_LOG_PATH', access)
    monkeypatch.setattr(server, '_MCP_ACCESS_LOG_ENABLED', True)
    server._log_mcp_access('reveal_health', {'target': f'mysql://bob:{PASSWORD}@db.invalid'})
    assert json.loads(access.read_text(encoding='utf-8'))['args'] == {'target': 'mysql://bob:***@db.invalid'}


def _mcp_tools():
    """Every tool the server offers, with its parameters."""
    try:
        import reveal.mcp_server as server
    except ImportError:
        return {}
    return {tool.name: tool.parameters['properties'] for tool in server.mcp._tool_manager.list_tools()}


@pytest.mark.parametrize('tool', sorted(_mcp_tools()))
def test_no_mcp_tool_prints_the_password_of_an_argument(tool, caplog):
    """Each argument of each tool the server registers holds the address in turn, by a direct call and by the server."""
    import asyncio

    import reveal.mcp_server as server
    texts = {name: spec for name, spec in _mcp_tools()[tool].items() if spec.get('type') in ('string', 'array')}
    needed = {'path': '.', 'target': '.', 'element': 'x', 'pattern': 'x', 'args': ['.']}
    assert texts
    for scheme in ('mysql', 'ast', 'ssl', 'nosuch'):
        target = f'{scheme}://bob:{PASSWORD}@db.invalid'
        for name, spec in texts.items():
            call = {**{key: value for key, value in needed.items() if key in texts}, name: [target] if spec['type'] == 'array' else target}
            answers = []
            for ask in (lambda: getattr(server, tool)(**call), lambda: asyncio.run(server.mcp.call_tool(tool, call))):
                try:
                    answers.append(str(ask()))
                except Exception as error:  # the server raises a tool's failure
                    answers.append(f'{error!r} {error.__cause__!r}')
            assert all(answers) and [answer for answer in answers if PASSWORD in answer] == [], (tool, name)
    assert PASSWORD not in caplog.text


def test_what_the_request_did_not_spell_is_printed_as_it_is(run, tmp_path):
    (tmp_path / 'notes.py').write_text(f"URL = 'mysql://ann:{PASSWORD}@db'\n", encoding='utf-8')
    assert PASSWORD in run('notes.py', '--grep', 'URL')


def test_the_streams_are_the_callers_again_after_the_run():
    before = sys.stdout, sys.stderr
    with request_masking([f'mysql://bob:{PASSWORD}@db']):
        assert masked(f'bob:{PASSWORD}') == 'bob:***'
        assert sys.stdout is not before[0]
    assert (sys.stdout, sys.stderr) == before and masked(PASSWORD) == PASSWORD
    with request_masking(['src', '--limit', '3']):  # stderr quotes a hostile file name in every run (BACK-3315)
        assert sys.stdout is before[0] and isinstance(sys.stderr, MessageStream)
    assert (sys.stdout, sys.stderr) == before
    with request_masking((), late=True):
        note_request(f'mysql://bob:{PASSWORD}@db')
        assert masked(f'"bob:{PASSWORD}@db"') == '"bob:***@db"'
    assert masked(f'bob:{PASSWORD}') == f'bob:{PASSWORD}'
