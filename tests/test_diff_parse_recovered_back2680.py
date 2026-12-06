"""diff reads a file tree-sitter recovered from as lost evidence, as every noun does (BACK-2680).

``reveal ast DIR`` names a file whose syntax tree-sitter could not read in a ``parse_recovered`` warning and
exits 3 (D6, COMMAND_MODEL 'Degraded input'). ``reveal diff`` over the same file answered exit 0 and said
nothing, so a comparison whose elements were what the parser happened to keep read as a clean "no change".
"""
import json
import subprocess

import pytest

from conftest import _run_reveal_direct

GOOD = 'def f():\n    return 1\n'
BROKEN = 'def (:\n'


def _pair(tmp_path, left_extra=None, right_extra=None):
    left, right = tmp_path / 'left', tmp_path / 'right'
    for side, extra in ((left, left_extra), (right, right_extra)):
        side.mkdir()
        (side / 'a.py').write_text(GOOD, encoding='utf-8')
        for name, text in (extra or {}).items():
            (side / name).write_text(text, encoding='utf-8')
    return left, right


def _json(run):
    assert run.stdout, run.stderr
    return json.loads(run.stdout)


@pytest.mark.parametrize('extra', [
    ({'b.py': BROKEN}, {'b.py': BROKEN}),   # the same unreadable file on both sides
    ({'b.py': BROKEN}, {}),                 # one side only
    ({}, {'b.py': BROKEN}),
], ids=['both', 'left-only', 'right-only'])
def test_directory_pair_with_a_recovered_file_is_incomplete(tmp_path, extra):
    left, right = _pair(tmp_path, *extra)
    run = _run_reveal_direct('diff', str(left), str(right), '--format', 'json')
    assert run.returncode == 3, run.stderr
    document = _json(run)
    warnings = [w for w in document['meta']['warnings'] if w['type'] == 'parse_recovered']
    assert warnings and all(w['files'] == ['b.py'] for w in warnings)
    assert {w['field'] for w in warnings} == {side for side, text in zip(('left', 'right'), extra) if text}
    assert any(w['type'] == 'analysis_incomplete' for w in document['meta']['warnings'])
    assert 'summary' in document, 'the elements that survived are still answered'


def test_file_pair_with_a_recovered_file_is_incomplete(tmp_path):
    left, right = _pair(tmp_path, {'b.py': BROKEN}, {'b.py': BROKEN})
    run = _run_reveal_direct('diff', str(left / 'b.py'), str(right / 'b.py'), '--format', 'json')
    assert run.returncode == 3, run.stderr
    assert any(w['type'] == 'parse_recovered' for w in _json(run)['meta']['warnings'])


def test_text_answer_names_the_recovered_file(tmp_path):
    left, right = _pair(tmp_path, {'b.py': BROKEN}, {'b.py': BROKEN})
    run = _run_reveal_direct('diff', str(left), str(right))
    assert run.returncode == 3
    assert 'b.py' in run.stderr + run.stdout and 'could not read' in run.stderr + run.stdout


def test_clean_pair_stays_exit_0_with_no_recovery_warning(tmp_path):
    """Negative control: nothing recovered, so no warning and the exit the answer always had."""
    left, right = _pair(tmp_path, {}, {'c.py': GOOD})
    run = _run_reveal_direct('diff', str(left), str(right), '--format', 'json')
    assert run.returncode == 0, run.stderr
    assert not [w for w in _json(run)['meta']['warnings'] if w['type'] in ('parse_recovered', 'analysis_incomplete')]


def test_git_directory_side_with_a_recovered_file_is_incomplete(tmp_path):
    pytest.importorskip('pygit2')
    repo = tmp_path / 'repo'
    repo.mkdir()
    (repo / 'src').mkdir()
    (repo / 'src' / 'a.py').write_text(GOOD, encoding='utf-8')
    (repo / 'src' / 'b.py').write_text(BROKEN, encoding='utf-8')
    env = ['git', '-c', 'user.name=t', '-c', 'user.email=t@t']
    subprocess.run(['git', 'init', '-q', '-b', 'main'], cwd=repo, check=True)
    subprocess.run(['git', 'add', '-A'], cwd=repo, check=True)
    subprocess.run([*env, 'commit', '-qm', 'one'], cwd=repo, check=True)
    (repo / 'src' / 'a.py').write_text(GOOD + 'def g():\n    return 2\n', encoding='utf-8')
    import os
    saved = os.getcwd()
    os.chdir(repo)
    try:
        run = _run_reveal_direct('diff', 'git://HEAD/src', 'src', '--format', 'json')
    finally:
        os.chdir(saved)
    assert run.returncode == 3, run.stderr
    warnings = [w for w in _json(run)['meta']['warnings'] if w['type'] == 'parse_recovered']
    assert warnings and warnings[0]['files'] == ['b.py']


def test_git_directory_side_skipping_a_binary_workbook_stays_exit_0(tmp_path):
    """Negative control: a git directory side reads a blob as text and skips a workbook (``analysis_failed``,
    disclosed); that alone must not exit 3, or every repository holding a .xlsx would fail ``reveal diff``."""
    pytest.importorskip('pygit2')
    import os
    repo = tmp_path / 'repo'
    repo.mkdir()
    (repo / 'a.py').write_text(GOOD, encoding='utf-8')
    (repo / 'book.xlsx').write_bytes(b'PK\x03\x04\x00\xff\xfe\x80binary')
    env = ['git', '-c', 'user.name=t', '-c', 'user.email=t@t']
    subprocess.run(['git', 'init', '-q', '-b', 'main'], cwd=repo, check=True)
    subprocess.run(['git', 'add', '-A'], cwd=repo, check=True)
    subprocess.run([*env, 'commit', '-qm', 'one'], cwd=repo, check=True)
    (repo / 'a.py').write_text(GOOD + 'def g():\n    return 2\n', encoding='utf-8')
    subprocess.run([*env, 'commit', '-qam', 'two'], cwd=repo, check=True)
    saved = os.getcwd()
    os.chdir(repo)
    try:
        run = _run_reveal_direct('diff', 'git://HEAD~1/.', 'git://HEAD/.', '--format', 'json')
    finally:
        os.chdir(saved)
    assert run.returncode == 0, run.stderr
    types = {w['type'] for w in _json(run)['meta']['warnings']}
    assert 'analysis_failed' in types and 'parse_recovered' not in types
