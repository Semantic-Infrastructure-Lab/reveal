"""A password in the address a command is asked about is printed by no command, scheme, format or log (BACK-3276, BACK-3249).

The password is planted in the request itself, so the expected answer needs no knowledge of any view: it may be in
nothing the run writes. Every registered scheme is asked, so a new adapter is covered when it registers.
"""
import io
import json
import socket
import sys
from argparse import Namespace

import pytest

import reveal.adapters  # noqa: F401 -- registers every scheme
from reveal.adapters.base import list_supported_schemes
from reveal.cli.invocation import COMMANDS
from reveal.main import main
from reveal.utils.json_utils import write_also_json, write_text_artifact
from reveal.utils.request_masking import masked, note_request, request_masking

pytestmark = [pytest.mark.conformance, pytest.mark.expects_refusal]

PASSWORD = 'Zq7canary9Qz'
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


@pytest.mark.parametrize('scheme', sorted(list_supported_schemes()))
def test_no_scheme_prints_the_password_of_its_target(run, scheme):
    target = f'{scheme}://bob:{PASSWORD}@{HOST}'
    forms = [form for form in FORMS if scheme != 'reveal' or '--check' not in form]  # that one checks all of reveal
    assert [form for form in forms if PASSWORD in run(target, *form)] == []
    assert [form for form in FORMS[:2] if PASSWORD in run('--stdin', *form, stdin=target + '\n')] == []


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


def test_an_mcp_answer_holds_no_password():
    server = pytest.importorskip('reveal.mcp_server')
    for words in ([f'mysql://bob:{PASSWORD}@db.invalid'], [f'ast://bob:{PASSWORD}@db.invalid']):
        answer = str(server._run_command(words))
        assert answer and PASSWORD not in answer


def test_what_the_request_did_not_spell_is_printed_as_it_is(run, tmp_path):
    (tmp_path / 'notes.py').write_text(f"URL = 'mysql://ann:{PASSWORD}@db'\n", encoding='utf-8')
    assert PASSWORD in run('notes.py', '--grep', 'URL')


def test_the_streams_are_the_callers_again_after_the_run():
    before = sys.stdout, sys.stderr
    with request_masking([f'mysql://bob:{PASSWORD}@db']):
        assert masked(f'bob:{PASSWORD}') == 'bob:***'
        assert sys.stdout is not before[0]
    assert (sys.stdout, sys.stderr) == before and masked(PASSWORD) == PASSWORD
    with request_masking(['src', '--limit', '3']):
        assert (sys.stdout, sys.stderr) == before
    with request_masking((), late=True):
        note_request(f'mysql://bob:{PASSWORD}@db')
        assert masked(f'"bob:{PASSWORD}@db"') == '"bob:***@db"'
    assert masked(f'bob:{PASSWORD}') == f'bob:{PASSWORD}'
