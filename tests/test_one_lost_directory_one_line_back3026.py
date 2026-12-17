"""One lost directory is one loss, in the user's spelling, however many walks lost it (BACK-3026).

``patches --view pressure`` walks twice (the patch population and the test population): one walk spelled a lost
directory as the user did (``./src/locked``), the other absolutely, and the shared warning counted two failed
enumerations and printed both. The seam (``traversal_failed_warning``) now keys a directory by what it names and
shows the spelling relative to the request.
"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_in  # noqa: E402

from reveal.utils.path_utils import PathFailure, traversal_failed_warning  # noqa: E402

pytestmark = [pytest.mark.unit]


def test_two_spellings_of_one_directory_are_one_failure(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cause = 'PermissionError: Permission denied'
    warning = traversal_failed_warning([PathFailure('./src/locked', cause),
                                        PathFailure((tmp_path / 'src' / 'locked').as_posix(), cause)])
    assert warning['count'] == 1
    assert warning['directories'] == ['./src/locked']
    assert len(warning['failures']) == 1
    assert warning['message'].startswith('1 identified directory enumeration(s) failed')


def test_two_directories_stay_two(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cause = 'PermissionError: Permission denied'
    warning = traversal_failed_warning([PathFailure('./a', cause), PathFailure('./b', cause)])
    assert warning['count'] == 2 and warning['directories'] == ['./a', './b']


@pytest.mark.skipif(os.name == 'nt' or getattr(os, 'geteuid', lambda: 1)() == 0,
                    reason='chmod 000 does not deny a read on Windows or to root')
def test_patches_pressure_names_a_lost_directory_once(tmp_path):
    (tmp_path / 'src' / 'locked').mkdir(parents=True)
    (tmp_path / 'tests').mkdir()
    (tmp_path / 'src' / 'm.py').write_text('def a():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'tests' / 'test_m.py').write_text('from src.m import a\n', encoding='utf-8')
    (tmp_path / 'src' / 'locked' / 'z.py').write_text('def z():\n    pass\n', encoding='utf-8')
    locked = tmp_path / 'src' / 'locked'
    locked.chmod(0)
    try:
        result = _run_reveal_in(tmp_path, 'patches', '.', '--view', 'pressure')
    finally:
        locked.chmod(0o755)
    assert result.returncode == 3
    assert '1 identified directory enumeration(s) failed' in result.stdout + result.stderr
    assert str(tmp_path) not in result.stdout + result.stderr
