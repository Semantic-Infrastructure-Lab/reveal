"""``pack --against REF`` marks a changed file whose name is not UTF-8 (BACK-1763).

Git's output was decoded with ``errors='replace'``, so a non-UTF-8 name became U+FFFD and matched no walked file: the
file was never marked changed. Decoding as ``os.fsdecode`` does (surrogateescape) matches the walk's own str.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from reveal.adapters.pack import _get_changed_files

pytestmark = [pytest.mark.unit]


@pytest.mark.skipif(sys.platform in ('win32', 'darwin'), reason='Windows and macOS file systems refuse non-UTF-8 names')
def test_a_non_utf8_name_is_marked_changed(tmp_path):
    def git(*args):
        subprocess.run(['git', *args], cwd=tmp_path, check=True, capture_output=True,
                       env={**os.environ, 'GIT_AUTHOR_NAME': 'Dev', 'GIT_AUTHOR_EMAIL': 'dev@example.com',
                            'GIT_COMMITTER_NAME': 'Dev', 'GIT_COMMITTER_EMAIL': 'dev@example.com'})
    git('init', '-q')
    (tmp_path / 'a.py').write_text('x = 1\n', encoding='utf-8')
    git('add', '.')
    git('commit', '-q', '-m', 'one')
    raw = os.path.join(os.fsencode(tmp_path), b'caf\xe9.py')
    with open(raw, 'wb') as handle:
        handle.write(b'y = 2\n')
    git('add', '.')
    git('commit', '-q', '-m', 'two')
    changed = _get_changed_files(Path(tmp_path), 'HEAD~1')
    walked = os.fsdecode(raw)
    assert str(Path(walked).resolve()) in changed, changed
