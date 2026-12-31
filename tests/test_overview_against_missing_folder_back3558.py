"""``reveal overview DIR --against REF`` of a folder REF does not have is an invalid request, exit 2, as a REF that does not
exist is (BACK-3558): it was ``adapter_error``, exit 3."""

import json
import subprocess

import pytest

from conftest import _run_reveal_in

pytest.importorskip('pygit2')


@pytest.fixture(scope='module')
def repo(tmp_path_factory):
    root = tmp_path_factory.mktemp('against')

    def git(*args):
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args], cwd=root, check=True,
                       capture_output=True, timeout=60)
    (root / 'old').mkdir()
    (root / 'old' / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    (root / 'was_a_file').write_text('x\n', encoding='utf-8')
    git('init', '-q')
    git('add', '.')
    git('commit', '-q', '-m', 'one')
    (root / 'was_a_file').unlink()
    for name in ('new', 'was_a_file'):
        (root / name).mkdir()
        (root / name / 'b.py').write_text('def g():\n    return 2\n', encoding='utf-8')
    return root


def _compare(repo, folder, ref):
    run = _run_reveal_in(repo, 'overview', folder, '--against', ref, '--format', 'json')
    return run.returncode, json.loads(run.stdout)


@pytest.mark.parametrize('folder, ref, said', [
    ('new', 'HEAD', "Path 'new' not found at ref 'HEAD'"),
    ('was_a_file', 'HEAD', "Path 'was_a_file' at ref 'HEAD' is not a directory"),
    ('old', 'nosuch', 'Cannot resolve ref: nosuch'),  # the control: a REF that does not exist
])
def test_a_side_that_is_not_there_is_an_invalid_request(repo, folder, ref, said):
    code, answer = _compare(repo, folder, ref)
    assert (code, answer['type'], answer['error']) == (2, 'overview_diff', said)
    assert answer['meta']['errors'] == [{'code': 'invalid_request', 'message': said}]
    text = _run_reveal_in(repo, 'overview', folder, '--against', ref)
    assert text.returncode == 2 and said in text.stderr


def test_a_folder_of_that_ref_is_compared(repo):
    """The control."""
    code, answer = _compare(repo, 'old', 'HEAD')
    assert (code, answer['analysis']['complete'], answer['meta']['errors']) == (0, True, [])
