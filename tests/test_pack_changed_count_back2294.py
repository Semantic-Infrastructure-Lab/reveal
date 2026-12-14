"""``pack --since`` counts as changed what it can pack, and says what else changed (BACK-2294)."""
import json
import subprocess

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component


@pytest.fixture(scope='module')
def repo(tmp_path_factory):
    root = tmp_path_factory.mktemp('since')

    def git(*args):
        subprocess.run(['git', '-C', str(root), '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args],
                       check=True, capture_output=True)

    git('init', '-q')
    (root / 'gone.py').write_text('a = 1\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-qm', 'one')
    (root / 'kept.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    (root / 'blob.bin').write_bytes(b'\x00\x01')
    git('rm', '-q', 'gone.py')
    git('add', '-A')
    git('commit', '-qm', 'two')
    return root


def test_json_counts_candidates_and_the_rest_separately(repo):
    result = run('pack', str(repo), '--against', 'HEAD~1', '--format', 'json')
    assert result.returncode == 0, result.stderr
    meta = json.loads(result.stdout)['meta']
    assert (meta['changed_files_count'], meta['changed_files_not_candidates']) == (1, 2)


def test_text_names_both_counts(repo):
    result = run('pack', str(repo), '--against', 'HEAD~1')
    assert 'Changed files:  1 (boosted to top priority); 2 other changed paths cannot be packed '\
        '(deleted, excluded or not a packable file)' in result.stdout
