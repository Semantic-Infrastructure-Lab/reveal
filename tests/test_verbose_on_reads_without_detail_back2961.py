"""``--verbose`` is ``--detail full`` everywhere: an answer with no detail levels refuses it (BACK-2961).

Since the cut every noun refuses ``--verbose`` (``was removed; use --detail full``, or, where the noun has no detail
levels, ``--verbose is --detail full: unsupported control 'detail'`` naming its controls), and so do element views.
A plain path read (the file view, a directory listing, an element read) and ``check`` still took it with a note
("has no effect") and exit 0, the one retired global flag they let through. They now refuse it, exit 2, naming the
flag as typed; ``check --help`` stops listing the retired global flags, as a declared noun's help does (BACK-2755).
"""
import json

import pytest

from conftest import _run_reveal_direct as run


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'a.py').write_text('def f(x):\n    return x\n', encoding='utf-8')
    return tmp_path


@pytest.mark.parametrize('argv, says', [
    (['a.py', '--verbose'], '--verbose is --detail full, and the file view has no detail levels'),
    (['a.py', '-v'], '-v is --detail full, and the file view has no detail levels'),
    (['.', '--verbose'], '--verbose is --detail full, and a directory listing has no detail levels'),
    (['a.py', 'f', '--verbose'], "--verbose is --detail full: unsupported control 'detail'; supported controls: --view"),
    (['a.py', 'f', '-v'], "-v is --detail full: unsupported control 'detail'"),
    (['check', 'a.py', '--verbose'], "--verbose is --detail full, and 'reveal check' has no detail levels"),
])
def test_an_answer_without_detail_refuses_verbose(project, monkeypatch, argv, says):
    monkeypatch.chdir(project)
    result = run(*argv)
    assert result.returncode == 2, (result.returncode, result.stdout[:200], result.stderr)
    assert says in result.stderr, result.stderr
    assert 'has no effect' not in result.stderr


def test_the_json_refusal_is_an_invalid_request(project, monkeypatch):
    monkeypatch.chdir(project)
    result = run('a.py', '--verbose', '--format', 'json')
    assert result.returncode == 2
    errors = json.loads(result.stdout)['meta']['errors']
    assert errors[0]['code'] == 'invalid_request' and 'no detail levels' in errors[0]['message'], errors


def test_control_the_reads_answer_without_it(project, monkeypatch):
    monkeypatch.chdir(project)
    for argv in (['a.py'], ['.'], ['a.py', 'f'], ['check', 'a.py']):
        result = run(*argv)
        assert result.returncode in (0, 1), (argv, result.stderr)


def test_check_help_lists_no_retired_global_flag():
    help_text = run('check', '--help').stdout
    for retired in ('--verbose', '--also-json', '--no-breadcrumbs', '--no-gitignore'):
        assert retired not in help_text, retired
    assert '--breadcrumbs' in help_text and '--respect-gitignore' in help_text  # control: the current spellings
