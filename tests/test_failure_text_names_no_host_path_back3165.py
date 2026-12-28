"""A file no command can read is described in reveal's words: no errno, no absolute path in any answer (BACK-3165).

The size limit became an ``OSError`` so that every reader's handler takes it, and ``str(OSError)`` is ``[Errno 27] ...:
'/abs/path'``: imports and overview printed it for a relative request. Every noun that walks a folder is asked, so a new one is too.
"""
import json
import os

import pytest

from conftest import _run_reveal_in
from reveal.cli.invocation import COMMANDS, RETIREMENTS
from reveal.cli.routing.declared import declared_adapter_class


def _walks(noun):
    spec = getattr(declared_adapter_class(noun), 'RESOURCE_SPEC', None)
    return spec is not None and spec.walks and spec.filesystem


NOUNS = [noun for noun in sorted(COMMANDS) if f'subcommand:{noun}' not in RETIREMENTS and _walks(noun)]
OTHERS = [['p', '--grep', 'needle'], ['p', '--decorator-stats'], ['p/huge.py'], ['p/huge.py', 'f'], ['check', 'p/huge.py'],
          ['diff', 'p/a.py', 'p/huge.py'], ['metrics', 'p/huge.py'], ['imports', 'p/huge.py']]
FILES = {'a.py': 'import os\nprint(os.sep)\n', 'huge.py': 'import os  # needle\n' + 'x = 1\n' * 100,
         'huge.js': "import fs from 'fs';\n" + 'let x = 1;\n' * 100, 'huge.md': '# needle\n' + 'text\n' * 100}


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'p').mkdir()
    for name, text in FILES.items():
        (tmp_path / 'p' / name).write_text(text, encoding='utf-8')
    return tmp_path


def _answers(root, words):
    for form in ([], ['--format', 'json']):
        yield _run_reveal_in(root, *words, *form)


def test_the_nouns_are_found():
    assert {'imports', 'overview', 'metrics', 'ast'} <= set(NOUNS)


@pytest.mark.expects_refusal
@pytest.mark.parametrize('words', [*([noun, 'p'] for noun in NOUNS), *OTHERS], ids=' '.join)
def test_a_file_over_the_limit_is_described_without_errno_or_host_path(project, monkeypatch, words):
    from reveal.base import FileAnalyzer
    monkeypatch.setattr(FileAnalyzer, 'MAX_INPUT_SIZE', 200)
    for answer in _answers(project, words):
        assert 'Errno' not in answer.stdout + answer.stderr
        for root in {str(project), project.as_posix()}:
            assert root not in answer.stdout


@pytest.mark.skipif(os.name == 'nt' or not hasattr(os, 'geteuid') or os.geteuid() == 0, reason='needs file modes that bind')
@pytest.mark.parametrize('noun', ['imports', 'overview'])
def test_an_unreadable_file_is_described_the_same_way(project, noun):
    (project / 'p' / 'huge.py').chmod(0)
    for answer in _answers(project, [noun, 'p']):
        assert answer.returncode == 3 and 'Errno' not in answer.stdout and str(project) not in answer.stdout
    failures = [row for warning in json.loads(answer.stdout)['meta']['warnings'] for row in warning.get('failures', [])]
    assert {'path': 'huge.py', 'cause': 'PermissionError', 'reason': 'PermissionError: Permission denied'} in failures
