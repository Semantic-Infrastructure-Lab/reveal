"""The routes a hostile file name took past the quoting of ``test_control_characters_in_names_back3315`` (BACK-3315).

A diff of two git trees set a row's file itself; the line for a file that could not be analyzed was printed before any path
of the answer was made; the MCP server reads stderr from a buffer of its own; and three sentences were printed as composed.
"""
import logging
import os
import re
import subprocess
import sys

import pytest

from conftest import _run_reveal_in

pytestmark = [pytest.mark.cli, pytest.mark.skipif(sys.platform == 'win32', reason='Windows refuses a control character in a file name')]

ESC, NEWLINE = 'esc\x1b[31mred', 'nl\nError: forged'
QUOTED = {ESC: r'esc\033[31mred', NEWLINE: r'nl\nError: forged'}
unreadable = pytest.mark.skipif(not hasattr(os, 'geteuid') or os.geteuid() == 0, reason='root reads every file')


def assert_quoted(text, names=(ESC, NEWLINE)):
    assert '\x1b' not in text, ascii(text[:900])
    assert not re.search(r'^\W*Error: forged', text, re.MULTILINE), text[:900]
    for name in names:
        assert QUOTED[name] in text, text[:900]


def write(path, text):
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding='utf-8', newline='\n')


@pytest.fixture
def locked(tmp_path):
    """A folder with two files that cannot be read and one that can."""
    write(tmp_path / 'ok.py', 'from abc import ABC\nclass B(ABC): pass\ndef needle(): return needle()\n')
    for name in (ESC, NEWLINE):
        write(tmp_path / f'{name}.py', 'x = 1\n')
        (tmp_path / f'{name}.py').chmod(0)
    yield tmp_path
    for name in (ESC, NEWLINE):
        (tmp_path / f'{name}.py').chmod(0o600)


@pytest.fixture
def repository(tmp_path):
    git = ['git', '-C', str(tmp_path), '-c', 'user.name=a', '-c', 'user.email=a@example.com']
    subprocess.run([*git, 'init', '-q'], check=True, timeout=60)
    for body in ('def f():\n    return 1\n', 'def f():\n    return 1\ndef extra():\n    return 2\n'):
        for name in (ESC, NEWLINE, 'plain'):
            write(tmp_path / 'd' / f'{name}.py', body)
        subprocess.run([*git, 'add', '.'], check=True, timeout=60)
        subprocess.run([*git, 'commit', '-qm', 'x'], check=True, timeout=60)
    return tmp_path


@pytest.mark.parametrize('left, right', [('git://HEAD~1/.', 'git://HEAD/.'), ('git://HEAD~1/d', 'git://HEAD/d'), ('git://HEAD~1/d', 'd')])
@pytest.mark.parametrize('form', ['text', 'grep'])
def test_a_diff_of_git_trees(repository, left, right, form):
    run = _run_reveal_in(repository, 'diff', left, right, '--format', form)
    assert_quoted(run.stdout + run.stderr, () if form == 'grep' else (ESC, NEWLINE))
    assert form == 'grep' or 'plain.py)' in run.stdout, run.stdout


@unreadable
@pytest.mark.parametrize('request_', [['ast', '.'], ['calls', '.', '--callers', 'needle'], ['calls', '.', '--callees', 'needle'],
                                      ['contracts', '.']], ids=' '.join)
def test_the_line_for_a_file_that_was_not_analyzed(locked, request_):
    run = _run_reveal_in(locked, *request_)
    assert run.returncode == 3
    assert r'Warning: Failed to analyze "esc\033[31mred.py": PermissionError' in run.stderr, run.stderr
    assert r'Warning: Failed to analyze "nl\nError: forged.py": PermissionError' in run.stderr, run.stderr
    assert_quoted(run.stdout + run.stderr)


@unreadable
@pytest.mark.parametrize('request_', [['ast', '.'], ['check', '.', '--format', 'grep'], ['metrics', '.', '--view', 'hotspots'],
                                      ['contracts', '.'], ['calls', '.', '--callers', 'needle']], ids=' '.join)
def test_the_stderr_part_of_an_mcp_answer(locked, monkeypatch, request_):
    from reveal import mcp_server
    write(locked / f'bad{ESC}.py', 'def f(:\n  x = = 2\n')
    monkeypatch.chdir(locked)
    for answer in (mcp_server.reveal_run(request_), mcp_server.reveal_run(request_)):
        assert_quoted(answer, (ESC,))


@unreadable
def test_a_reason_kept_from_an_earlier_request(locked, monkeypatch):
    """D005 keeps the index of a folder that did not change, with its sentences: the second request met none of their names."""
    from reveal import mcp_server
    monkeypatch.chdir(locked)
    for _ in range(2):
        assert_quoted(mcp_server.reveal_run(['check', 'ok.py', '--select', 'D005']))


def test_a_log_record_of_the_mcp_server_is_quoted_before_it_is_folded():
    from reveal import mcp_server  # noqa: F401 -- what installs the handler and its filter
    from reveal.utils.posix import to_posix
    from reveal.utils.shown_names import QuotedNames
    record = logging.LogRecord('reveal.x', logging.WARNING, __file__, 1, 'no parse of %s (%s)',
                               (to_posix(f'd/{ESC}.py'), f'{ESC}.py, line 1'), None)
    assert QuotedNames().filter(record)
    assert record.getMessage() == r'no parse of "d/esc\033[31mred.py" ("esc\033[31mred.py", line 1)'
    assert all(any(isinstance(each, QuotedNames) for each in handler.filters)
               for handler in logging.getLogger().handlers if type(handler).__name__ == 'RichHandler')
    wrong = logging.LogRecord('reveal.x', logging.WARNING, __file__, 1, '%d', ('x',), None)
    assert QuotedNames().filter(wrong) and wrong.args == ('x',)


class Unprintable:
    def __str__(self):
        raise RuntimeError('no text')


@pytest.mark.parametrize('message, args', [('%(x)s', ({'y': 1},)), ('%s %s', ('x',)), ('%s', (Unprintable(),)), ('%q', ('x',))],
                         ids=['a name it lacks', 'too few', 'no text', 'no such format'])
def test_a_record_that_cannot_be_written_does_not_raise_into_the_logging_call(message, args):
    """The filter stands on the root's handlers, so it meets other libraries' records; logging reports one itself."""
    from reveal.utils.shown_names import QuotedNames
    record = logging.LogRecord('other.library', logging.WARNING, __file__, 1, message, args, None)
    given = record.args
    assert QuotedNames().filter(record) and (record.msg, record.args) == (message, given)


@unreadable
def test_a_folder_that_was_not_listed(tmp_path):
    (tmp_path / ESC).mkdir()
    (tmp_path / ESC).chmod(0)
    try:
        run = _run_reveal_in(tmp_path, '.', '--meta')
    finally:
        (tmp_path / ESC).chmod(0o700)
    assert run.returncode == 3 and '1 identified directory enumeration(s) failed' in run.stdout, run.stdout
    assert_quoted(run.stdout, (ESC,))


@unreadable
def test_a_source_a_manifest_rule_could_not_scan(locked):
    write(locked / 'pyproject.toml', '[project]\nname = "a"\ndependencies = ["requests"]\n')
    run = _run_reveal_in(locked, 'check', '.', '--select', 'I007', '--severity', 'low')
    assert 'could not be fully scanned for imports' in run.stdout, run.stdout
    assert_quoted(run.stdout + run.stderr)


def test_a_folder_with_no_changed_file(repository):
    write(repository / NEWLINE / 'a.txt', 'x\n')
    run = _run_reveal_in(repository, 'check', NEWLINE, '--changed', 'HEAD~1')
    assert 'No supported files among the' in run.stdout, run.stdout
    assert_quoted(run.stdout, (NEWLINE,))


def test_a_folder_of_the_surface_by_folder(tmp_path):
    """The row's folder is cut from a file's path, which loses the mark of it."""
    write(tmp_path / ESC / 'a.py', 'import os\nos.environ["A"]\n')
    run = _run_reveal_in(tmp_path, 'surface', '.', '--view', 'dir')
    assert run.returncode in (0, 1), run.stderr
    assert_quoted(run.stdout, (ESC,))


def test_the_source_an_answer_names(tmp_path):
    """``source`` is the request's own word, of which nothing else makes a path here."""
    import sqlite3
    sqlite3.connect(tmp_path / f'{ESC}.db').close()
    run = _run_reveal_in(tmp_path, 'sqlite', f'{ESC}.db', '--view', 'health')
    assert run.stdout.startswith(r'"esc\033[31mred.db": integrity ok'), run.stdout


def test_the_source_of_a_git_answer(repository):
    """An absolute source is spelled anew, as the caller wrote the path, and keeps its ref."""
    from reveal.adapters.git.qualification import portable_repository_paths
    from reveal.utils.shown_names import shown_names
    target = (repository / 'd' / f'{ESC}.py').as_posix()
    shown = shown_names(portable_repository_paths({'type': 'git_file', 'path': f'd/{ESC}.py', 'source': f'{target}@HEAD'}, target))
    assert shown['source'].startswith('"') and shown['source'].endswith(r'/d/esc\033[31mred.py@HEAD"'), shown
    assert shown['path'] == r'"d/esc\033[31mred.py"'


def test_a_source_i007_names_in_its_sentence():
    """The sentence is printed by whoever holds the rule's outcome: the rule itself notes the names in it."""
    from types import SimpleNamespace
    from reveal.rules.imports.I007 import I007
    from reveal.utils.shown_names import forget_names, names_quoted_in
    rule = I007()
    forget_names()
    rule._note_skipped_sources(SimpleNamespace(skipped=[f'{NEWLINE}.py', 'plain.py']), 'pyproject.toml')
    assert r'("nl\nError: forged.py", plain.py)' in names_quoted_in(rule.outcomes[-1]['reason'])


def test_control_a_harmless_name_is_printed_as_it_is(repository):
    assert '"' not in _run_reveal_in(repository, 'check', 'd', '--select', 'E501', '--changed', 'HEAD').stdout
