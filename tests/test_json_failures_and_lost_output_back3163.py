"""A failed request answers its JSON document (BACK-3163), and output that cannot be written is exit 3 (BACK-3164)."""
import json
import os
import subprocess
import sys

import pytest

FULL = '/dev/full'
unreadable = pytest.mark.skipif(os.name == 'nt' or not hasattr(os, 'geteuid') or os.geteuid() == 0, reason='needs a file mode that binds')


@pytest.fixture
def folder(tmp_path):
    (tmp_path / 'a.py').write_text('def a():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'closed.py').write_text('def b():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'closed.py').chmod(0)
    (tmp_path / 'sub').mkdir()
    yield tmp_path
    (tmp_path / 'closed.py').chmod(0o600)


def run(folder, *words, stdin='', stdout=subprocess.PIPE):
    return subprocess.run([sys.executable, '-m', 'reveal', *words], cwd=folder, input=stdin, stdout=stdout, stderr=subprocess.PIPE,
                          encoding='utf-8', timeout=120, env={**os.environ, 'REVEAL_NO_UPDATE_CHECK': '1'})


@pytest.mark.parametrize('view', ['effects', 'boundary', 'flow', 'exits'])
def test_an_element_view_that_finds_nothing_answers_its_document(folder, view):
    done = run(folder, 'a.py', 'nosuch', '--view', view, '--format', 'json')
    answer = json.loads(done.stdout)
    assert (done.returncode, answer['type'], answer['source']) == (2, 'element_view', 'a.py')
    assert 'nosuch' in answer['error'] and answer['meta']['errors'][0]['code'] == 'invalid_request'


@unreadable
@pytest.mark.parametrize('words, kind', [
    (['closed.py', 'b', '--view', 'effects'], 'element_view'), (['check', 'closed.py'], 'check')])
def test_a_file_that_cannot_be_read_answers_its_document(folder, words, kind):
    done = run(folder, *words, '--format', 'json')
    answer = json.loads(done.stdout)
    assert (done.returncode, answer['type']) == (3, kind)
    assert 'closed.py' in answer['error'] and answer['meta']['errors'] and 'closed.py' in done.stderr


@pytest.mark.parametrize('words, code', [
    (['gone.py', '--show-ast'], 2), (['a.csv', '--show-ast'], 2), (['gone', '--decorator-stats'], 2), (['@gone'], 2), (['@empty'], 2), (['@binary'], 3),
    (['--show-ast'], 2), pytest.param(['closed.py', '--show-ast'], 3, marks=unreadable), pytest.param(['@closed.py'], 3, marks=unreadable)],
    ids=lambda value: ' '.join(value) if isinstance(value, list) else '')
def test_a_mode_that_reads_one_path_answers_its_refusal(folder, words, code):
    (folder / 'a.csv').write_text('a,b\n', encoding='utf-8')
    (folder / 'empty').write_text('', encoding='utf-8')
    (folder / 'binary').write_bytes(b'\xff\xfe\x00')
    text, done = run(folder, *words), run(folder, *words, '--format', 'json')
    answer = json.loads(done.stdout)
    if not words[0].startswith('@'):  # these modes print text only, which a JSON request is told first (BACK-3191)
        assert (text.returncode, text.stdout) == (code, '')
        why = {'gone.py': 'not found: gone.py', 'a.csv': 'a.csv is read by CsvAnalyzer', 'gone': 'gone not found',
               'closed.py': 'cannot read closed.py: PermissionError', '--show-ast': 'Usage: reveal <file> --show-ast'}
        assert why[words[0]] in text.stderr
        assert answer['error'].startswith('--format json is not supported by --')
        code = 2
    else:
        assert answer['error'] in text.stderr and text.stderr == done.stderr
    assert (done.returncode, text.stdout) == (code, '')
    assert answer['source'] == (words[0] if words[0] != '--show-ast' else '.')
    assert answer['meta']['errors'][0]['code'] == ('invalid_request' if code == 2 else 'analysis')


@unreadable
@pytest.mark.parametrize('command', [['check', '--stdin'], ['--stdin']])
def test_a_listed_path_that_is_left_out_is_named_in_the_document(folder, command):
    done = run(folder, *command, '--format', 'json', stdin='gone.py\nclosed.py\nsub\na.py\n')
    warnings = json.loads(done.stdout)['meta']['warnings']
    assert done.returncode == 3
    assert [(entry['code'], entry['message'].split()[0]) for entry in warnings if 'code' in entry] == [
        ('input_skipped', 'gone.py'), ('analysis_failed', 'closed.py'), ('input_skipped', 'sub')]
    # A check is one answer, and says that it is incomplete (BACK-3242); a list of requests holds an answer per line.
    assert [entry['type'] for entry in warnings if 'code' not in entry] == (['analysis_incomplete'] if 'check' in command else [])
    only_missing = run(folder, *command, '--format', 'json', stdin='gone.py\n')
    assert only_missing.returncode == 0 and 'gone.py' in str(json.loads(only_missing.stdout)['meta']['warnings'])


@pytest.mark.skipif(not os.path.exists(FULL), reason='needs /dev/full')
@pytest.mark.parametrize('words', [
    ['a.py'], ['.'], ['check', 'sub'], ['check', 'a.py', '--format', 'json'], ['overview', '.'], ['--agent-help'], ['--help'], ['--version'],
    ['ast', '.', '--format', 'json'], ['a.py', 'a'], ['.', '--files'], ['a.py', '--grep', 'a'], ['help://quick'], ['env'],
    ['a.py', 'a', '--view', 'effects'], ['dev', '--help'], ['markdown', '.'],
], ids=' '.join)
def test_a_full_disk_is_exit_3_said_once(folder, words):
    with open(FULL, 'w', encoding='utf-8') as full:
        done = run(folder, *words, stdout=full)
    assert done.returncode == 3, done.stderr
    assert done.stderr.count('Requested output failed') == 1 and 'Traceback' not in done.stderr


@pytest.mark.skipif(os.name == 'nt', reason='a closed pipe')
def test_a_reader_that_closes_early_is_no_failure(folder):
    reading, writing = os.pipe()
    os.close(reading)
    with os.fdopen(writing, 'w') as closed:
        done = run(folder, 'help://quick', stdout=closed)
    assert done.returncode == 0 and done.stderr == ''


@pytest.mark.skipif(os.name == 'nt', reason='closes a descriptor in the shell')
@pytest.mark.parametrize('words', [
    ['--version'], ['--help'], ['a.py'], ['check', 'a.py'], ['ast', '.', '--format', 'json'], ['help://quick'], ['a.py', 'a', '--view', 'effects'],
    ['a.py', '--decorator-stats'], ['--stdin'], ['nope.py'], ['check', 'bare.py']], ids=' '.join)
def test_a_closed_stdout_is_no_reader(folder, words):
    """``>&-`` asks for the exit code alone, as ``> /dev/null`` does."""
    (folder / 'bare.py').write_text('try:\n    pass\nexcept:\n    pass\n', encoding='utf-8')
    asked = run(folder, *words, stdin='a.py\n')
    closed = subprocess.run(['/bin/sh', '-c', 'exec "$@" >&-', 'sh', sys.executable, '-m', 'reveal', *words], cwd=folder, input='a.py\n',
                            stderr=subprocess.PIPE, encoding='utf-8', timeout=120, env={**os.environ, 'REVEAL_NO_UPDATE_CHECK': '1'})
    assert (closed.returncode, closed.stderr) == (asked.returncode, asked.stderr)


@pytest.mark.skipif(os.name == 'nt', reason='closes a descriptor in the shell')
def test_a_closed_stderr_leaves_the_answer_alone(folder):
    """Python prints to stdout what is meant for a stderr that is not there."""
    words = ['nope.py', '--format', 'json']
    asked = run(folder, *words)
    closed = subprocess.run(['/bin/sh', '-c', 'exec "$@" 2>&-', 'sh', sys.executable, '-m', 'reveal', *words], cwd=folder,
                            stdout=subprocess.PIPE, encoding='utf-8', timeout=120, env={**os.environ, 'REVEAL_NO_UPDATE_CHECK': '1'})
    assert (closed.returncode, closed.stdout) == (asked.returncode, asked.stdout) and json.loads(closed.stdout)['error']


@pytest.mark.skipif(os.name == 'nt', reason='closes a descriptor in the shell')
@pytest.mark.parametrize('command', [['--stdin'], ['check', '--stdin']], ids=' '.join)
def test_a_closed_stdin_is_an_empty_list(folder, command):
    empty = run(folder, *command)
    closed = subprocess.run(['/bin/sh', '-c', 'exec "$@" <&-', 'sh', sys.executable, '-m', 'reveal', *command], cwd=folder,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding='utf-8', timeout=120,
                            env={**os.environ, 'REVEAL_NO_UPDATE_CHECK': '1'})
    assert (closed.returncode, closed.stdout, closed.stderr) == (empty.returncode, empty.stdout, empty.stderr)


def test_an_error_of_another_file_is_not_the_outputs(monkeypatch, capsys):
    from reveal.cli.lost_output import settle_stdout
    assert settle_stdout() is None and settle_stdout(FileNotFoundError(2, 'gone', 'x')) is None
    assert settle_stdout(OSError(5, 'read failed', 'x')) is None
