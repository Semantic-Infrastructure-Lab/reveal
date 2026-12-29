"""A path read refuses a control its answer never reads, exit 2 before anything is read (BACK-3041).

`reveal FILE --limit 5`, `reveal DIR --since DATE`, `reveal DIR --head 3` and `reveal FILE --desc` printed
"has no effect" and exited 0, so an agent reading the exit code got a whole file and a success. Every noun already
refused an unread control (COMMAND_MODEL Applicability), and path reads refused --verbose (BACK-2961). Directory
sorting accepted any field and ignored --sort=-FIELD, the descending spelling every noun takes.
"""
import json
import os
import sys

import pytest

from conftest import _run_reveal_direct

@pytest.fixture
def tree(tmp_path):
    (tmp_path / 'sub').mkdir()
    (tmp_path / 'a.py').write_text('def f():\n    return 1\n\n\ndef g():\n    return 2\n', encoding='utf-8')
    (tmp_path / 'big.txt').write_text('x' * 500, encoding='utf-8')
    (tmp_path / 'sub' / 'b.py').write_text('def h():\n    pass\n', encoding='utf-8')
    return tmp_path


REFUSED = [
    (['a.py', '--limit', '2'], '--limit is not read by the file view', '--head N'),
    (['a.py', 'f', '--limit', '2'], '--limit is not read by an element read', 'reveal ast'),
    (['.', '--limit', '2'], '--limit is not read by a directory listing', '--max-entries N'),
    (['.', '--files', '--limit', '2'], '--limit is not read by a file list (--files)', '--max-entries N'),
    (['.', '--grep', 'def', '--limit', '2'], '--limit is not read by --grep', '--max-items N'),
    (['a.py', '--since', '2020-01-01'], '--since is not read by the file view', 'reveal git a.py --view history'),
    (['.', '--until', '2030-01-01'], '--until is not read by a directory listing', '--view history --until'),
    (['.', '--head', '2'], '--head is not read by a directory listing', '--max-entries N'),
    (['.', '--tail', '1'], '--tail is not read by a directory listing', '--max-entries N'),
    (['a.py', '--desc'], '--desc is not read by the file view', '--sort FIELD'),
    (['.', '--asc'], '--asc is not read by a directory listing', '--sort FIELD'),
    (['.', '--sort', 'bogus'], 'a directory listing sorts by name, size, mtime', "got 'bogus'"),
    (['.', '--files', '--sort', '-bogus'], 'a file list (--files) sorts by name, size, mtime', "got '-bogus'"),
]


@pytest.mark.parametrize('argv,said,remedy', REFUSED)
def test_an_unread_control_exits_2_naming_what_works(tree, monkeypatch, argv, said, remedy):
    monkeypatch.chdir(tree)
    result = _run_reveal_direct(*argv)
    assert result.returncode == 2, (argv, result.stderr)
    assert said in result.stderr and remedy in result.stderr, result.stderr
    assert not result.stdout


def test_the_refusal_is_a_json_invalid_request(tree, monkeypatch):
    monkeypatch.chdir(tree)
    result = _run_reveal_direct('a.py', '--limit', '2', '--format', 'json')
    assert result.returncode == 2
    document = json.loads(result.stdout)
    assert [error['code'] for error in document['meta']['errors']] == ['invalid_request']


@pytest.mark.skipif(sys.platform == 'win32' or os.geteuid() == 0, reason='needs POSIX permissions, not root')
def test_refusal_comes_before_any_read(tree, monkeypatch):
    # A directory that cannot be read would make the listing exit 3; the refusal wins because nothing is read.
    monkeypatch.chdir(tree)
    (tree / 'sub').chmod(0)
    try:
        assert _run_reveal_direct('.', '--limit', '2').returncode == 2
    finally:
        (tree / 'sub').chmod(0o755)


@pytest.mark.parametrize('argv', [
    ['a.py', '--all'], ['a.py', '--max-items', '1'], ['.', '--files', '--desc'], ['.', '--files', '--asc'],
    ['.', '--sort', 'size', '--desc'], ['a.py', '--sort', 'name', '--desc'], ['a.py', '--head', '1'],
    ['.', '--grep', 'def', '--head', '1'],
])
def test_a_control_the_answer_reads_or_satisfies_is_not_refused(tree, monkeypatch, argv):
    monkeypatch.chdir(tree)
    result = _run_reveal_direct(*argv)
    assert result.returncode == 0, (argv, result.stderr)
    assert 'not read by' not in result.stderr and 'has no effect' not in result.stderr.replace('-q has', ''), result.stderr


def _order(stdout, names):
    return sorted(names, key=stdout.index)


def test_a_directory_sorts_descending_with_a_minus(tree, monkeypatch):
    monkeypatch.chdir(tree)
    for extra in ([], ['--files']):
        # the tree sorts ascending by default; --files sorts descending unless --asc
        ascending = _run_reveal_direct('.', *extra, '--sort', 'size', *(['--asc'] if extra else []))
        descending = _run_reveal_direct('.', *extra, '--sort=-size')
        assert descending.returncode == 0, descending.stderr
        names = ['big.txt', 'a.py']
        assert _order(descending.stdout, names) == ['big.txt', 'a.py'], (extra, descending.stdout)
        assert _order(ascending.stdout, names) == ['a.py', 'big.txt'], (extra, ascending.stdout)


def test_limit_reaches_the_ast_query_a_file_read_forwards_to(tree, monkeypatch):
    monkeypatch.chdir(tree)
    result = _run_reveal_direct('a.py', '--sort', 'name', '--limit', '1', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert [row['name'] for row in json.loads(result.stdout)['results']] == ['f']
