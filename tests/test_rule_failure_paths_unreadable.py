"""A rule that hits an unreadable path keeps exit 3 and prints no host path.

B005 and I008 probe an import's target with ``Path.is_file``, which raises before Python 3.14;
``str(OSError)`` then put the absolute path in the ledger, the warning and the log line.
"""
import os
import sys

import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.skipif(sys.platform == 'win32' or not hasattr(os, 'geteuid') or os.geteuid() == 0,
                                reason='needs POSIX directory permissions that bind this user')

CASES = {
    'python': ('a.py', 'from .locked.y import q\n'),
    'javascript': ('a.js', "import x from './locked/y'\n"),
}


@pytest.fixture(params=sorted(CASES))
def project(request, tmp_path):
    name, source = CASES[request.param]
    (tmp_path / name).write_text(source, encoding='utf-8')
    (tmp_path / 'locked').mkdir()
    (tmp_path / 'locked').chmod(0)
    yield tmp_path, tmp_path / name
    (tmp_path / 'locked').chmod(0o755)


def test_the_rule_failure_is_incomplete_and_names_no_host_path(project, caplog):
    root, source = project
    result = _run_reveal_direct('check', str(source), '--select', 'B005,I008', '--format', 'json')
    output = result.stdout + result.stderr + caplog.text
    assert result.returncode == 3, output
    assert 'PermissionError: Permission denied' in output
    assert f'{root}/locked' not in output
