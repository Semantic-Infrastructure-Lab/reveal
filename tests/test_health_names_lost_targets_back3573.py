"""``reveal health`` says in ``meta.errors`` which target it could not check (BACK-3573).

It exited 3 with ``errors: []`` and no warning, so a reader of the envelope alone saw a complete answer.
"""
import json
from unittest.mock import patch

import pytest

from conftest import _run_reveal_direct as run
from reveal.cli.commands import health
from reveal.cli.commands.health import _LOST_VERDICTS, HEALTH_VERDICTS, HealthResult

pytestmark = pytest.mark.cli

CLEAN = 'server {\n  listen 80;\n}\n'


def answer(*argv):
    result = run('health', *argv, '--format', 'json')
    document = json.loads(result.stdout)
    return result.returncode, document['meta']['errors'], document


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'open.conf').write_text('server {\n  listen 80;\n', encoding='utf-8')
    return tmp_path


def test_a_target_that_is_not_there_has_an_entry():
    code, errors, _ = answer('nope')
    assert (code, errors) == (3, [{'code': 'analysis', 'message': 'not found: nope', 'file': 'nope'}])


def test_each_lost_target_has_its_entry_and_the_others_none():
    def check(target, args):
        return {'ssl://a.example': HealthResult(2, 'ssl: checks failed', verdict='finding'),
                'ssl://b.example': HealthResult(0, 'ssl: healthy'),
                'ssl://c.example': HealthResult(2, 'ssl: could not reach the target: refused', 'failed', verdict='unavailable'),
                'ssl://d.example': HealthResult(1, 'ssl: incomplete or warning result', 'partial')}[target]
    with patch.object(health, '_check_target', check):
        code, errors, _ = answer(*(f'ssl://{name}.example' for name in 'abcd'))
    assert (code, errors) == (3, [
        {'code': 'analysis', 'message': 'ssl://c.example: ssl: could not reach the target: refused'},
        {'code': 'analysis', 'message': 'ssl://d.example: ssl: incomplete or warning result'}])


def test_a_config_that_could_not_be_read_as_nginx_has_an_entry():
    code, [entry], document = answer('open.conf')
    assert (code, entry['code'], entry['file']) == (3, 'analysis', 'open.conf')
    assert entry['message'] == f"open.conf: {document['results'][0]['summary']}"


@pytest.mark.parametrize('option', ['--summary', '--only-failures'])
def test_the_entry_stays_when_the_rows_are_left_out(option):
    code, errors, _ = answer('nope', option)
    assert (code, [entry['file'] for entry in errors]) == (3, ['nope'])


@pytest.mark.parametrize('verdict', HEALTH_VERDICTS)
def test_an_entry_goes_with_exit_3_and_only_with_it(verdict):
    with patch.object(health, '_check_target', return_value=HealthResult(1, 'ssl: said', verdict=verdict)):
        code, errors, _ = answer('ssl://a.example')
    assert (code == 3, len(errors)) == ((True, 1) if verdict in _LOST_VERDICTS else (False, 0))


def test_control_text_says_it_once_as_before():
    result = run('health', 'nope')
    assert (result.returncode, result.stdout.count('not found'), result.stderr.count('not found')) == (3, 1, 1)
