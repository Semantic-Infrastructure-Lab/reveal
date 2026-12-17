"""``calls FILE`` on a file calls does not analyze exits 2 before walking its directory (BACK-2807).

``reveal calls bad.xml --callers f`` scanned bad.xml's whole directory (a file target means "its directory", so
cross-file callers are found): it answered from the source files beside it, and an unreadable sibling made the request
exit 3 naming a file the request never named. A file target calls cannot read is an invalid resource now.
"""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_direct as run  # noqa: E402

pytestmark = [pytest.mark.unit]


@pytest.fixture
def tree(tmp_path):
    (tmp_path / 'bad.xml').write_text('<a/>\n', encoding='utf-8')
    (tmp_path / 'notes.md').write_text('# f\n', encoding='utf-8')
    (tmp_path / 'm.py').write_text('def f():\n    pass\n\ndef g():\n    f()\n', encoding='utf-8')
    return tmp_path


@pytest.mark.parametrize('name', ['bad.xml', 'notes.md'])
@pytest.mark.parametrize('mode', ['--callers', '--callees'])
def test_a_file_calls_does_not_read_is_refused(tree, name, mode):
    result = run('calls', (tree / name).as_posix(), mode, 'f', '--format', 'json')
    assert result.returncode == 2, result.stdout[-400:]
    document = json.loads(result.stdout)
    assert 'is not a source file it analyzes' in document['error']
    assert [e['code'] for e in document['meta']['errors']] == ['invalid_request']


def test_a_source_file_still_answers_from_its_directory(tree):
    result = run('calls', (tree / 'm.py').as_posix(), '--callers', 'f', '--format', 'json')
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(os.name == 'nt' or getattr(os, 'geteuid', lambda: 1)() == 0,
                    reason='chmod 000 does not deny a read on Windows or to root')
def test_an_unreadable_sibling_no_longer_answers_for_a_non_source_target(tree):
    locked = tree / 'locked.py'
    locked.write_text('def h():\n    pass\n', encoding='utf-8')
    locked.chmod(0)
    try:
        result = run('calls', (tree / 'bad.xml').as_posix(), '--callers', 'f')
    finally:
        locked.chmod(0o644)
    assert result.returncode == 2 and 'locked.py' not in result.stdout + result.stderr
