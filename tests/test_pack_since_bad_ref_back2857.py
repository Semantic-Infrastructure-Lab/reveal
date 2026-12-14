"""``pack --since`` names a git ref; one that cannot be compared fails the request (BACK-2857).

Before: a ref that did not resolve (a typo, or ``main`` in a shallow CI clone) exited 0 with ``Changed files: 0``
and an ordinary pack, the cause only in ``meta.since_error``. Every other ref-taking command exits 2.
"""
import subprocess

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component


def _git(root, *args):
    return subprocess.run(['git', '-c', 'user.name=Reveal fixture', '-c', 'user.email=fixture@example.invalid', *args],
                          cwd=root, capture_output=True, text=True, encoding='utf-8', timeout=15, check=True)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / 'repo'
    root.mkdir()
    _git(root, 'init', '-q')
    for number in (1, 2):
        (root / 'module.py').write_text(f'def f():\n    return {number}\n', encoding='utf-8')
        _git(root, 'add', '.')
        _git(root, 'commit', '-qm', f'commit {number}')
    return root


@pytest.mark.parametrize('extra', [(), ('--format', 'json'), ('--content',)])
def test_a_ref_that_names_nothing_exits_2_naming_it(repo, extra):
    answer = run('pack', str(repo), '--against', 'nosuchref', *extra)
    assert answer.returncode == 2, answer.stdout + answer.stderr
    assert 'Cannot resolve ref: nosuchref' in answer.stdout + answer.stderr
    assert 'Changed files' not in answer.stdout


def test_since_outside_a_git_repository_exits_2(tmp_path):
    (tmp_path / 'module.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    answer = run('pack', str(tmp_path), '--against', 'HEAD')
    assert answer.returncode == 2, answer.stdout + answer.stderr
    assert 'Not a git repository' in answer.stderr


def test_a_ref_with_no_common_history_exits_3_with_gits_reason(repo):
    _git(repo, 'checkout', '-q', '--orphan', 'unrelated')
    _git(repo, 'commit', '-qm', 'no parent')
    answer = run('pack', str(repo), '--against', 'HEAD~0')
    assert answer.returncode == 0, answer.stderr  # control: the orphan's own tip compares
    first = _git(repo, 'rev-list', '--all', '--max-parents=0').stdout.split()
    other = next(c for c in first if c != _git(repo, 'rev-parse', 'HEAD').stdout.strip())
    answer = run('pack', str(repo), '--against', other)
    assert answer.returncode == 3, answer.stdout + answer.stderr
    assert 'merge base' in answer.stderr


def test_a_resolving_ref_still_answers(repo):
    answer = run('pack', str(repo), '--against', 'HEAD~1')
    assert answer.returncode == 0, answer.stderr
    assert 'Changed files:  1' in answer.stdout


def test_the_python_api_and_mcp_fail_alike(repo):
    from reveal.api import query
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError, match='Cannot resolve ref: nosuchref'):
        query('pack', str(repo), against='nosuchref')
    pytest.importorskip('mcp')
    from reveal.mcp_server import _ToolFailure, reveal_pack
    answer = reveal_pack(str(repo), since='nosuchref')
    assert isinstance(answer, _ToolFailure) and 'Cannot resolve ref: nosuchref' in answer, answer
