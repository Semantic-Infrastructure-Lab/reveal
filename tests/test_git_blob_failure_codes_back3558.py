"""``reveal git FILE@REF`` of a file no analyzer could read has the reason in ``meta.errors`` as in ``error`` (BACK-3558). A guard: lane
b04f-e gave the answer its ``error`` and lane b04f-c every ``error`` its entry, and the two met only when they were joined."""

import json
import subprocess

import pytest

from conftest import _run_reveal_in

pytest.importorskip('pygit2')

BROKEN = {
    'b.xml': '<a><b></a>\n',
    'b.csv': 'a,b\n"' + 'x' * 140_000 + '",1\n',  # over the csv module's field limit
    'b.xlsx': 'no archive\n', 'b.docx': 'no archive\n', 'b.pptx': 'no archive\n', 'b.odt': 'no archive\n',
}


@pytest.fixture(scope='module')
def repo(tmp_path_factory):
    root = tmp_path_factory.mktemp('blobs')

    def git(*args):
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args], cwd=root, check=True,
                       capture_output=True, timeout=60)
    for name, text in {**BROKEN, 'ok.xml': '<a/>\n'}.items():
        (root / name).write_text(text, encoding='utf-8')
    git('init', '-q')
    git('add', '.')
    git('commit', '-q', '-m', 'one')
    return root


@pytest.mark.parametrize('name', BROKEN)
def test_a_blob_that_did_not_parse_is_a_coded_failure(repo, name):
    run = _run_reveal_in(repo, 'git', f'{name}@HEAD', '--format', 'json')
    answer = json.loads(run.stdout)
    assert run.returncode == 3 and answer['error']
    assert answer['meta']['errors'] == [{'code': 'analysis', 'message': answer['error']}]


def test_a_blob_that_parses_has_none(repo):
    """The control."""
    run = _run_reveal_in(repo, 'git', 'ok.xml@HEAD', '--format', 'json')
    assert (run.returncode, json.loads(run.stdout)['meta']['errors']) == (0, [])
