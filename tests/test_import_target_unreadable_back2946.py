"""BACK-2946: an import that points into an unreadable directory lost the whole answer.

Before Python 3.14 ``Path.is_file`` raises on a permission error, and resolution probes candidate
paths for every language: one locked directory replaced every result with a raw ``[Errno 13]``.
"""
import json
import os
import sys

import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.skipif(sys.platform == 'win32' or not hasattr(os, 'geteuid') or os.geteuid() == 0,
                                reason='needs POSIX directory permissions that bind this user')

# language: (manifest files, the importer, the directory to lock)
CASES = {
    'python': ({'pyproject.toml': ''}, ('a.py', 'import locked.x.y\nimport ok\n'), 'locked'),
    'javascript': ({'package.json': '{}'}, ('a.js', "import x from './locked/y'\nimport o from './ok'\n"), 'locked'),
    'ruby': ({'Gemfile': ''}, ('a.rb', "require_relative 'locked/y'\nrequire_relative 'ok'\n"), 'locked'),
    'php': ({'composer.json': '{}'}, ('a.php', "<?php require __DIR__ . '/locked/y.php';\nrequire __DIR__ . '/ok.php';\n"),
            'locked'),
    'c': ({}, ('a.c', '#include "locked/y.h"\n#include "ok.h"\n'), 'locked'),
}
EXTENSIONS = {'python': '.py', 'javascript': '.js', 'ruby': '.rb', 'php': '.php', 'c': '.h'}


@pytest.fixture(params=sorted(CASES))
def project(request, tmp_path):
    manifests, (name, source), locked = CASES[request.param]
    for path, text in {**manifests, name: source, 'ok' + EXTENSIONS[request.param]: ''}.items():
        (tmp_path / path).write_text(text, encoding='utf-8')
    (tmp_path / locked).mkdir()
    (tmp_path / locked).chmod(0)
    yield tmp_path, name, tmp_path / locked
    (tmp_path / locked).chmod(0o755)


def test_the_other_edges_survive_and_the_loss_is_named(project):
    root, importer, _locked = project
    result = _run_reveal_direct('imports', str(root / ('ok' + (root / importer).suffix.replace('.c', '.h'))),
                                '--importers', '--format', 'json')
    assert result.returncode == 3, result.stderr
    document = json.loads(result.stdout)
    assert [os.path.basename(row['file']) for row in document['importers']] == [importer]
    lost = [w for w in document['meta']['warnings'] if w['type'] == 'analysis_incomplete']
    assert len(lost) == 1 and 'locked' in lost[0]['message']
    assert str(root) not in lost[0]['message']
    assert 'Errno' not in result.stderr


def test_the_incomplete_graph_is_not_reused_once_access_returns(project):
    root, _importer, locked = project
    assert _run_reveal_direct('imports', str(root)).returncode == 3
    locked.chmod(0o755)
    assert _run_reveal_direct('imports', str(root)).returncode == 0
