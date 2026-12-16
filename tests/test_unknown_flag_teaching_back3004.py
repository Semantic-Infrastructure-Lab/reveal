"""``check`` and the other verbs that are no declared noun refuse an unknown flag with the shared sentence (BACK-3004).

``reveal check src/ --select B001 --against eval-noise..eval-head`` printed argparse's usage block, while every declared
noun said ``unsupported control '--against'; supported controls: ...`` (COMMAND_MODEL "Unsupported controls"). The first-call
reference (S02, review a git range) failed 0/3 on it: ``--against`` is a shared option that ``pack`` and ``overview``
spell, and check's own range flag is ``--changed RANGE``, which nothing named.
"""
import json

import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.mcp


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    return tmp_path


def _words(command, project):
    return {'check': ['check', str(project)], 'health': ['health', str(project)],
            'offline': ['offline'], 'dev': ['dev', 'inspect-config']}[command]


@pytest.mark.parametrize('command', ['check', 'health', 'offline', 'dev'])
def test_an_unknown_flag_is_the_shared_sentence_not_argparse_usage(project, command):
    run = _run_reveal_direct(*_words(command, project), '--bogus')
    assert run.returncode == 2 and run.stdout == ''
    assert f"reveal {command}: error: unsupported control '--bogus'; supported controls:" in run.stderr
    assert 'usage:' not in run.stderr and 'unrecognized arguments' not in run.stderr


def test_check_names_its_own_controls(project):
    run = _run_reveal_direct('check', str(project), '--bogus')
    controls = run.stderr.split('supported controls: ')[1].splitlines()[0]
    for flag in ('--select', '--ignore', '--changed', '--format', '--fail-on'):
        assert flag in controls
    assert '--help' not in controls


def test_check_against_names_changed_range(project):
    run = _run_reveal_direct('check', str(project), '--select', 'B001', '--against', 'main..HEAD')
    assert run.returncode == 2
    assert "unsupported control '--against'" in run.stderr
    assert '--changed RANGE' in run.stderr
    assert 'usage:' not in run.stderr


def test_a_flag_with_no_neighbour_names_no_range_flag(project):
    """Negative control: only the flag that has a neighbour is pointed at it."""
    run = _run_reveal_direct('check', str(project), '--bogus')
    assert '--changed RANGE' not in run.stderr


@pytest.mark.parametrize('command', ['check', 'health'])
@pytest.mark.parametrize('spelling', [['--format', 'json'], ['--output', 'json']], ids=['format', 'output'])
def test_json_answers_the_same_sentence(project, command, spelling):
    run = _run_reveal_direct(*_words(command, project), '--bogus', *spelling)
    assert run.returncode == 2, run.stderr
    document = json.loads(run.stdout)
    assert document['type'] == command
    assert document['error'].startswith("unsupported control '--bogus'; supported controls: ")
    assert document['meta']['errors'][0]['code'] == 'invalid_request'
    assert document['error'] in run.stderr


def test_json_check_against_names_changed_range(project):
    run = _run_reveal_direct('check', str(project), '--against', 'a..b', '--format', 'json')
    assert run.returncode == 2
    assert '--changed RANGE' in json.loads(run.stdout)['error']


@pytest.mark.parametrize('words', [['pack', '.'], ['diff', 'a.py', 'b.py'], ['overview', '.']])
def test_declared_nouns_keep_their_sentence(project, words):
    """Sibling control: the nouns that already teach print the same shape, and no range hint they have no use for."""
    run = _run_reveal_direct(*words, '--bogus')
    assert run.returncode == 2
    assert f"reveal {words[0]}: error: unsupported control '--bogus'; supported controls:" in run.stderr


def test_a_value_error_keeps_argparse(project):
    """Negative control: a bad value (not an unknown flag) is still argparse's own error."""
    run = _run_reveal_direct('check', str(project), '--fail-on', 'zzz')
    assert run.returncode == 2 and 'unsupported control' not in run.stderr


def test_agent_help_teaches_check_changed_range():
    """The screen lists --against among the shared options and shows how check takes a git range."""
    from reveal.cli.help_screen import render_agent_help
    screen = render_agent_help()
    assert '--changed RANGE' in screen
    assert len(screen.splitlines()) <= 150
