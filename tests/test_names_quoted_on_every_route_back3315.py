"""The routes a hostile file name took past the quoting of ``test_control_characters_in_names_back3315`` (BACK-3315).

A diff of two git trees set a row's file itself; the line for a file that could not be analyzed was printed before any path
of the answer was made; the MCP server reads stderr from a buffer of its own; and three sentences were printed as composed.
"""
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
    import logging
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


def test_control_a_harmless_name_is_printed_as_it_is(repository):
    assert '"' not in _run_reveal_in(repository, 'check', 'd', '--select', 'E501', '--changed', 'HEAD').stdout
