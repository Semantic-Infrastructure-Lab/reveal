"""``check`` and ``health`` answer a usage error with the invalid-request document under ``--format json``, as
every other route does (BACK-2808; COMMAND_MODEL "Transports"). They printed argparse's usage and nothing on
stdout, so a caller parsing JSON got an empty document."""
import json

import pytest

from conftest import _run_reveal_direct


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    return tmp_path


@pytest.mark.parametrize('command', ['check', 'health'])
@pytest.mark.parametrize('words, said', [
    (['--bogus'], '--bogus'),
    (['--fail-on', 'zzz'], 'zzz'),
    (['--lim'], '--lim'),
], ids=['unknown-flag', 'bad-value', 'abbreviation'])
@pytest.mark.parametrize('spelling', [['--format', 'json'], ['--output', 'json']], ids=['format', 'output'])
def test_a_usage_error_is_the_invalid_request_document(project, command, words, said, spelling):
    run = _run_reveal_direct(command, str(project), *words, *spelling)
    assert run.returncode == 2, run.stderr
    document = json.loads(run.stdout)
    assert document['type'] == command
    assert document['meta']['errors'][0]['code'] == 'invalid_request'
    assert said in document['error'] and document['error'] in run.stderr


def test_a_bad_severity_is_the_document(project):
    run = _run_reveal_direct('check', str(project), '--severity', 'zzz', '--format', 'json')
    assert run.returncode == 2
    assert 'zzz' in json.loads(run.stdout)['error']


@pytest.mark.parametrize('command', ['check', 'health'])
def test_text_mode_has_no_stdout(project, command):
    """Negative control: without a JSON request nothing goes to stdout; the refusal is the shared sentence (BACK-3004)."""
    run = _run_reveal_direct(command, str(project), '--bogus')
    assert run.returncode == 2 and run.stdout == ''
    assert "unsupported control '--bogus'" in run.stderr


@pytest.mark.parametrize('config, code, cause', [
    ('ignore: 5\n', 2, 'invalid_request'),
    ('a: [\n', 3, 'analysis'),
], ids=['unusable-value', 'unreadable'])
def test_a_config_failure_is_a_document_with_the_exit_it_has_in_text(project, config, code, cause):
    (project / '.reveal.yaml').write_text(config, encoding='utf-8')
    text = _run_reveal_direct('check', str(project))
    run = _run_reveal_direct('check', str(project), '--format', 'json')
    assert run.returncode == text.returncode == code, run.stderr
    document = json.loads(run.stdout)
    assert document['type'] == 'check' and '.reveal.yaml' in document['error']
    assert document['meta']['errors'][0]['code'].startswith(cause)


@pytest.mark.parametrize('spelling', [['--format', 'json'], ['--output', 'json']], ids=['format', 'output'])
def test_an_undeclared_scheme_is_an_invalid_request_document(spelling):
    """BACK-2808: an undeclared URI scheme under --format json emits an invalid_request document, exit 2."""
    run = _run_reveal_direct('bogus://x', *spelling)
    assert run.returncode == 2, run.stderr
    document = json.loads(run.stdout)
    assert document['type'] == 'invalid_request'
    assert document['meta']['errors'][0]['code'] == 'invalid_request'
    assert 'Unsupported URI scheme: bogus://' in document['error']
    assert 'Unsupported URI scheme: bogus://' in run.stderr


def test_an_undeclared_scheme_in_text_mode_keeps_stderr_only():
    """Negative control: without a JSON request nothing goes to stdout."""
    run = _run_reveal_direct('bogus://x')
    assert run.returncode == 2 and run.stdout == ''
    assert 'Unsupported URI scheme: bogus://' in run.stderr
