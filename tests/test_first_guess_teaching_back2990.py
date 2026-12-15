"""BACK-2990: a first guess that is no reveal command names the command that answers, and that command runs.

`reveal callers X`, `reveal grep X DIR` and `reveal FILE FUNC --callers` failed as a missing path or as argparse's bare
"unrecognized arguments", naming nothing that works. They still exit 2 (an invalid request); the message now names the
working command, in text and in the JSON invalid-request document, and running that command as printed answers.
"""
import json
import shlex

import pytest

from conftest import _run_reveal_direct as run


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / 'pkg').mkdir()
    (tmp_path / 'pkg' / 'app.py').write_text(
        'def helper():\n    return 1\n\n\ndef main():\n    return helper()\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


GUESSES = {
    'callers-name': (['callers', 'helper'], 'reveal calls . --callers helper'),
    'callers-name-path': (['callers', 'helper', 'pkg'], 'reveal calls pkg --callers helper'),
    'usages-name': (['usages', 'helper'], 'reveal calls . --callers helper'),
    'callees-name-path': (['callees', 'main', 'pkg'], 'reveal calls pkg --callees main'),
    'grep-pattern-path': (['grep', 'helper', 'pkg'], 'reveal pkg --grep helper'),
    'search-pattern': (['search', 'helper'], 'reveal . --grep helper'),
    'file-element-callers': (['pkg/app.py', 'helper', '--callers'], 'reveal calls . --callers helper'),
    'file-callers-name': (['pkg/app.py', '--callers', 'helper'], 'reveal calls . --callers helper'),
    'file-callees-equals': (['pkg/app.py', '--callees=main'], 'reveal calls . --callees pkg/app.py:main'),
    'dir-callers-name': (['pkg', '--callers', 'helper'], 'reveal calls pkg --callers helper'),
}


@pytest.mark.parametrize('label', sorted(GUESSES))
def test_a_first_guess_names_a_command_that_answers(project, label):
    argv, command = GUESSES[label]
    guessed = run(*argv)
    assert guessed.returncode == 2, guessed.stderr
    assert command in guessed.stderr, guessed.stderr
    taught = run(*shlex.split(command)[1:], '--format', 'json')
    assert taught.returncode == 0, taught.stderr
    answer = json.loads(taught.stdout)
    assert 'helper' in json.dumps(answer), 'the taught command must find the name the guess asked about'


@pytest.mark.parametrize('label', ['callers-name', 'file-callers-name'])
def test_json_mode_puts_the_teaching_in_the_invalid_request_document(project, label):
    argv, command = GUESSES[label]
    guessed = run(*argv, '--format', 'json')
    assert guessed.returncode == 2
    document = json.loads(guessed.stdout)
    assert command in document['error']
    assert document['meta']['errors'][0]['code'] == 'invalid_request'


def test_a_path_that_exists_is_read_not_taught(project):
    """Control: a file or directory really named like a guess is a path read."""
    (project / 'callers').mkdir()
    (project / 'callers' / 'x.py').write_text('def f():\n    pass\n', encoding='utf-8')
    result = run('callers')
    assert result.returncode == 0, result.stderr
    assert 'is not a command' not in result.stderr


@pytest.mark.parametrize('argv,said', [(['nosuch.py'], 'nosuch.py not found'),
                                       (['pkg/app.py', '--bogus'], 'unrecognized arguments: --bogus')])
def test_other_failures_keep_their_own_message(project, argv, said):
    """Control: a missing path that is no guessed word, and an unknown flag that is no calls control, are unchanged."""
    result = run(*argv)
    assert result.returncode == 2
    assert said in result.stderr and 'is not a command' not in result.stderr
    assert 'belongs to reveal calls' not in result.stderr
