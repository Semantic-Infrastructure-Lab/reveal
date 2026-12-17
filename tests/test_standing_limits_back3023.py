"""COMMAND_MODEL 'Standing limits' (Scott 2026-12-16, BACK-3023): what a method never does is ``meta.known_limits``.

``meta.warnings`` holds only what happened on this request, so a healthy answer has no warning and an agent can read
any warning as news. A caveat true of every answer of its kind (``results.STANDING_LIMIT_TYPES``: what call-graph
analysis never resolves, that patch pressure is advisory) is a ``meta.known_limits`` sentence instead, on every noun.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal.utils.results import STANDING_LIMIT_TYPES

SOURCE = 'import os\n\n\ndef helper():\n    return os.getcwd()\n\n\ndef main():\n    return helper()\n'
TEST = 'from unittest.mock import patch\n\n\n@patch("os.getcwd")\ndef test_main(mock):\n    pass\n'

REQUESTS = [
    ('ast', '.'), ('calls', '.', '--callers', 'helper'), ('calls', '.', '--callees', 'main'),
    ('calls', '.', '--sort=-callers'), ('contracts', '.'), ('imports', '.'), ('markdown', '.', '--view', 'links'),
    ('metrics', '.'), ('overview', '.'), ('pack', '.'), ('patches', '.'), ('patches', '.', '--view', 'pressure'),
    ('surface', '.'),
]


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / 'app.py').write_text(SOURCE, encoding='utf-8')
    (tmp_path / 'tests').mkdir()
    (tmp_path / 'tests' / 'test_app.py').write_text(TEST, encoding='utf-8')
    (tmp_path / 'README.md').write_text('# App\n\nSee [app](app.py).\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize('request_', REQUESTS, ids=[' '.join(r) for r in REQUESTS])
def test_no_answer_carries_a_standing_limit_as_a_warning(project, request_):
    run = _run_reveal_direct(*request_, '--format', 'json')
    answer = json.loads(run.stdout)
    meta = answer.get('meta') or {}
    standing = [w for w in meta.get('warnings', []) if w.get('type') in STANDING_LIMIT_TYPES]
    assert not standing, standing
    assert all(isinstance(limit, str) and limit for limit in meta.get('known_limits', []))


@pytest.mark.parametrize('request_', [('calls', '.', '--callers', 'helper'), ('patches', '.')],
                         ids=['calls', 'patches'])
def test_the_moved_caveats_are_known_limits(project, request_):
    """Positive control: the caveats these nouns used to put in meta.warnings are now its known limits."""
    meta = json.loads(_run_reveal_direct(*request_, '--format', 'json').stdout)['meta']
    assert meta['known_limits'] and meta['warnings'] == []
